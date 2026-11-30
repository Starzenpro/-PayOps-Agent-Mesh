"""Local synthetic reconciliation API."""
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
from threading import Lock
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.agents.orchestrator import Orchestrator
from app.auth import Identity, authenticate, require_role
from app.governance.sqlite_approvals import IdempotencyConflict

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class Transaction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    txn_id: Text
    date: date
    description: Text
    amount: Decimal = Field(ge=-1_000_000_000, le=1_000_000_000, allow_inf_nan=False, decimal_places=2)
    reference: Text
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")] = "USD"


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


@app.get("/session")
def session(identity: Identity = Depends(authenticate)):
    return {"name": identity.name, "roles": sorted(identity.roles)}


@app.get("/reconciliations")
def recent_reconciliations(limit: Annotated[int, Query(ge=1, le=10)] = 5,
                           identity: Identity = Depends(require_role("analyst"))):
    return orchestrator.approval_queue.recent_runs(identity.subject, limit)


def records(transactions: list[Transaction]) -> list[dict]:
    return [{**transaction.model_dump(mode="json"), "amount": float(transaction.amount)}
            for transaction in transactions]


@app.post("/reconcile")
def reconcile(request: Reconciliation, identity: Identity = Depends(require_role('analyst')),
              idempotency_key: Annotated[str | None, Header(min_length=1, max_length=128)] = None):
    for batch in (request.bank_transactions, request.ledger_transactions):
        if len({row.txn_id for row in batch}) != len(batch) or len({row.reference for row in batch}) != len(batch):
            raise HTTPException(422, "Duplicate transaction ID or reference within one input")
    if len({row.currency for row in request.bank_transactions + request.ledger_transactions}) > 1:
        raise HTTPException(422, "Reconciliation requires a single currency")
    bank, ledger = records(request.bank_transactions), records(request.ledger_transactions)
    with operation_lock:
        if idempotency_key is not None and idempotency_key.startswith("generated:"):
            raise HTTPException(422, "Idempotency key uses a reserved prefix")
        request_key = idempotency_key if idempotency_key is not None else f"generated:{uuid4()}"
        fingerprint = sha256(json.dumps({"bank": bank, "ledger": ledger}, sort_keys=True).encode()).hexdigest()
        try:
            result, _ = orchestrator.approval_queue.reconcile_once(
                identity.subject, request_key, fingerprint,
                lambda: orchestrator.reconciliation_agent.reconcile(bank, ledger),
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
        delivered = orchestrator.approval_queue.audit_delivery_status()["pending"] == 0
        intact, error = orchestrator.audit_log.verify_chain()
        return {"intact": intact, "delivery_complete": delivered, "error": error, "entries": [asdict(entry) for entry in orchestrator.audit_log.all_entries()]}


@app.get("/audit-delivery")
def delivery_status(identity: Identity = Depends(require_role('auditor'))):
    return orchestrator.approval_queue.audit_delivery_status()


@app.post("/audit-delivery")
def retry_delivery(identity: Identity = Depends(require_role('auditor'))):
    with operation_lock:
        complete = orchestrator.approval_queue.deliver_audit(orchestrator.audit_log)
        return {"complete": complete, **orchestrator.approval_queue.audit_delivery_status()}
