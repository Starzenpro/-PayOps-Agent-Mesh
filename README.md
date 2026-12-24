# PayOps Agent Mesh

**[Open the live Python app ↗](https://starzenpro-payops.streamlit.app/)** · [Instant browser version](https://starzenpro.github.io/Starzenpro/#payops)

Reconcile a sample ledger, record a review decision and verify audit delivery. The [server app](cloud/streamlit_app.py) runs on Streamlit Community Cloud. If it is asleep, select the wake-up option and allow time for startup. Use sample data only. Temporary state can reset.

Compare a bank statement with a ledger and route exceptions to a separate reviewer. The FastAPI service records decisions in SQLite and maintains an audit log. The demo uses synthetic data and cannot move money.

![Analyst console with five matches, four exceptions and one approval request](docs/demo.jpg)

## Run locally

Use two terminals and keep the one-hour credentials printed by the launcher private. Run these commands from the repository root in a Bash terminal with Python 3.12.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python demo.py
```

In the second terminal, start the console from the same folder.

```bash
source .venv/bin/activate
streamlit run dashboard_app.py --server.address 127.0.0.1
```

1. Open the [console](http://127.0.0.1:8501) and enter the analyst token. Choose **Reconciliations → Run sample reconciliation**.
2. Check for **5 matches, 4 exceptions and 1 approval request**. Run the sample again to replay the stored result with the same idempotency key.
3. Switch to the reviewer token. Open **Approvals**, inspect the request and record a decision.
4. Switch to the auditor token. Open **Audit delivery** to inspect pending events and verify the local chain.

For a custom synthetic run, use the CSV headers in the [statement](sample_bank_statement.csv) and [ledger](sample_internal_ledger.csv). Use a new key when the payload changes.

## Verification and storage

Run `python -m pytest -q` to exercise the API, persistence, role boundaries, MCP tools and audit handling. Explore the [API contract](http://127.0.0.1:8000/docs). The default audit file is `.payops/audit.jsonl`. Keep the database and logs private. Use a single API process.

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
