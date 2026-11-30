"""Local synthetic reconciliation API."""
from dataclasses import asdict
from datetime import date
from hashlib import sha256
import json
from threading import Lock
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.agents.orchestrator import Orchestrator
from app.auth import Identity, require_role
from app.governance.sqlite_approvals import IdempotencyConflict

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
    model_config = ConfigDict(extra='forbid')
    approve: bool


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
def reconcile(request: Reconciliation, identity: Identity = Depends(require_role('analyst')),
              idempotency_key: Annotated[str | None, Header(min_length=1, max_length=128)] = None):
    with operation_lock:
        if idempotency_key is None:
            return orchestrator.run_reconciliation(records(request.bank_transactions), records(request.ledger_transactions),
                                                   actor=identity.subject, authenticated_subject=True)
        fingerprint = sha256(json.dumps(request.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()
        try:
            result, _ = orchestrator.approval_queue.reconcile_once(
                identity.subject, idempotency_key, fingerprint,
                lambda: orchestrator.reconciliation_agent.reconcile(
                    records(request.bank_transactions), records(request.ledger_transactions),
                ),
                orchestrator.risk_classifier.classify("auto_resolve_mismatch").risk_tier,
                authenticated_subject=True,
            )
        except IdempotencyConflict:
            raise HTTPException(409, "Idempotency key already used for another request") from None
        orchestrator.approval_queue.deliver_audit(orchestrator.audit_log)
        return result


@app.get("/approvals/pending")
def pending(identity: Identity = Depends(require_role('reviewer'))):
    with operation_lock:
        return [asdict(action) for action in orchestrator.approval_queue.pending()]


@app.post("/approvals/{action_id}/decide")
def decide(action_id: int, request: Decision, identity: Identity = Depends(require_role('reviewer'))):
    with operation_lock:
        try:
            owner = orchestrator.approval_queue.get(action_id).payload.get("requested_by_subject")
            if not owner or owner == identity.subject:
                raise HTTPException(403, "Independent review requires a known submitter")
            return orchestrator.decide_pending_action(action_id, request.approve, identity.subject)
        except KeyError:
            raise HTTPException(404, "Approval not found") from None
        except ValueError:
            raise HTTPException(409, "Approval already decided") from None


@app.post("/audit-report")
def audit_report(request: AuditRequest, identity: Identity = Depends(require_role('auditor'))):
    with operation_lock:
        return orchestrator.run_audit_report(request.period_label, request.reconciliation_summary, actor=identity.subject)


@app.post("/analytics-summary")
def analytics_summary(request: AnalyticsRequest, identity: Identity = Depends(require_role('analyst'))):
    with operation_lock:
        return orchestrator.run_analytics_summary(records(request.transactions), actor=identity.subject)


@app.get("/audit-log")
def audit_log(identity: Identity = Depends(require_role('auditor'))):
    with operation_lock:
        delivered = orchestrator.approval_queue.deliver_audit(orchestrator.audit_log)
        intact, error = orchestrator.audit_log.verify_chain()
        return {"intact": intact, "delivery_complete": delivered, "error": error, "entries": [asdict(entry) for entry in orchestrator.audit_log.all_entries()]}
