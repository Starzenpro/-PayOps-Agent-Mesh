# API Reference

Interactive Swagger UI is available at `/docs` once the service is
running. Summary below.

## `GET /health`
Liveness probe. Returns audit-log integrity status alongside `ok`.

## `POST /reconcile`
Body: `{ "bank_transactions": [...], "ledger_transactions": [...] }`
(each transaction: `txn_id`, `date`, `description`, `amount`, `reference`,
and explicit `currency`). Supported currencies are USD, ZAR, EUR, and GBP,
with one currency per run. Use a decimal string for fractional input. New
results serialize amounts and differences as fixed two-place JSON strings.
An authenticated analyst must supply an `Idempotency-Key` header and reuse it
with the same ordered payload on retries. The older reference n8n workflow
requires this header and authenticated API configuration before use.

Returns matched/exception counts, the exception list (typed
`bank_only` / `ledger_only` / `amount_mismatch`), a narrative summary,
and `pending_approval_ids` — any amount mismatches queued for human
sign-off.

## `POST /audit-report`
Body: `{ "period_label": "2026-09", "reconciliation_summary": {...} }`
(pass through the object returned by `/reconcile`). Returns a
narrative audit-prep report.

## `POST /analytics-summary`
Body: `{ "transactions": [...] }`. Returns total volume, transaction
count, any z-score anomalies, and a narrative.

## `GET /approvals/pending`
Lists actions currently awaiting human approval.

## `POST /approvals/{action_id}/decide`
Body: `{ "approve": true, "decided_by": "your-name" }`. Approves or
rejects a pending action. Returns 404 for an unknown id, 409 if it was
already decided.

## `GET /audit-log`
Returns every log entry plus `intact` (bool) from the hash-chain
verification.

## MCP tools
Running `python app/mcp_server.py` exposes `reconcile`,
`generate_audit_report`, `generate_analytics_summary`,
`list_pending_approvals`, and `decide_pending_action` as MCP tools over
the same underlying orchestrator — see `docs/architecture.md`.
