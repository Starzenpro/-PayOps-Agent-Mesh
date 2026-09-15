"""
In-memory approval queue for actions the risk classifier marks as
requiring a human in the loop. A real deployment would back this with a
database and a notification (Slack/Teams/email) trigger — swappable
without changing the interface below.
"""
from __future__ import annotations

import itertools
import time
from dataclasses import dataclass, field
from enum import Enum


class ApprovalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


@dataclass
class PendingAction:
    id: int
    action: str
    payload: dict
    risk_tier: str
    submitted_at: float = field(default_factory=time.time)
    status: ApprovalStatus = ApprovalStatus.PENDING
    decided_by: str | None = None


class ApprovalQueue:
    def __init__(self) -> None:
        self._counter = itertools.count(1)
        self._actions: dict[int, PendingAction] = {}

    def submit(self, action: str, payload: dict, risk_tier: str) -> PendingAction:
        action_id = next(self._counter)
        pending = PendingAction(id=action_id, action=action, payload=payload, risk_tier=risk_tier)
        self._actions[action_id] = pending
        return pending

    def pending(self) -> list[PendingAction]:
        return [a for a in self._actions.values() if a.status == ApprovalStatus.PENDING]

    def decide(self, action_id: int, approve: bool, decided_by: str) -> PendingAction:
        if action_id not in self._actions:
            raise KeyError(f"No pending action with id={action_id}")
        pending = self._actions[action_id]
        if pending.status != ApprovalStatus.PENDING:
            raise ValueError(f"Action {action_id} already {pending.status.value}")
        pending.status = ApprovalStatus.APPROVED if approve else ApprovalStatus.REJECTED
        pending.decided_by = decided_by
        return pending

    def get(self, action_id: int) -> PendingAction:
        return self._actions[action_id]
