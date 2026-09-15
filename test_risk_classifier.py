from app.governance.risk_classifier import RiskClassifier


def test_known_low_risk_action_does_not_require_approval():
    result = RiskClassifier().classify("flag_exception")
    assert result.risk_tier == "low"
    assert result.requires_approval is False


def test_known_high_risk_action_requires_approval():
    result = RiskClassifier().classify("auto_resolve_mismatch")
    assert result.risk_tier == "high"
    assert result.requires_approval is True


def test_unknown_action_fails_closed():
    result = RiskClassifier().classify("something_never_registered")
    assert result.risk_tier == "high"
    assert result.requires_approval is True
