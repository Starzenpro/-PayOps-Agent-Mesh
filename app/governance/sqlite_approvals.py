"""Persistent approval queue for the single-process synthetic demo."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from app.governance.approval_queue import ApprovalStatus, PendingAction


class SQLiteApprovalQueue:
    def __init__(self, path: str):
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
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
            return self._action(row)
