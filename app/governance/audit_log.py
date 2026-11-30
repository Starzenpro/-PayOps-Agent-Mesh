"""
Append-only, hash-chained audit log.

Each entry stores a SHA-256 hash of its own content plus the previous
entry's hash — a simple Merkle-style chain. `verify_chain()` recomputes
every hash and confirms no entry has been altered or removed, which is
the property an audit function actually needs (not just "there is a
log file", but "this log file has not been tampered with since it was
written").
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import asdict, dataclass


@dataclass
class AuditEntry:
    seq: int
    timestamp: float
    actor: str
    action: str
    details: dict
    risk_tier: str
    prev_hash: str
    entry_hash: str = ""

    def compute_hash(self) -> str:
        payload = {
            "seq": self.seq,
            "timestamp": self.timestamp,
            "actor": self.actor,
            "action": self.action,
            "details": self.details,
            "risk_tier": self.risk_tier,
            "prev_hash": self.prev_hash,
        }
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


GENESIS_HASH = "0" * 64


class AuditLog:
    def __init__(self, path: str, *, create: bool = True) -> None:
        self._path = path
        if not create:
            return
        os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
        if not os.path.exists(path):
            open(path, "a").close()

    def _read_all(self) -> list[AuditEntry]:
        entries = []
        with open(self._path) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                entries.append(AuditEntry(**json.loads(line)))
        return entries

    def append(self, actor: str, action: str, details: dict, risk_tier: str) -> AuditEntry:
        existing = self._read_all()
        prev_hash = existing[-1].entry_hash if existing else GENESIS_HASH
        entry = AuditEntry(
            seq=len(existing) + 1,
            timestamp=time.time(),
            actor=actor,
            action=action,
            details=details,
            risk_tier=risk_tier,
            prev_hash=prev_hash,
        )
        entry.entry_hash = entry.compute_hash()
        with open(self._path, "a") as f:
            f.write(json.dumps(asdict(entry)) + "\n")
            f.flush()
            os.fsync(f.fileno())
        return entry

    def append_once(self, event_id: str, actor: str, action: str, details: dict, risk_tier: str):
        intact, error = self.verify_chain()
        if not intact:
            raise ValueError(error)
        for entry in self.all_entries():
            if entry.details.get("outbox_event_id") == event_id:
                return entry
        return self.append(actor, action, {**details, "outbox_event_id": event_id}, risk_tier)

    def all_entries(self) -> list[AuditEntry]:
        return self._read_all()

    def verify_chain(self) -> tuple[bool, str | None]:
        entries = self._read_all()
        prev_hash = GENESIS_HASH
        for sequence, entry in enumerate(entries, start=1):
            if entry.seq != sequence or entry.prev_hash != prev_hash:
                return False, f"broken link before seq={entry.seq}"
            recomputed = entry.compute_hash()
            if recomputed != entry.entry_hash:
                return False, f"tampered entry at seq={entry.seq}"
            prev_hash = entry.entry_hash
        return True, None
