import pytest

from app.governance.sqlite_approvals import SQLiteApprovalQueue


def test_decision_survives_reopening_database(tmp_path):
    path = str(tmp_path / "payops.sqlite3")
    created = SQLiteApprovalQueue(path).submit("investigate", {"reference": "SYN-1"}, "high")
    second = SQLiteApprovalQueue(path)
    assert second.pending()[0].id == created.id
    second.decide(created.id, False, "reviewer")
    reopened = SQLiteApprovalQueue(path)
    assert reopened.pending() == []
    assert reopened.get(created.id).decided_by == "reviewer"
    assert reopened.get(created.id).status.value == "rejected"
    with pytest.raises(ValueError):
        reopened.decide(created.id, True, "other-reviewer")
