"""
Audit & reporting prep agent: turns a reconciliation summary into an
audit-ready narrative report. Job-spec mapping: "audit prep" as one of
the named agentic workflows for the AI-native Payments Operating
System.
"""
from __future__ import annotations

import time

from app.providers.claude_provider import get_narrative_provider

SYSTEM_PROMPT = (
    "You are drafting an internal audit-prep summary for a payments "
    "operations period. Be factual and concise. Structure: (1) scope and "
    "totals, (2) exceptions and their disposition, (3) any items still "
    "requiring sign-off. Do not speculate beyond the figures given."
)


class AuditAgent:
    def __init__(self) -> None:
        self._narrator = get_narrative_provider()

    def generate_report(self, period_label: str, reconciliation_summary: dict) -> dict:
        matched = reconciliation_summary.get("matched_count", 0)
        exceptions = reconciliation_summary.get("exception_count", 0)
        exception_types = {}
        for exc in reconciliation_summary.get("exceptions", []):
            exception_types[exc["type"]] = exception_types.get(exc["type"], 0) + 1

        prompt_lines = [
            f"Audit period: {period_label}",
            f"Matched transactions: {matched}",
            f"Total exceptions: {exceptions}",
            f"Exception breakdown: {exception_types}",
        ]
        report = self._narrator.narrate(SYSTEM_PROMPT, "\n".join(prompt_lines))

        return {"report": report, "generated_at": time.time()}
