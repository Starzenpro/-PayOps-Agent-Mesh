import asyncio

from app.mcp_server import mcp


def test_mcp_server_registers_expected_tools():
    tools = asyncio.run(mcp.list_tools())
    tool_names = {t.name for t in tools}
    assert {
        "reconcile",
        "generate_audit_report",
        "generate_analytics_summary",
        "list_pending_approvals",
        "decide_pending_action",
    }.issubset(tool_names)
