"""Persistent approval queue for the single-process synthetic demo."""
import json
import sqlite3
from uuid import uuid4
from contextlib import closing
from pathlib import Path

from app.governance.approval_queue import ApprovalStatus, PendingAction


class IdempotencyConflict(Exception):
    pass


class SQLiteApprovalQueue:
    def __init__(self, path: str):
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""
                CREATE TABLE IF NOT EXISTS approval_requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    action TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    risk_tier TEXT NOT NULL,
                    submitted_at REAL NOT NULL DEFAULT (unixepoch()),
                    status TEXT NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending', 'approved', 'rejected')),
                    decided_by TEXT,
                    decided_at TEXT
                )
            """)

            db.execute("""
                CREATE TABLE IF NOT EXISTS reconciliation_runs (
                    run_id TEXT PRIMARY KEY,
                    actor TEXT NOT NULL,
                    request_key TEXT NOT NULL,
                    fingerprint TEXT NOT NULL,
                    result TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    completed_at TEXT NOT NULL,
                    UNIQUE (actor, request_key)
                )
            """)

            db.execute("""
                CREATE TABLE IF NOT EXISTS audit_outbox (
                    sequence INTEGER PRIMARY KEY,
                    event_id TEXT NOT NULL UNIQUE,
                    event TEXT NOT NULL,
                    delivered_at TEXT,
                    attempts INTEGER NOT NULL DEFAULT 0
                )
            """)
            columns = {column["name"] for column in db.execute("PRAGMA table_info(reconciliation_runs)")}
            if "authenticated_subject" not in columns:
                db.execute("ALTER TABLE reconciliation_runs ADD COLUMN authenticated_subject INTEGER NOT NULL DEFAULT 0")
            columns = {column["name"] for column in db.execute("PRAGMA table_info(audit_outbox)")}
            if "last_error" not in columns:
                db.execute("ALTER TABLE audit_outbox ADD COLUMN last_error TEXT")

    def deliver_audit(self, audit_log):
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute("""
                SELECT event_id, event FROM audit_outbox
                WHERE delivered_at IS NULL ORDER BY sequence LIMIT 100
            """).fetchall()
            for row in rows:
                try:
                    event = json.loads(row["event"])
                    if (not isinstance(event, dict) or set(event) != {"actor", "action", "details", "risk_tier"}
                            or not isinstance(event["details"], dict)
                            or any(not isinstance(event[key], str) or not event[key].strip()
                                   for key in ("actor", "action", "risk_tier"))):
                        raise ValueError("Invalid event envelope")
                    audit_log.append_once(row["event_id"], **event)
                except (OSError, ValueError, TypeError, KeyError) as error:
                    category = "write_failed" if isinstance(error, OSError) else "invalid_audit_event"
                    db.execute("UPDATE audit_outbox SET attempts = attempts + 1, last_error = ? WHERE event_id = ?",
                               (category, row["event_id"]))
                    return False
                db.execute("""
                    UPDATE audit_outbox SET delivered_at = CURRENT_TIMESTAMP, attempts = attempts + 1, last_error = NULL
                    WHERE event_id = ?
                """, (row["event_id"],))
            return db.execute("SELECT 1 FROM audit_outbox WHERE delivered_at IS NULL LIMIT 1").fetchone() is None

    def audit_delivery_status(self):
        with closing(self._connect()) as db:
            count = db.execute("SELECT COUNT(*) FROM audit_outbox WHERE delivered_at IS NULL").fetchone()[0]
            row = db.execute("""
                SELECT event_id, attempts, last_error FROM audit_outbox
                WHERE delivered_at IS NULL ORDER BY sequence LIMIT 1
            """).fetchone()
            return {"pending": count, "oldest_pending": dict(row) if row is not None else None}

    def record_audit(self, actor, action, details, risk_tier):
        with closing(self._connect()) as db, db:
            self.enqueue_audit(db, actor, action, details, risk_tier)

    def recent_runs(self, owner, limit):
        with closing(self._connect()) as db:
            rows = db.execute("""
                SELECT run_id, created_at, result FROM reconciliation_runs
                WHERE authenticated_subject = 1 AND actor = ?
                ORDER BY rowid DESC LIMIT ?
            """, (owner, limit)).fetchall()
        return [{**json.loads(row["result"]), "created_at": row["created_at"]} for row in rows]

    @staticmethod
    def enqueue_audit(db, actor, action, details, risk_tier):
        event = dict(actor=actor, action=action, details=details, risk_tier=risk_tier)
        db.execute("INSERT INTO audit_outbox (event_id, event) VALUES (?, ?)",
                   (str(uuid4()), json.dumps(event, allow_nan=False)))

    def reconcile_once(self, actor, request_key, fingerprint, calculate, risk_tier, *, authenticated_subject=False):
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT fingerprint, result, authenticated_subject FROM reconciliation_runs WHERE actor = ? AND request_key = ?",
                (actor, request_key),
            ).fetchone()
            if existing is not None:
                if (existing["fingerprint"] != fingerprint
                        or existing["authenticated_subject"] != authenticated_subject):
                    raise IdempotencyConflict()
                return json.loads(existing["result"]), False

            created_at = db.execute("SELECT CURRENT_TIMESTAMP").fetchone()[0]
            result = calculate()
            approval_ids = []
            for exception in result["exceptions"]:
                if exception["type"] == "amount_mismatch":
                    cursor = db.execute(
                        "INSERT INTO approval_requests (action, payload, risk_tier) VALUES (?, ?, ?)",
                        ("auto_resolve_mismatch", json.dumps({
                            **exception, "requested_by": actor,
                            **({"requested_by_subject": actor} if authenticated_subject else {}),
                        }), risk_tier),
                    )
                    approval_ids.append(cursor.lastrowid)
            result = {**result, "run_id": str(uuid4()), "pending_approval_ids": approval_ids}
            db.execute("""
                INSERT INTO reconciliation_runs
                    (run_id, actor, request_key, fingerprint, result, created_at, completed_at, authenticated_subject)
                VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, ?)
            """, (result["run_id"], actor, request_key, fingerprint,
                  json.dumps(result, allow_nan=False), created_at, authenticated_subject))
            self.enqueue_audit(db, actor, "run_reconciliation", {
                "run_id": result["run_id"], "approval_ids": approval_ids,
                "exception_count": result.get("exception_count", len(result["exceptions"])),
            }, "low")
            return result, True

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def _action(row):
        return PendingAction(
            id=row["id"], action=row["action"], payload=json.loads(row["payload"]),
            risk_tier=row["risk_tier"], submitted_at=row["submitted_at"],
            status=ApprovalStatus(row["status"]), decided_by=row["decided_by"],
        )

    def submit(self, action, payload, risk_tier):
        with closing(self._connect()) as db, db:
            cursor = db.execute(
                "INSERT INTO approval_requests (action, payload, risk_tier) VALUES (?, ?, ?)",
                (action, json.dumps(payload, allow_nan=False), risk_tier),
            )
            action_id = cursor.lastrowid
        return self.get(action_id)

    def get(self, action_id):
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM approval_requests WHERE id = ?", (action_id,)).fetchone()
        if row is None:
            raise KeyError(action_id)
        return self._action(row)

    def pending(self):
        with closing(self._connect()) as db:
            rows = db.execute("SELECT * FROM approval_requests WHERE status = 'pending' ORDER BY id").fetchall()
        return [self._action(row) for row in rows]

    def decide(self, action_id, approve, decided_by):
        status = ApprovalStatus.APPROVED if approve else ApprovalStatus.REJECTED
        with closing(self._connect()) as db, db:
            changed = db.execute(
                """UPDATE approval_requests SET status = ?, decided_by = ?, decided_at = CURRENT_TIMESTAMP
                   WHERE id = ? AND status = 'pending'""",
                (status.value, decided_by, action_id),
            ).rowcount
            row = db.execute("SELECT * FROM approval_requests WHERE id = ?", (action_id,)).fetchone()
            if row is None:
                raise KeyError(action_id)
            if not changed:
                raise ValueError(f"Action {action_id} already {row['status']}")
            self.enqueue_audit(
                db, decided_by, "approve_action" if approve else "reject_action",
                {"pending_action_id": action_id, "underlying_action": row["action"]}, row["risk_tier"],
            )
            return self._action(row)
