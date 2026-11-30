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

Bind the API, MCP server and console to loopback and use synthetic records.
Reconciliation and decisions persist in SQLite beside the audit file.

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

Send an `Idempotency-Key` header for repeatable demonstrations. Reusing the
key with the same stable analyst ID and ordered payload returns the stored
result. Conflicting reuse returns HTTP 409. Calls without a key still persist
under a generated key and cannot be safely retried with the same semantics.
Historical name-attributed records retain their original ownership text.
Pending requests with unverifiable submitters need fresh reconciliation.

Reconciliation accepts amounts with up to two decimal places and one
three-letter currency per run. Legacy clients default to USD when currency
is omitted. Duplicate transaction IDs or references on one side are rejected.
The calculation uses Decimal cents with half-even rounding. Response amounts
remain JSON numbers.

Reconciliations and decisions enqueue audit events transactionally. Audit
reports and analytics summaries also use the outbox. The auditor can see
pending counts, attempts and the oldest sanitized failure via
`GET /audit-delivery`, and retry a batch via `POST /audit-delivery`. Keep one
API process and one writer. Restore malformed audit content from trusted
evidence before retrying delivery.

For an external checkpoint, securely retain a verified entry's sequence
number, entry hash, UTC timestamp and the audit file identity outside this
service. On recovery, verify the chain, find that exact sequence and compare
its hash, then check the outbox independently. Missing or mismatched
checkpoint entries indicate a recovery discrepancy. An intact current chain
alone cannot establish historical completeness or delivery.

## Read-only MCP

With the same `AUDIT_LOG_PATH` and bearer configuration as the API, start
`uvicorn app.mcp_server:app --host 127.0.0.1 --port 8001`. Configure a
Streamable HTTP MCP client with `http://127.0.0.1:8001/mcp` and its assigned
Authorization bearer header. The six tools cover run summaries, transaction
and exception lookup, approval status, risk summaries and local audit
verification. Analysts can access their own verified runs, reviewers can
read approval state, and auditors can inspect both. Run `python -m pytest -q`
to verify authentication, discovery and read-only calls against stored fixtures.

For the operations console, run `streamlit run dashboard_app.py --server.address 127.0.0.1`.
Enter an analyst token and upload the two tracked synthetic CSVs, then select
the stored run. Repeating the upload replays the same request. Use the
reviewer token to decide the pending action and the auditor token to check
outbox delivery and the hash chain.
