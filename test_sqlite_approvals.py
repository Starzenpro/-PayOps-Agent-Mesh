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


def test_outbox_recovers_without_duplicate_chain_events(tmp_path, monkeypatch):
    from app.governance.audit_log import AuditLog

    queue = SQLiteApprovalQueue(str(tmp_path / "runs.sqlite3"))
    log = AuditLog(str(tmp_path / "audit.jsonl"))
    result, _ = queue.reconcile_once(
        "analyst", "retry", "fingerprint",
        lambda: {"exceptions": [{"type": "amount_mismatch", "reference": "SYN-1"}]}, "high",
    )
    queue.decide(result["pending_approval_ids"][0], False, "reviewer")
    append_once = log.append_once

    def append_then_fail(*args, **kwargs):
        append_once(*args, **kwargs)
        raise OSError("interrupted delivery")

    with monkeypatch.context() as patch:
        patch.setattr(log, "append_once", append_then_fail)
        assert not queue.deliver_audit(log)
    assert len(log.all_entries()) == 1
    assert queue.deliver_audit(log)
    assert queue.deliver_audit(log)
    assert [entry.action for entry in log.all_entries()] == ["run_reconciliation", "reject_action"]
    assert log.verify_chain()[0]


def test_invalid_audit_events_remain_visible(tmp_path):
    from contextlib import closing

    from app.governance.audit_log import AuditLog
    queue = SQLiteApprovalQueue(str(tmp_path / "runs.sqlite3"))
    log = AuditLog(str(tmp_path / "audit.jsonl"))
    queue.record_audit("id:auditor", "test_event", {}, "low")
    with closing(queue._connect()) as db, db:
        db.execute("UPDATE audit_outbox SET event = ?", ('{"details":"invalid"}',))
    assert not queue.deliver_audit(log)
    status = queue.audit_delivery_status()
    assert status["pending"] == 1
    assert status["oldest_pending"]["attempts"] == 1
    assert status["oldest_pending"]["last_error"] == "invalid_audit_event"
    assert log.all_entries() == []
