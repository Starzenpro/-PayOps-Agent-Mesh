"""
Risk-tiering for every action the agent mesh can take.

Job-spec framing: an "AI-native Payments Operating System" doing
agentic reconciliation/audit/analytics needs a governance layer that
decides, per action, whether it can run unattended or needs a human in
the loop — before it touches money or an audit trail.
"""
from __future__ import annotations

from dataclasses import dataclass

# Static registry rather than an LLM judgment call: which actions require
# human approval is a compliance decision, not something that should
# drift with model behaviour.
_RISK_REGISTRY: dict[str, tuple[str, bool]] = {
    # action_name: (risk_tier, requires_approval)
    "flag_exception": ("low", False),
    "generate_audit_report": ("low", False),
    "generate_analytics_summary": ("low", False),
    "suggest_match": ("medium", False),
    "auto_resolve_mismatch": ("high", True),
    "adjust_ledger_entry": ("high", True),
    "close_reconciliation_period": ("high", True),
}


@dataclass(frozen=True)
class RiskClassification:
    action: str
    risk_tier: str
    requires_approval: bool


class RiskClassifier:
    def classify(self, action: str) -> RiskClassification:
        risk_tier, requires_approval = _RISK_REGISTRY.get(action, ("high", True))
        # Unknown actions default to high-risk + approval-required
        # (fail closed, not open).
        return RiskClassification(action=action, risk_tier=risk_tier, requires_approval=requires_approval)

    def known_actions(self) -> list[str]:
        return sorted(_RISK_REGISTRY.keys())
