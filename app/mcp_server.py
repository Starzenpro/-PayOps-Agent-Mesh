"""Read-only, bearer-authenticated MCP access to the synthetic PayOps store."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import HTTPException
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.auth import authenticate, bearer
from app.config import get_settings
from app.governance.audit_log import AuditLog


mcp = FastMCP("PayOps read-only", host="127.0.0.1", stateless_http=True,
              json_response=True, max_request_body_size=16384)
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)


def require_roles(ctx, *roles):
    identity = ctx.request_context.request.state.payops_identity
    if not identity.roles.intersection(roles):
        raise ToolError("Role required")
    return identity


def connect_readonly():
    path = Path(get_settings().audit_log_path).with_suffix(".approvals.sqlite3").resolve()
    try:
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)
    except sqlite3.Error:
        raise ToolError("PayOps store unavailable") from None
    db.row_factory = sqlite3.Row
    return db


def run_for(ctx, run_id):
    identity = require_roles(ctx, "analyst", "auditor")
    with closing(connect_readonly()) as db:
        row = db.execute("""
            SELECT run_id, created_at, completed_at, result FROM reconciliation_runs
            WHERE run_id = ? AND authenticated_subject = 1 AND (actor = ? OR ?)
        """, (str(run_id), identity.subject, "auditor" in identity.roles)).fetchone()
    if row is None:
        raise ToolError("Run unavailable")
    return row, json.loads(row["result"])


@mcp.tool(annotations=READ_ONLY)
def reconciliation_summary(run_id: UUID, ctx: Context) -> dict[str, Any]:
    """Return counts and timestamps for an authorized reconciliation run."""
    row, result = run_for(ctx, run_id)
    return {
        "run_id": row["run_id"], "created_at": row["created_at"], "completed_at": row["completed_at"],
        "matched_count": result["matched_count"], "exception_count": result["exception_count"],
    }


@mcp.tool(annotations=READ_ONLY)
def transaction_lookup(run_id: UUID, txn_id: Annotated[str, Field(min_length=1, max_length=200)],
                       side: Literal["bank", "ledger"], ctx: Context) -> dict[str, Any]:
    """Look up a transaction on one side of an authorized run."""
    _, result = run_for(ctx, run_id)
    for entry in result["matches"] + result["exceptions"]:
        transaction = entry.get(f"{side}_transaction")
        if transaction and transaction["txn_id"] == txn_id:
            return {"transaction": transaction, "side": side}
    raise ToolError("Transaction unavailable")


@mcp.tool(annotations=READ_ONLY)
def exception_lookup(run_id: UUID, reference: Annotated[str, Field(min_length=1, max_length=200)],
                     ctx: Context) -> dict[str, Any]:
    """Look up a classified exception by reference within a run."""
    _, result = run_for(ctx, run_id)
    for entry in result["exceptions"]:
        if entry["reference"] == reference:
            return {key: entry[key] for key in ("reference", "type", "reason")}
    raise ToolError("Exception unavailable")


@mcp.tool(annotations=READ_ONLY)
def approval_status(approval_id: Annotated[int, Field(ge=1, le=2**63-1, strict=True)], ctx: Context) -> dict[str, Any]:
    """Return decision state for an approval, without any mutation capability."""
    require_roles(ctx, "reviewer", "auditor")
    with closing(connect_readonly()) as db:
        row = db.execute("""
            SELECT id, action, status, risk_tier, decided_at FROM approval_requests WHERE id = ?
        """, (approval_id,)).fetchone()
    if row is None:
        raise ToolError("Approval unavailable")
    return dict(row)


@mcp.tool(annotations=READ_ONLY)
def risk_summary(run_id: UUID, ctx: Context) -> dict[str, Any]:
    """Summarize exception classifications for a reconciliation run."""
    _, result = run_for(ctx, run_id)
    counts: dict[str, int] = {}
    for entry in result["exceptions"]:
        category = entry["type"]
        counts[category] = counts.get(category, 0) + 1
    return {"exceptions_by_type": counts, "approvals_required": len(result["pending_approval_ids"])}


@mcp.tool(annotations=READ_ONLY)
def audit_verification(ctx: Context) -> dict[str, Any]:
    """Verify the local hash chain and report pending delivery separately."""
    require_roles(ctx, "auditor")
    path = Path(get_settings().audit_log_path)
    try:
        if path.stat().st_size > 10_000_000:
            raise ToolError("Audit file exceeds the demonstration verification limit")
        intact, _ = AuditLog(str(path), create=False).verify_chain()
    except (OSError, TypeError, ValueError):
        raise ToolError("Audit content unavailable") from None
    with closing(connect_readonly()) as db:
        pending = db.execute("SELECT count(*) FROM audit_outbox WHERE delivered_at IS NULL").fetchone()[0]
    return {"hash_chain_intact": intact, "pending_delivery": pending, "external_checkpoint_verified": False}


class RequireBearer:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            try:
                scope.setdefault("state", {})["payops_identity"] = authenticate(await bearer(Request(scope)))
            except HTTPException as error:
                await JSONResponse({"detail": error.detail}, status_code=error.status_code,
                                   headers=error.headers)(scope, receive, send)
                return
        await self.app(scope, receive, send)


app = RequireBearer(mcp.streamable_http_app())
