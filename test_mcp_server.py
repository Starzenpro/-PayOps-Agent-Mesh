from hashlib import sha256
import json
import time

from fastapi.testclient import TestClient

from app import mcp_server
from app.config import Settings
from app.governance.audit_log import AuditLog
from app.governance.sqlite_approvals import SQLiteApprovalQueue


def test_authenticated_read_only_tool_session(tmp_path, monkeypatch):
    identities = [
        {"id": actor, "name": actor, "roles": roles, "sha256": sha256((actor * 32).encode()).hexdigest(),
         "expires_at": time.time() + 60}
        for actor, roles in (("a", ["analyst"]), ("b", ["analyst"]), ("c", ["auditor"]))
    ]
    monkeypatch.setenv("PAYOPS_IDENTITIES", json.dumps(identities))
    log_path = tmp_path / "audit.jsonl"
    monkeypatch.setattr(mcp_server, "get_settings", lambda: Settings(str(log_path)))
    store = SQLiteApprovalQueue(str(log_path.with_suffix(".approvals.sqlite3")))
    log = AuditLog(str(log_path))
    persisted, _ = store.reconcile_once("id:a", "demo", "fingerprint", lambda: {
        "matched_count": 1, "exception_count": 0, "exceptions": [],
        "matches": [{"bank_transaction": {"txn_id": "B1"}}],
    }, "low", authenticated_subject=True)
    assert store.deliver_audit(log)
    before = log_path.read_bytes()
    run_id = persisted["run_id"]

    with TestClient(mcp_server.app, base_url="http://127.0.0.1:8000") as client:
        def rpc(method, params=None, actor="a"):
            headers = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-11-25"}
            if actor is not None:
                headers["Authorization"] = f"Bearer {actor * 32}"
            return client.post("/mcp", headers=headers, json={
                "jsonrpc": "2.0", "id": "demo", "method": method, **({"params": params} if params else {}),
            })

        assert rpc("tools/list", actor=None).status_code == 401
        initialized = rpc("initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                         "clientInfo": {"name": "test", "version": "1"}})
        assert initialized.status_code == 200
        tools = rpc("tools/list").json()["result"]["tools"]
        assert {tool["name"] for tool in tools} == {
            "reconciliation_summary", "transaction_lookup", "exception_lookup",
            "approval_status", "risk_summary", "audit_verification",
        }
        assert all(tool["annotations"]["readOnlyHint"] for tool in tools)

        def call(name, arguments, actor="a"):
            return rpc("tools/call", {"name": name, "arguments": arguments}, actor).json()["result"]

        summary = call("reconciliation_summary", {"run_id": run_id})
        assert not summary.get("isError"), summary
        assert summary["structuredContent"]["matched_count"] == 1
        assert call("transaction_lookup", {"run_id": run_id, "txn_id": "B1", "side": "bank"})["structuredContent"]
        assert call("reconciliation_summary", {"run_id": run_id}, actor="b")["isError"]
        assert call("reconciliation_summary", {"run_id": "invalid"})["isError"]
        assert call("audit_verification", {}, actor="a")["isError"]
        assert call("audit_verification", {}, actor="c")["structuredContent"]["pending_delivery"] == 0
    assert log_path.read_bytes() == before
