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
python demo.py
```

The launcher displays separate analyst, reviewer and auditor tokens for one hour. Keep them private and use only synthetic records. Restart to issue fresh tokens.

In a second terminal run `streamlit run dashboard_app.py --server.address=127.0.0.1`. Use the two included sample CSVs in the Reconciliation tab, examine the exceptions, record a decision in Approvals and verify the Audit Log. The interactive API contract is at `http://127.0.0.1:8000/docs`.

`AUDIT_LOG_PATH` defaults to `.payops/audit.jsonl`. Narratives use a deterministic local template. The API handles synthetic data only, runs as a single process, and records approval decisions without executing financial actions.

## Validate

```sh
python -m pytest -q
```

## Security and limits

Bind the API, MCP server and console to loopback and use synthetic records.
Reconciliation and decisions persist in SQLite beside the audit file.

## Containers

For preconfigured identities, export `PAYOPS_IDENTITIES` in your shell and run
`docker compose --profile dashboard up --build`. Open `http://127.0.0.1:8501`.
A named volume retains the audit log and approval database across restarts.
The interactive launcher is for local Python sessions only.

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

Send an `Idempotency-Key` header for every reconciliation, and reuse the key
for each retry. The same stable analyst ID and equivalent ordered payload
return the stored result and approval IDs. Conflicting reuse returns HTTP 409.
Keys from older payload formats can return 409 because their fingerprints
predate this contract. Consult the existing run history before deciding
whether to submit new work.
Historical name-attributed records retain their original ownership text.
Pending requests with unverifiable submitters need fresh reconciliation.

Each transaction requires `USD`, `ZAR`, `EUR`, or `GBP`. All transactions in
one reconciliation use the same currency. Send decimal strings or whole JSON
numbers within ±1,000,000,000. Amounts must be exact multiples of one cent.
The calculation uses Decimal and half-even rounding for cent differences.
New transaction amounts and differences serialize as fixed two-place JSON
strings. Equivalent amounts such as `10`, `"10.0"`, and `"10.00"` produce the
same fingerprint. Existing stored results retain their historical format.
Duplicate transaction IDs or references on one side are rejected.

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

Authenticated discovery intentionally shares the same static tool names and
schemas across roles for client interoperability. Discovery grants no
execution rights and contains no run, transaction or approval data.
Each invocation enforces its role and ownership policy. Audit verification
reports local chain integrity and pending delivery separately. External
checkpoint verification requires an independent copy.

For the operations console, run `streamlit run dashboard_app.py --server.address 127.0.0.1`.
Enter an analyst token, upload the two tracked synthetic CSVs, and supply a
stable idempotency key. Reuse the same key and payload to replay the stored run. Use the
reviewer token to decide the pending action and the auditor token to check
outbox delivery and the hash chain.
