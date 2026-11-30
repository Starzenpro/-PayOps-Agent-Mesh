"""
Reconciliation agent: matches bank-statement transactions against the
internal ledger by reference, classifies each pair as matched / an
amount mismatch / a one-sided exception, and asks the narrative
provider for a plain-English summary. All matching logic is
deterministic (no LLM in the numbers path) — see
app/providers/claude_provider.py for why.
"""
from __future__ import annotations
from decimal import Decimal, ROUND_HALF_EVEN

from app.config import get_settings
from app.providers.claude_provider import get_narrative_provider

settings = get_settings()

SYSTEM_PROMPT = (
    "You are a payments reconciliation analyst. Summarise the reconciliation "
    "result for an operations lead in 2-3 sentences: how much was matched "
    "cleanly, what needs attention, and the single most important exception "
    "to look at first."
)


class ReconciliationAgent:
    def __init__(self, amount_tolerance: float | None = None) -> None:
        self._tolerance = amount_tolerance if amount_tolerance is not None else settings.reconciliation_amount_tolerance
        self._narrator = get_narrative_provider()

    def reconcile(self, bank_transactions: list[dict], ledger_transactions: list[dict]) -> dict:
        bank_by_ref = {t["reference"]: t for t in bank_transactions}
        ledger_by_ref = {t["reference"]: t for t in ledger_transactions}

        matches = []
        exceptions = []

        for ref, bank_txn in bank_by_ref.items():
            if ref not in ledger_by_ref:
                exceptions.append(
                    {
                        "type": "bank_only",
                        "reference": ref,
                        "bank_transaction": bank_txn,
                        "reason": "Present on the bank statement with no matching ledger entry.",
                    }
                )
                continue
            ledger_txn = ledger_by_ref[ref]
            diff = (Decimal(str(bank_txn["amount"])) - Decimal(str(ledger_txn["amount"]))).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_EVEN,
            )
            if abs(diff) <= Decimal(str(self._tolerance)):
                matches.append({"reference": ref, "bank_transaction": bank_txn, "ledger_transaction": ledger_txn})
            else:
                exceptions.append(
                    {
                        "type": "amount_mismatch",
                        "reference": ref,
                        "bank_transaction": bank_txn,
                        "ledger_transaction": ledger_txn,
                        "amount_diff": float(diff),
                        "reason": (
                            f"Bank amount and ledger amount differ by {diff:.2f} "
                            "(commonly a processor fee not yet booked internally)."
                        ),
                    }
                )

        for ref, ledger_txn in ledger_by_ref.items():
            if ref not in bank_by_ref:
                exceptions.append(
                    {
                        "type": "ledger_only",
                        "reference": ref,
                        "ledger_transaction": ledger_txn,
                        "reason": "Booked internally but not yet reflected on the bank statement (often a timing difference).",
                    }
                )

        summary_lines = [
            f"Reconciliation processed {len(bank_transactions)} bank and {len(ledger_transactions)} ledger transactions.",
            f"{len(matches)} matched cleanly within tolerance ({self._tolerance}).",
            f"{len(exceptions)} exceptions require review.",
        ]
        if exceptions:
            top = exceptions[0]
            summary_lines.append(f"Top exception: {top['type']} on reference {top['reference']} — {top['reason']}")

        narrative = self._narrator.narrate(SYSTEM_PROMPT, "\n".join(summary_lines))

        return {
            "matched_count": len(matches),
            "exception_count": len(exceptions),
            "matches": matches,
            "exceptions": exceptions,
            "narrative": narrative,
        }
