
import pytest

from app.agents.orchestrator import Orchestrator

BANK = [
    {"txn_id": "B1", "date": "2026-09-01", "description": "Wire", "amount": 1000.00, "reference": "INV-1"},
    {"txn_id": "B2", "date": "2026-09-01", "description": "Card batch", "amount": 500.00, "reference": "BATCH-1"},
]
LEDGER = [
    {"txn_id": "L1", "date": "2026-09-01", "description": "Wire", "amount": 1000.00, "reference": "INV-1"},
    {"txn_id": "L2", "date": "2026-09-01", "description": "Card batch net of fee", "amount": 485.00, "reference": "BATCH-1"},
]


@pytest.fixture
def orchestrator(tmp_path, monkeypatch):
    monkeypatch.setenv("AUDIT_LOG_PATH", str(tmp_path / "audit.jsonl"))
    from app.config import get_settings

    get_settings.cache_clear()
    return Orchestrator()


def test_reconciliation_queues_amount_mismatch_for_approval(orchestrator):
    result = orchestrator.run_reconciliation(BANK, LEDGER, actor="tester")
    assert result["pending_approval_ids"], "expected the BATCH-1 mismatch to be queued"
    pending = orchestrator.approval_queue.pending()
    assert pending[0].action == "auto_resolve_mismatch"
    assert pending[0].risk_tier == "high"


def test_reconciliation_writes_audit_entries(orchestrator):
    orchestrator.run_reconciliation(BANK, LEDGER, actor="tester")
    entries = orchestrator.audit_log.all_entries()
    actions = [e.action for e in entries]
    assert "run_reconciliation" in actions
    assert "request_auto_resolve_mismatch" in actions
    ok, _ = orchestrator.audit_log.verify_chain()
    assert ok is True


def test_approving_pending_action_logs_decision(orchestrator):
    orchestrator.run_reconciliation(BANK, LEDGER, actor="tester")
    pending_id = orchestrator.approval_queue.pending()[0].id
    decision = orchestrator.decide_pending_action(pending_id, approve=True, decided_by="king")
    assert decision["status"] == "approved"
    actions = [e.action for e in orchestrator.audit_log.all_entries()]
    assert "approve_action" in actions
