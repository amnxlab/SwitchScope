"""Designer-grade MCP server exposing SwitchScope assistant tools.

Run via stdio for Claude Desktop / Cursor:
    python -m app.mcp.server

Or mount on FastAPI via app.mcp.http_mount for the internal agent + remote clients.
"""
from __future__ import annotations

import json
from typing import Any

from app.mcp.tool_registry import ToolSpec, all_tools


def build_server():
    """Build a FastMCP server with all tools registered."""
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP("SwitchScope")

    for spec in all_tools():
        _register_tool(mcp, spec)

    return mcp


def _register_tool(mcp, spec: ToolSpec) -> None:
    """Register one ToolSpec on a FastMCP server.

    FastMCP infers the schema from the function signature + docstring, but we
    override with our canonical description to keep a single source of truth.
    The wrapped function accepts **kwargs because tools now use flat parameter
    schemas (query, project, file_name, section, n_results, ...).
    """

    def _wrapped(**kwargs: Any) -> str:
        results = spec.fn(**kwargs)
        return json.dumps(results, ensure_ascii=False)

    _wrapped.__name__ = spec.name
    _wrapped.__doc__ = spec.description

    # MCP annotations: all our tools are read-only search/introspection tools
    annotations = {
        "title": spec.name.replace("_", " ").title(),
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    }

    mcp.tool(annotations=annotations)(_wrapped)


def main() -> None:
    """Entry point for stdio transport: python -m app.mcp.server"""
    server = build_server()
    server.run()


if __name__ == "__main__":
    main()
