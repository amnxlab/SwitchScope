"""Mount the MCP server onto a FastAPI app at /mcp.

This lets our internal LLM agent and remote MCP clients reach the same 5 tools
over HTTP that Claude Desktop reaches over stdio.
"""
from __future__ import annotations


def mount_mcp(app) -> None:
    """Mount MCP HTTP transport at /mcp on the given FastAPI app."""
    try:
        from mcp.server.fastmcp import FastMCP
        from starlette.routing import Mount
    except Exception:
        return

    from app.mcp.server import build_server

    mcp: FastMCP = build_server()
    # FastMCP exposes a Starlette/ASGI app via .streamable_http_app() or .sse_app()
    # depending on MCP SDK version; prefer streamable HTTP, fall back to SSE.
    sub_app = None
    for attr in ("streamable_http_app", "sse_app"):
        if hasattr(mcp, attr):
            try:
                sub_app = getattr(mcp, attr)()
                break
            except Exception:
                continue
    if sub_app is None:
        return

    app.mount("/mcp", sub_app)
