# PayOps Agent Mesh

PayOps is a local payment-operations demo for investigating discrepancies between a synthetic bank statement and an internal ledger. It reports reconciliation exceptions, queues high-risk recommendations for a human decision, and records decisions in an audit log.

```mermaid
flowchart LR
    UI[Streamlit console] --> API[FastAPI]
    API --> O[Orchestrator]
    O --> G[Risk classifier and approval queue]
    O --> A[Hash-chained audit log]
    O --> R[Deterministic reconciliation and analytics]
```

## Run the demo

Use Python 3.12. Install the demo dependencies and start the API.

```sh
python -m pip install -r requirements-dev.txt
uvicorn app.main:app --host 127.0.0.1
```

In a second terminal run `streamlit run dashboard_app.py --server.address=127.0.0.1`. Use the two included sample CSVs in the Reconciliation tab, examine the exceptions, record a decision in Approvals and verify the Audit Log. The interactive API contract is at `http://127.0.0.1:8000/docs`.

`AUDIT_LOG_PATH` defaults to `.payops/audit.jsonl`. Narratives use a deterministic local template. The API handles synthetic data only, runs as a single process, and records approval decisions without executing financial actions.

## Validate

```sh
python -m pytest -q --ignore=test_mcp_server.py
```

## Security and limits

Keep the API and console bound to loopback. The demo accepts an operator label for decisions, and approval requests and decisions persist in SQLite beside the audit file. Authenticated roles, reconciliation replay protection and atomic commits across SQLite and the audit file, currency-aware reconciliation, dashboard usability validation and the MCP server remain outstanding. The hash chain detects internal record changes when checked against the earlier chain. Detecting tail deletion requires an external checkpoint. Do not use real payment records.

The original agent modules and dashboard were recovered from tracked history. The configuration and API modules are new implementations.

## Local access control

Set PAYOPS_IDENTITIES to a JSON array of identity records with immutable `id`,
display `name`, `roles`, `sha256`, `expires_at` and optional boolean `revoked`.
Use distinct IDs, cryptographically
random URL-safe bearer tokens with at least 32 random bytes, SHA-256 token
digests, and Unix expiration timestamps. Keep the configuration and tokens
outside source control. Enter your assigned token in the console or send it
in the Authorization header.

Analysts reconcile and run analytics. Reviewers list requests and record
decisions. Auditors read the audit trail and create audit reports. Reviewers
cannot decide their own requests. Preexisting requests without a verified
submitter need a new reconciliation before they can be reviewed.

Send an Idempotency-Key header to persist a reconciliation and its
approval requests in one SQLite transaction. Reusing the key with the
same authenticated analyst and ordered payload returns the stored result.
Conflicting reuse returns HTTP 409. Requests without a key retain the
original behavior. Keyed reconciliations and approval decisions enqueue audit events in their
SQLite transactions. The single-process demo retries pending delivery on
keyed reconciliation and audit reads. The chain stores each event ID to
prevent duplicate appends after interruption. Keep one API process and one
audit writer. A malformed or partially written audit line requires operator
repair from trusted evidence before delivery can continue. External
checkpoints are required to detect tail truncation.
