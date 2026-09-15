# Architecture

```mermaid
flowchart LR
    subgraph Triggers
        N8N[n8n workflow\n(daily reconciliation)]
        MCPCLIENT[MCP client\n(Claude Desktop, etc.)]
        DASH[Streamlit dashboard]
    end

    subgraph PayOps_API[FastAPI service]
        ORCH[Orchestrator]
        RECON[Reconciliation Agent]
        AUDIT_A[Audit Agent]
        ANALYTICS[Analytics Agent]
    end

    subgraph Governance
        RISK[Risk Classifier]
        QUEUE[Approval Queue]
        LOG[Hash-chained Audit Log]
    end

    subgraph Providers
        CLAUDE[Claude / Anthropic API]
        LOCAL[Local narrative fallback]
    end

    N8N -->|REST| ORCH
    DASH -->|REST| ORCH
    MCPCLIENT -->|MCP tools\n(app/mcp_server.py)| ORCH

    ORCH --> RECON
    ORCH --> AUDIT_A
    ORCH --> ANALYTICS
    ORCH --> RISK
    ORCH --> QUEUE
    ORCH --> LOG

    RECON -.->|narrative| CLAUDE
    RECON -.->|fallback| LOCAL
    AUDIT_A -.-> CLAUDE
    ANALYTICS -.-> CLAUDE
```

## Design decisions worth calling out

**Numbers are never LLM-generated.** Reconciliation matches, exception
detection, and anomaly z-scores are all plain deterministic Python.
The LLM (Claude, or the local fallback) is only ever asked to *narrate*
a result that's already been computed — never to decide whether two
transactions match. This is a hard requirement for a payments context:
the same input must always produce the same reconciliation outcome.

**Every action passes through the risk classifier before it runs.**
`app/agents/orchestrator.py` is the single chokepoint: low/medium-risk
actions (flagging an exception, generating a report) execute and get
logged; high-risk actions (auto-resolving a mismatch, adjusting a
ledger entry) are never executed automatically — they're queued in
`ApprovalQueue` and logged as a *request*, not an action. Unknown
action names fail closed (treated as high-risk) rather than open.

**The audit log is hash-chained, not just append-only.** Each entry
stores a SHA-256 hash of its own content plus the previous entry's
hash. `verify_chain()` (exposed via `GET /audit-log`) recomputes every
hash and would catch a single altered byte anywhere in the log's
history — a stronger property than "we have a log file" for something
that might need to stand up to an actual audit.

**Same orchestrator, three front doors.** The FastAPI REST layer
(`app/main.py`), the MCP server (`app/mcp_server.py`), and the n8n
workflow (`integrations/n8n_workflow_reconciliation.json`, which just
calls the REST API) all drive the exact same `Orchestrator` instance
logic — matching the job spec's mixed stack of "Claude/Anthropic APIs,
Java/Python, n8n, MCP" without three divergent implementations of the
same business rules.

## Integration points into the target stack

| Stack element from job spec | How this repo addresses it |
|---|---|
| Claude / Anthropic APIs | `app/providers/claude_provider.py` — narrative generation for every agent, with a deterministic offline fallback |
| Python | The entire service; agents, governance layer, API |
| n8n | `integrations/n8n_workflow_reconciliation.json` — a real, importable workflow calling `/reconcile` and branching on `pending_approval_ids` |
| MCP | `app/mcp_server.py` — the same three agents exposed as MCP tools for a Claude Desktop-style client |
| Agentic workflows (reconciliation, audit prep, financial analytics) | `app/agents/reconciliation_agent.py`, `audit_agent.py`, `analytics_agent.py` |
