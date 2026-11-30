from app.agents.reconciliation_agent import ReconciliationAgent

BANK = [
    {"txn_id": "B1", "date": "2026-09-01", "description": "Wire", "amount": 1000.00, "reference": "INV-1"},
    {"txn_id": "B2", "date": "2026-09-01", "description": "Card batch", "amount": 500.00, "reference": "BATCH-1"},
    {"txn_id": "B3", "date": "2026-09-02", "description": "Unmatched", "amount": 250.00, "reference": "INV-999"},
]

LEDGER = [
    {"txn_id": "L1", "date": "2026-09-01", "description": "Wire", "amount": 1000.00, "reference": "INV-1"},
    {"txn_id": "L2", "date": "2026-09-01", "description": "Card batch net of fee", "amount": 485.00, "reference": "BATCH-1"},
    {"txn_id": "L3", "date": "2026-09-03", "description": "Pending wire", "amount": 75.00, "reference": "INV-777"},
]


def test_exact_match_within_tolerance():
    result = ReconciliationAgent().reconcile(BANK, LEDGER)
    matched_refs = [m["reference"] for m in result["matches"]]
    assert "INV-1" in matched_refs
    assert result["matched_count"] == 1


def test_amount_mismatch_detected():
    result = ReconciliationAgent().reconcile(BANK, LEDGER)
    mismatch = next(e for e in result["exceptions"] if e["reference"] == "BATCH-1")
    assert mismatch["type"] == "amount_mismatch"
    assert mismatch["amount_diff"] == "15.00"


def test_half_even_at_legacy_half_cent_boundaries():
    bank, ledger = BANK[0], LEDGER[0]
    agent = ReconciliationAgent()
    assert agent.reconcile([{**bank, "amount": "0.005"}], [{**ledger, "amount": "0.00"}])["matched_count"] == 1
    result = agent.reconcile([{**bank, "amount": "0.015"}], [{**ledger, "amount": "0.00"}])
    assert result["exceptions"][0]["amount_diff"] == "0.02"


def test_bank_only_and_ledger_only_exceptions():
    result = ReconciliationAgent().reconcile(BANK, LEDGER)
    types_by_ref = {e["reference"]: e["type"] for e in result["exceptions"]}
    assert types_by_ref["INV-999"] == "bank_only"
    assert types_by_ref["INV-777"] == "ledger_only"


def test_narrative_is_produced():
    result = ReconciliationAgent().reconcile(BANK, LEDGER)
    assert isinstance(result["narrative"], str)
    assert len(result["narrative"]) > 0
