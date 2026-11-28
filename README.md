# PayOps Agent Mesh

Governed agentic workflows for payments operations — reconciliation,
audit prep, and financial analytics — built as a direct, hands-on
match to an AI Automation Engineer role scoped around an AI-native
Payments Operating System: Claude/Anthropic APIs, Python, n8n, and MCP,
with risk-tiered approval gating and a tamper-evident audit log.

Runs entirely offline out of the box (no Anthropic API key required to
clone, test, or demo it) and switches to real Claude narratives the
moment a key is supplied — see
[Design decisions](docs/architecture.md#design-decisions-worth-calling-out).

## What it does

| Endpoint | Capability |
|---|---|
| `POST /reconcile` | Matches bank vs. internal-ledger transactions by reference; classifies exceptions (bank-only / ledger-only / amount mismatch); queues amount mismatches for human approval before any correction |
| `POST /audit-report` | Turns a reconciliation summary into an audit-ready narrative |
| `POST /analytics-summary` | Transaction volume + z-score anomaly detection with a narrative write-up |
| `GET/POST /approvals/*` | Human-in-the-loop approval queue for high-risk actions |
| `GET /audit-log` | Full audit trail with cryptographic tamper-evidence (`verify_chain()`) |

Same logic is also exposed as **MCP tools** (`app/mcp_server.py`) and
demonstrated end-to-end in an **n8n workflow**
(`integrations/n8n_workflow_reconciliation.json`) — see
[docs/architecture.md](docs/architecture.md).

## Quickstart

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env   # optional — leave blank to run on the local narrative fallback

uvicorn app.main:app --reload
# -> http://localhost:8000/docs for interactive Swagger UI
```

Try it against the sample data:

```bash
python - <<'PY'
import json, pandas as pd, requests

bank = pd.read_csv("data/sample_bank_statement.csv").to_dict(orient="records")
ledger = pd.read_csv("data/sample_internal_ledger.csv").to_dict(orient="records")
resp = requests.post("http://localhost:8000/reconcile",
                      json={"bank_transactions": bank, "ledger_transactions": ledger})
print(json.dumps(resp.json(), indent=2))
PY
```

Run the test suite (28 tests, all offline):

```bash
pytest -v
```

Or run the API + optional dashboard in Docker:

```bash
docker compose up --build                      # API only
docker compose --profile dashboard up --build   # API + Streamlit dashboard on :8501
```

## Going to the real Claude API

Set `ANTHROPIC_API_KEY` in `.env` and restart —
`app/providers/claude_provider.py` detects it and switches from the
local template fallback to real Claude-generated narratives
automatically. No other code changes needed.

## Project layout

```
app/
  providers/       # Claude API wrapper, with a local fallback
  agents/          # reconciliation, audit-prep, analytics agents + orchestrator
  governance/       # risk classifier, hash-chained audit log, approval queue
  main.py          # FastAPI app
  mcp_server.py    # the same agents exposed as MCP tools
integrations/      # example n8n workflow calling the REST API
dashboard/         # optional Streamlit operations console
tests/             # 28 tests, fully offline
.github/workflows/ # CI: lint, test, build + push image to GHCR
docs/              # architecture, governance framework, API reference
```

## CI/CD

`.github/workflows/ci.yml` lints, tests, and — on a successful push to
`main` — builds and pushes the Docker image to
`ghcr.io/<your-username>/payops-agent-mesh`. This runs green with no
extra secrets: it uses the `GITHUB_TOKEN` GitHub provides to every
Actions run automatically.

## Governance

See [`docs/governance_framework.md`](docs/governance_framework.md) for
the full risk-tiering and approval model, and
[`docs/api.md`](docs/api.md) for the complete endpoint reference.

## Why this repo exists

Built to demonstrate hands-on coverage of an AI Automation Engineer
role centred on agentic workflows (reconciliation, audit prep,
financial analytics) for an AI-native Payments Operating System — with
the Claude/Anthropic + Python + n8n + MCP stack the role calls for, and
a governance layer (risk tiering, approval gating, tamper-evident audit
log) that treats "agentic" and "safe to touch money" as a design
requirement, not an afterthought.

## Local governance checks

This checkout contains the approval queue, risk classifier and hash-chained
audit log. To validate those components with synthetic fixtures, install
pytest in an isolated environment and run:

```sh
python -m pytest -q test_approval_queue.py test_audit_log.py test_risk_classifier.py
```

The API and MCP suites import entry points absent from this checkout
(`app.main`, `app.config`, and `app.mcp_server`). Recover those sources
before treating API or MCP execution as available. The governance tests run
without provider credentials and perform no financial transactions.
