# Governance Framework

## Risk tiers

| Tier | Meaning | Examples in this repo | Executes automatically? |
|---|---|---|---|
| Low | Read-only or purely informational | `flag_exception`, `generate_audit_report`, `generate_analytics_summary` | Yes |
| Medium | Suggests an action but doesn't take it | `suggest_match` | Yes (suggestion only) |
| High | Changes financial records or closes a period | `auto_resolve_mismatch`, `adjust_ledger_entry`, `close_reconciliation_period` | **No — requires human approval** |
| Unknown | Any action not in the registry | — | **No — fails closed as high-risk** |

The registry lives in `app/governance/risk_classifier.py` as a static
mapping, deliberately not an LLM judgment call — which actions require
sign-off is a compliance decision that shouldn't drift with model
behaviour or prompt changes.

## Approval workflow

1. The orchestrator classifies an action's risk tier before doing
   anything else.
2. Low/medium-risk actions execute immediately and are logged.
3. High-risk actions are **not executed**. They're submitted to
   `ApprovalQueue` and the *request* is logged (not the outcome, since
   there isn't one yet).
4. A human (via `POST /approvals/{id}/decide`, or the dashboard's
   Approvals tab) approves or rejects. That decision is logged with
   `decided_by`.
5. In this portfolio build, "approve" records the decision; wiring an
   approved `auto_resolve_mismatch` through to an actual ledger-write
   is deliberately left as the next integration step once there's a
   real ledger system to write to (see `docs/api.md` for the exact
   payload shape an integration would consume).

## Audit trail

Every action — executed or merely requested — is written to a
hash-chained log (`app/governance/audit_log.py`). `GET /audit-log`
returns both the entries and an `intact` boolean from `verify_chain()`,
so an auditor doesn't have to trust the log file, they can verify it.

## What this does *not* claim to be

This is a portfolio-scale governance layer, not a certified compliance
system. Before any real deployment:

- [ ] Replace the in-memory `ApprovalQueue` with a persisted store and
      real notifications (Slack/Teams/email) to the approver
- [ ] Add authentication/authorization in front of the FastAPI service
      — `decided_by` is currently a free-text field, not an
      authenticated identity
- [ ] Define retention and access-control policy for the audit log
      itself
- [ ] Have a compliance/legal review confirm the risk-tier registry
      against actual regulatory requirements for the jurisdiction in
      question
