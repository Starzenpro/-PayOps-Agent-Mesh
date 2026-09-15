import pytest

from app.governance.approval_queue import ApprovalQueue, ApprovalStatus


def test_submit_creates_pending_action():
    queue = ApprovalQueue()
    pending = queue.submit(action="auto_resolve_mismatch", payload={"ref": "X"}, risk_tier="high")
    assert pending.status == ApprovalStatus.PENDING
    assert len(queue.pending()) == 1


def test_approve_removes_from_pending_list():
    queue = ApprovalQueue()
    pending = queue.submit(action="auto_resolve_mismatch", payload={}, risk_tier="high")
    queue.decide(pending.id, approve=True, decided_by="king")

    assert queue.pending() == []
    assert queue.get(pending.id).status == ApprovalStatus.APPROVED
    assert queue.get(pending.id).decided_by == "king"


def test_cannot_decide_twice():
    queue = ApprovalQueue()
    pending = queue.submit(action="adjust_ledger_entry", payload={}, risk_tier="high")
    queue.decide(pending.id, approve=False, decided_by="king")

    with pytest.raises(ValueError, match="already"):
        queue.decide(pending.id, approve=True, decided_by="king")


def test_unknown_action_id_raises():
    queue = ApprovalQueue()
    with pytest.raises(KeyError):
        queue.decide(999, approve=True, decided_by="king")
