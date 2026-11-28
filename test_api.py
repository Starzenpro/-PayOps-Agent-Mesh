from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

BANK = [
    {"txn_id": "B1", "date": "2026-09-01", "description": "Wire", "amount": 1000.00, "reference": "API-INV-1"},
    {"txn_id": "B2", "date": "2026-09-01", "description": "Card batch", "amount": 500.00, "reference": "API-BATCH-1"},
]
LEDGER = [
    {"txn_id": "L1", "date": "2026-09-01", "description": "Wire", "amount": 1000.00, "reference": "API-INV-1"},
    {"txn_id": "L2", "date": "2026-09-01", "description": "Card batch net of fee", "amount": 485.00, "reference": "API-BATCH-1"},
]


def test_health_endpoint():
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_reconcile_endpoint_flags_mismatch_and_queues_approval():
    resp = client.post("/reconcile", json={"bank_transactions": BANK, "ledger_transactions": LEDGER})
    assert resp.status_code == 200
    body = resp.json()
    assert body["matched_count"] == 1
    assert body["exception_count"] == 1
    assert len(body["pending_approval_ids"]) == 1


def test_pending_approvals_then_decide():
    client.post("/reconcile", json={"bank_transactions": BANK, "ledger_transactions": LEDGER})
    pending = client.get("/approvals/pending").json()
    assert len(pending) >= 1
    action_id = pending[0]["id"]

    resp = client.post(f"/approvals/{action_id}/decide", json={"approve": True, "decided_by": "king"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "approved"


def test_deciding_unknown_approval_returns_404():
    resp = client.post("/approvals/999999/decide", json={"approve": True, "decided_by": "king"})
    assert resp.status_code == 404


def test_audit_report_endpoint():
    resp = client.post(
        "/audit-report",
        json={"period_label": "2026-09", "reconciliation_summary": {"matched_count": 1, "exception_count": 1, "exceptions": []}},
    )
    assert resp.status_code == 200
    assert "report" in resp.json()


def test_analytics_summary_endpoint():
    resp = client.post(
        "/analytics-summary",
        json={"transactions": BANK},
    )
    assert resp.status_code == 200
    assert resp.json()["transaction_count"] == 2


def test_audit_log_endpoint_reports_intact_chain():
    resp = client.get("/audit-log")
    assert resp.status_code == 200
    assert resp.json()["intact"] is True

def test_reconciliation_rejects_invalid_transaction():
    invalid = {**BANK[0], "amount": 1_000_000_001}
    resp = client.post("/reconcile", json={"bank_transactions": [invalid], "ledger_transactions": LEDGER})
    assert resp.status_code == 422


def test_approval_decision_cannot_be_repeated():
    result = client.post("/reconcile", json={"bank_transactions": BANK, "ledger_transactions": LEDGER}).json()
    action_id = result["pending_approval_ids"][0]
    path = f"/approvals/{action_id}/decide"
    assert client.post(path, json={"approve": False, "decided_by": "reviewer"}).status_code == 200
    assert client.post(path, json={"approve": True, "decided_by": "reviewer"}).status_code == 409
