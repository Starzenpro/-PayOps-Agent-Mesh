"""
Orchestrator: the single entry point the API (and, in principle, an n8n
workflow or an MCP client) calls to run an agentic action. It is the
governance chokepoint — every action passes through the risk
classifier and the audit log before or instead of executing, per its
risk tier:

    low / medium risk  -> execute immediately, log the outcome
    high risk          -> do NOT execute; submit to the approval queue
                           and log that a request was made

This mirrors the job spec's emphasis on agentic workflows that are
practical but governed — not a chatbot that can freely rewrite ledger
entries.
"""
from __future__ import annotations

from app.agents.analytics_agent import AnalyticsAgent
from app.agents.audit_agent import AuditAgent
from app.agents.reconciliation_agent import ReconciliationAgent
from app.config import get_settings
from pathlib import Path

from app.governance.sqlite_approvals import SQLiteApprovalQueue
from app.governance.audit_log import AuditLog
from app.governance.risk_classifier import RiskClassifier




class Orchestrator:
    def __init__(self) -> None:
        self.risk_classifier = RiskClassifier()
        self.audit_log = AuditLog(get_settings().audit_log_path)
        self.approval_queue = SQLiteApprovalQueue(str(Path(get_settings().audit_log_path).with_suffix(".approvals.sqlite3")))
        self.reconciliation_agent = ReconciliationAgent()
        self.audit_agent = AuditAgent()
        self.analytics_agent = AnalyticsAgent()

    def run_reconciliation(self, bank_transactions: list[dict], ledger_transactions: list[dict], actor: str = "system") -> dict:
        classification = self.risk_classifier.classify("flag_exception")
        result = self.reconciliation_agent.reconcile(bank_transactions, ledger_transactions)

        self.audit_log.append(
            actor=actor,
            action="run_reconciliation",
            details={"matched_count": result["matched_count"], "exception_count": result["exception_count"]},
            risk_tier=classification.risk_tier,
        )

        # Any amount-mismatch exception is a candidate for auto-resolution.
        # Resolving it is HIGH risk (it implies adjusting a ledger entry),
        # so it never executes here — it's queued for human sign-off.
        pending_ids = []
        resolve_classification = self.risk_classifier.classify("auto_resolve_mismatch")
        for exc in result["exceptions"]:
            if exc["type"] == "amount_mismatch":
                pending = self.approval_queue.submit(
                    action="auto_resolve_mismatch",
                    payload={**exc, "requested_by": actor},
                    risk_tier=resolve_classification.risk_tier,
                )
                pending_ids.append(pending.id)
                self.audit_log.append(
                    actor=actor,
                    action="request_auto_resolve_mismatch",
                    details={"reference": exc["reference"], "amount_diff": exc.get("amount_diff")},
                    risk_tier=resolve_classification.risk_tier,
                )

        result["pending_approval_ids"] = pending_ids
        return result

    def run_audit_report(self, period_label: str, reconciliation_summary: dict, actor: str = "system") -> dict:
        classification = self.risk_classifier.classify("generate_audit_report")
        result = self.audit_agent.generate_report(period_label, reconciliation_summary)
        self.audit_log.append(
            actor=actor,
            action="generate_audit_report",
            details={"period_label": period_label},
            risk_tier=classification.risk_tier,
        )
        return result

    def run_analytics_summary(self, transactions: list[dict], actor: str = "system") -> dict:
        classification = self.risk_classifier.classify("generate_analytics_summary")
        result = self.analytics_agent.summarize(transactions)
        self.audit_log.append(
            actor=actor,
            action="generate_analytics_summary",
            details={"transaction_count": result["transaction_count"], "anomaly_count": len(result["anomalies"])},
            risk_tier=classification.risk_tier,
        )
        return result

    def decide_pending_action(self, action_id: int, approve: bool, decided_by: str) -> dict:
        pending = self.approval_queue.decide(action_id, approve=approve, decided_by=decided_by)
        self.audit_log.append(
            actor=decided_by,
            action="approve_action" if approve else "reject_action",
            details={"pending_action_id": action_id, "underlying_action": pending.action},
            risk_tier=pending.risk_tier,
        )
        return {
            "id": pending.id,
            "action": pending.action,
            "status": pending.status.value,
            "decided_by": pending.decided_by,
        }
