from app.agents.analytics_agent import AnalyticsAgent

TRANSACTIONS = [
    {"txn_id": "T1", "date": "2026-09-01", "description": "a", "amount": 1000.0, "reference": "R1"},
    {"txn_id": "T2", "date": "2026-09-01", "description": "b", "amount": 1050.0, "reference": "R2"},
    {"txn_id": "T3", "date": "2026-09-01", "description": "c", "amount": 980.0, "reference": "R3"},
    {"txn_id": "T4", "date": "2026-09-01", "description": "d", "amount": 25000.0, "reference": "R4"},
]


def test_computes_total_volume_and_count():
    result = AnalyticsAgent().summarize(TRANSACTIONS)
    assert result["transaction_count"] == 4
    assert result["total_volume"] == sum(t["amount"] for t in TRANSACTIONS)


def test_flags_extreme_outlier():
    result = AnalyticsAgent(z_threshold=1.5).summarize(TRANSACTIONS)
    flagged_ids = [a["txn_id"] for a in result["anomalies"]]
    assert "T4" in flagged_ids


def test_no_anomalies_for_uniform_amounts():
    uniform = [{**t, "amount": 100.0} for t in TRANSACTIONS]
    result = AnalyticsAgent().summarize(uniform)
    assert result["anomalies"] == []
