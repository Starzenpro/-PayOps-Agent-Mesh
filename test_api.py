import hashlib
import json
import time

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
analyst = {"Authorization": "Bearer " + "a" * 32, "Idempotency-Key": "synthetic-default"}
reviewer = {"Authorization": "Bearer " + "b" * 32}
auditor = {"Authorization": "Bearer " + "c" * 32}


@pytest.fixture(autouse=True)
def identities(tmp_path, monkeypatch):
    from app.main import orchestrator
    from app.governance.audit_log import AuditLog
    from app.governance.sqlite_approvals import SQLiteApprovalQueue

    entries = [
        {"sha256": hashlib.sha256((letter * 32).encode()).hexdigest(),
         "id": letter, "name": letter, "roles": roles, "expires_at": time.time() + 60}
        for letter, roles in (("a", ["analyst", "reviewer"]), ("b", ["reviewer"]), ("c", ["auditor"]))
    ]
    monkeypatch.setenv("PAYOPS_IDENTITIES", json.dumps(entries))
    monkeypatch.setattr(orchestrator, "approval_queue", SQLiteApprovalQueue(str(tmp_path / "queue.sqlite3")))
    monkeypatch.setattr(orchestrator, "audit_log", AuditLog(str(tmp_path / "audit.jsonl")))

BANK = [
    {"txn_id": "B1", "date": "2026-09-01", "description": "Wire", "amount": "1000.00", "currency": "USD", "reference": "API-INV-1"},
    {"txn_id": "B2", "date": "2026-09-01", "description": "Card batch", "amount": "500.00", "currency": "USD", "reference": "API-BATCH-1"},
]
LEDGER = [
    {"txn_id": "L1", "date": "2026-09-01", "description": "Wire", "amount": "1000.00", "currency": "USD", "reference": "API-INV-1"},
    {"txn_id": "L2", "date": "2026-09-01", "description": "Card batch net of fee", "amount": "485.00", "currency": "USD", "reference": "API-BATCH-1"},
]


def test_health_endpoint():
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_reconcile_endpoint_flags_mismatch_and_queues_approval():
    resp = client.post("/reconcile", headers=analyst, json={"bank_transactions": BANK, "ledger_transactions": LEDGER})
    assert resp.status_code == 200
    body = resp.json()
    assert body["matched_count"] == 1
    assert body["exception_count"] == 1
    assert len(body["pending_approval_ids"]) == 1


def test_pending_approvals_then_decide():
    client.post("/reconcile", headers=analyst, json={"bank_transactions": BANK, "ledger_transactions": LEDGER})
    pending = client.get("/approvals/pending", headers=reviewer).json()
    assert len(pending) >= 1
    action_id = pending[0]["id"]

    resp = client.post(f"/approvals/{action_id}/decide", headers=reviewer, json={"approve": True})
    assert resp.status_code == 200
    assert resp.json()["status"] == "approved"


def test_deciding_unknown_approval_returns_404():
    resp = client.post("/approvals/999999/decide", headers=reviewer, json={"approve": True})
    assert resp.status_code == 404


def test_audit_report_endpoint():
    resp = client.post(
        "/audit-report", headers=auditor,
        json={"period_label": "2026-09", "reconciliation_summary": {"matched_count": 1, "exception_count": 1, "exceptions": []}},
    )
    assert resp.status_code == 200
    assert "report" in resp.json()


def test_analytics_summary_endpoint():
    legacy = [{key: value for key, value in row.items() if key != "currency"} for row in BANK]
    legacy[0]["amount"] = 1000.0
    resp = client.post(
        "/analytics-summary", headers=analyst,
        json={"transactions": legacy},
    )
    assert resp.status_code == 200
    assert resp.json()["transaction_count"] == 2


def test_audit_log_endpoint_reports_intact_chain():
    resp = client.get("/audit-log", headers=auditor)
    assert resp.status_code == 200
    assert resp.json()["intact"] is True

def test_reconciliation_rejects_invalid_transaction():
    invalid = {**BANK[0], "amount": 1_000_000_001}
    resp = client.post("/reconcile", headers=analyst, json={"bank_transactions": [invalid], "ledger_transactions": LEDGER})
    assert resp.status_code == 422


def test_approval_decision_cannot_be_repeated():
    result = client.post("/reconcile", headers=analyst, json={"bank_transactions": BANK, "ledger_transactions": LEDGER}).json()
    action_id = result["pending_approval_ids"][0]
    path = f"/approvals/{action_id}/decide"
    assert client.post(path, headers=reviewer, json={"approve": False}).status_code == 200
    assert client.post(path, headers=reviewer, json={"approve": True}).status_code == 409


def test_role_boundaries_and_independent_review():
    payload = {"bank_transactions": BANK, "ledger_transactions": LEDGER}
    assert client.get("/approvals/pending").status_code == 401
    assert client.post("/reconcile", headers=reviewer, json=payload).status_code == 403
    result = client.post("/reconcile", headers=analyst, json=payload).json()
    action_id = result["pending_approval_ids"][0]
    path = f"/approvals/{action_id}/decide"
    assert client.post(path, headers=analyst, json={"approve": True}).status_code == 403
    assert client.post(path, headers=reviewer, json={"approve": True, "decided_by": "spoof"}).status_code == 422
    assert client.post(path, headers=reviewer, json={"approve": False}).json()["decided_by"] == "id:b"


def test_idempotency_key_reuses_run_and_approvals():
    headers = {**analyst, "Idempotency-Key": "synthetic-run-1"}
    payload = {"bank_transactions": BANK, "ledger_transactions": LEDGER}
    first = client.post("/reconcile", headers=headers, json=payload)
    assert first.status_code == 200
    assert first.json()["run_id"]
    second = client.post("/reconcile", headers=headers, json=payload)
    assert second.json() == first.json()
    pending = client.get("/approvals/pending", headers=reviewer).json()
    assert [item["id"] for item in pending] == first.json()["pending_approval_ids"]
    assert client.post("/reconcile", headers=headers, json={**payload, "ledger_transactions": []}).status_code == 409


def test_renaming_revocation_and_conflicting_subjects(monkeypatch):
    import os

    headers = {**analyst, "Idempotency-Key": "stable-subject"}
    payload = {"bank_transactions": BANK, "ledger_transactions": LEDGER}
    created = client.post("/reconcile", headers=headers, json=payload)
    assert created.status_code == 200
    identities = json.loads(os.environ["PAYOPS_IDENTITIES"])
    identities[0]["name"] = "Renamed analyst"
    monkeypatch.setenv("PAYOPS_IDENTITIES", json.dumps(identities))
    assert client.post("/reconcile", headers=headers, json=payload).json() == created.json()
    action_id = created.json()["pending_approval_ids"][0]
    assert client.post(f"/approvals/{action_id}/decide", headers=analyst, json={"approve": True}).status_code == 403
    identities[0]["revoked"] = True
    monkeypatch.setenv("PAYOPS_IDENTITIES", json.dumps(identities))
    assert client.post("/reconcile", headers=headers, json=payload).status_code == 401
    identities[1]["id"] = identities[0]["id"]
    monkeypatch.setenv("PAYOPS_IDENTITIES", json.dumps(identities))
    assert client.get("/approvals/pending", headers=reviewer).status_code == 503


def test_financial_validation_and_history_use_stable_scope():
    assert client.get("/session", headers=analyst).json()["roles"] == ["analyst", "reviewer"]
    payload = {"bank_transactions": BANK, "ledger_transactions": LEDGER}
    duplicate = {**payload, "bank_transactions": [BANK[0], {**BANK[0], "txn_id": "B3"}]}
    assert client.post("/reconcile", headers=analyst, json=duplicate).status_code == 422
    mixed = {**payload, "ledger_transactions": [{**LEDGER[0], "currency": "ZAR"}]}
    assert client.post("/reconcile", headers=analyst, json=mixed).status_code == 422
    payload["bank_transactions"] = [{**BANK[0], "amount": "10.10"}]
    payload["ledger_transactions"] = [{**LEDGER[0], "amount": "10.09"}]
    run = client.post("/reconcile", headers=analyst, json=payload).json()
    assert run["matched_count"] == 1
    assert client.get("/reconciliations", headers=analyst).json()[0]["run_id"] == run["run_id"]
    assert client.get("/reconciliations", headers=reviewer).status_code == 403
    assert client.get("/audit-delivery", headers=auditor).json()["pending"] == 0


def test_retry_canonicalizes_exact_amounts_and_issues_one_approval():
    payload = {"bank_transactions": [{**BANK[0], "amount": "10.0"}],
               "ledger_transactions": [{**LEDGER[0], "amount": "-0.00"}]}
    auth_only = {"Authorization": analyst["Authorization"]}
    assert client.post("/reconcile", headers=auth_only, json=payload).status_code == 422
    no_currency = {key: value for key, value in BANK[0].items() if key != "currency"}
    assert client.post("/reconcile", headers=analyst, json={
        "bank_transactions": [no_currency], "ledger_transactions": [],
    }).status_code == 422
    first = client.post("/reconcile", headers=analyst, json=payload)
    assert first.status_code == 200
    canonical = first.json()
    mismatch, = canonical["exceptions"]
    assert mismatch["amount_diff"] == "10.00"
    assert mismatch["ledger_transaction"]["amount"] == "0.00"
    payload["bank_transactions"][0]["amount"] = 10
    payload["ledger_transactions"][0]["amount"] = "0.000"
    assert client.post("/reconcile", headers=analyst, json=payload).json() == canonical
    assert [item["id"] for item in client.get("/approvals/pending", headers=reviewer).json()] == canonical["pending_approval_ids"]


@pytest.mark.parametrize("field,value", [
    ("currency", None), ("currency", "JPY"), ("amount", True), ("amount", 0.01),
    ("amount", "0.005"), ("amount", "1000000000.01"), ("amount", "-1000000000.01"),
])
def test_rejects_ambiguous_or_out_of_range_monetary_input(field, value):
    transaction = {**BANK[0], field: value}
    assert client.post("/reconcile", headers=analyst, json={
        "bank_transactions": [transaction], "ledger_transactions": [],
    }).status_code == 422


def test_signed_amount_limits_preserve_exact_difference():
    response = client.post("/reconcile", headers=analyst, json={
        "bank_transactions": [{**BANK[0], "amount": "-1000000000.00"}],
        "ledger_transactions": [{**LEDGER[0], "amount": "1000000000.00"}],
    })
    assert response.status_code == 200
    assert response.json()["exceptions"][0]["amount_diff"] == "-2000000000.00"
