"""
Financial analytics agent: computes volume/KPI figures and flags
anomalous transactions by z-score, then narrates the findings. Kept
symmetrical with CargoSense AI's anomaly detector — the same
"explainable statistics first, LLM writes the summary" pattern reused
across both portfolio projects.
"""
from __future__ import annotations

import statistics

from app.config import get_settings
from app.providers.claude_provider import get_narrative_provider

settings = get_settings()

SYSTEM_PROMPT = (
    "You are a payments financial analyst. Summarise transaction volume "
    "and any flagged anomalies for an operations lead in 2-3 sentences. "
    "Do not restate every number — highlight what needs attention."
)


class AnalyticsAgent:
    def __init__(self, z_threshold: float | None = None) -> None:
        self._z_threshold = z_threshold if z_threshold is not None else settings.anomaly_z_threshold
        self._narrator = get_narrative_provider()

    def summarize(self, transactions: list[dict]) -> dict:
        amounts = [t["amount"] for t in transactions]
        total_volume = round(sum(amounts), 2)
        count = len(amounts)

        anomalies = []
        if count >= 2:
            mean = statistics.fmean(amounts)
            stdev = statistics.pstdev(amounts) or 1e-6
            for t in transactions:
                z = (t["amount"] - mean) / stdev
                if abs(z) >= self._z_threshold:
                    anomalies.append(
                        {
                            "txn_id": t["txn_id"],
                            "amount": t["amount"],
                            "z_score": round(z, 3),
                            "reason": f"{abs(z):.2f} standard deviations from the batch mean.",
                        }
                    )

        prompt_lines = [
            f"Total volume: {total_volume}",
            f"Transaction count: {count}",
            f"Anomalies flagged: {len(anomalies)}",
        ]
        for a in anomalies[:3]:
            prompt_lines.append(f"- {a['txn_id']}: amount {a['amount']} ({a['reason']})")

        narrative = self._narrator.narrate(SYSTEM_PROMPT, "\n".join(prompt_lines))

        return {
            "total_volume": total_volume,
            "transaction_count": count,
            "anomalies": anomalies,
            "narrative": narrative,
        }
