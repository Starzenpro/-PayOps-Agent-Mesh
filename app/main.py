"""Local synthetic reconciliation API."""
from dataclasses import asdict
from datetime import date
from threading import Lock
from typing import Annotated

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.agents.orchestrator import Orchestrator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class Transaction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    txn_id: Text
    date: date
    description: Text
    amount: float = Field(ge=-1_000_000_000, le=1_000_000_000, allow_inf_nan=False)
    reference: Text


Batch = Annotated[list[Transaction], Field(max_length=1000)]


class Reconciliation(BaseModel):
    bank_transactions: Batch
    ledger_transactions: Batch


class Decision(BaseModel):
    approve: bool
    decided_by: Text


class AuditRequest(BaseModel):
    period_label: Text
    reconciliation_summary: dict


class AnalyticsRequest(BaseModel):
    transactions: Batch


app = FastAPI(title="PayOps Synthetic Operations")
orchestrator = Orchestrator()
operation_lock = Lock()


@app.get("/health")
def health():
    return {"status": "ok", "mode": "synthetic"}


def records(transactions: list[Transaction]) -> list[dict]:
    return [transaction.model_dump(mode="json") for transaction in transactions]


@app.post("/reconcile")
def reconcile(request: Reconciliation):
    with operation_lock:
        return orchestrator.run_reconciliation(records(request.bank_transactions), records(request.ledger_transactions))


@app.get("/approvals/pending")
def pending():
    with operation_lock:
        return [asdict(action) for action in orchestrator.approval_queue.pending()]


@app.post("/approvals/{action_id}/decide")
def decide(action_id: int, request: Decision):
    with operation_lock:
        try:
            return orchestrator.decide_pending_action(action_id, request.approve, request.decided_by)
        except KeyError:
            raise HTTPException(404, "Approval not found") from None
        except ValueError:
            raise HTTPException(409, "Approval already decided") from None


@app.post("/audit-report")
def audit_report(request: AuditRequest):
    with operation_lock:
        return orchestrator.run_audit_report(request.period_label, request.reconciliation_summary)


@app.post("/analytics-summary")
def analytics_summary(request: AnalyticsRequest):
    with operation_lock:
        return orchestrator.run_analytics_summary(records(request.transactions))


@app.get("/audit-log")
def audit_log():
    with operation_lock:
        intact, error = orchestrator.audit_log.verify_chain()
        return {"intact": intact, "error": error, "entries": [asdict(entry) for entry in orchestrator.audit_log.all_entries()]}
