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


def test_reconcile_once_rolls_back_and_serializes_retries(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    queue = SQLiteApprovalQueue(str(tmp_path / "runs.sqlite3"))
    valid = {"exceptions": [{"type": "amount_mismatch", "reference": "SYN-1"}]}

    with pytest.raises(ValueError):
        queue.reconcile_once("analyst", "retry", "fingerprint",
                             lambda: {**valid, "invalid": float("nan")}, "high")
    assert queue.pending() == []

    def run():
        return queue.reconcile_once("analyst", "retry", "fingerprint", lambda: valid, "high")

    with ThreadPoolExecutor(max_workers=2) as workers:
        first, second = [future.result() for future in [workers.submit(run), workers.submit(run)]]
    assert first[0] == second[0]
    assert sorted((first[1], second[1])) == [False, True]
    assert len(queue.pending()) == 1
