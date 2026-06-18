# MCP Server Redesign — Implementation Plan

## Overview

Redesign SwitchScope's MCP tool server from 5 basic per-doc-type search tools to a
designer-grade assistant with smart workflow, cross-referencing, validation, and
comprehensive Gemini/LLM schema compatibility.

## Problem Statement

1. **Gemini `whichOneof` error** — The `filters` nested object with optional properties
   causes protobuf `oneof` generation errors in Gemini's FunctionDeclaration API.

2. **Only 5 basic search tools** — `search_specs`, `search_quotes`, `search_bom`,
   `search_drawings`, `search_notes` are simple keyword retrieve. No intelligence,
   no composability, no cross-referencing.

3. **No smart workflow** — Single-shot search then answer. No verification loops,
   no confidence scoring, no guided next steps.

4. **Tool results are raw JSON** — No formatting, no context, no suggestions for
   the LLM on what to do next.

5. **No document introspection** — Can't list documents, check coverage, or browse
   the knowledge base.

6. **No project context in schema** — The `project` filter is injected server-side
   but not described in the tool schema, so the LLM doesn't know about it.

---

## Phase 1: Fix Gemini `whichOneof` Error (CRITICAL)

### Problem
The current `_PARAM_SCHEMA` has a nested `filters` object:
```python
"filters": {
    "type": "object",
    "properties": {
        "file_name": {"type": "string"},
        "section": {"type": "string"},
        "project": {"type": "string"},
    },
    "additionalProperties": False,
},
```

Gemini's proto3 FunctionDeclaration can't represent this nested optional object,
triggering `whichOneof` errors.

### Solution
**Flatten all parameters to top-level.** No nested objects. Each filter field becomes
a direct optional string parameter:

```python
{
    "type": "object",
    "properties": {
        "query": {"type": "string", "description": "..."},
        "project": {"type": "string", "description": "..."},
        "file_name": {"type": "string", "description": "..."},
        "section": {"type": "string", "description": "..."},
        "n_results": {"type": "integer", "description": "..."},
    },
    "required": ["query"],
}
```

This eliminates the nested object that caused `whichOneof`.

---

## Phase 2: New Tool Catalog

Replace the 5 `search_*` tools with 10 smart tools:

### Search Tools
| # | Tool | Purpose | Key Params |
|---|------|---------|------------|
| 1 | `search_documents` | Unified cross-collection search | `query`, `doc_types[]`, `project`, `file_name`, `section`, `n_results` |
| 2 | `get_specifications` | Search specs for ratings/standards | `query`, `project`, `file_name`, `section`, `n_results` |
| 3 | `get_materials` | Search BOM for parts | `query`, `project`, `file_name`, `section`, `n_results` |
| 4 | `get_drawings` | Search drawings for layout | `query`, `project`, `file_name`, `section`, `n_results` |

### Introspection Tools
| # | Tool | Purpose | Key Params |
|---|------|---------|------------|
| 5 | `list_documents` | List indexed files by type | `project`, `doc_type` |
| 6 | `get_collection_stats` | Chunk counts per collection | `project` |
| 7 | `summarize_project` | High-level project overview | `project` |

### Smart Workflow Tools
| # | Tool | Purpose | Key Params |
|---|------|---------|------------|
| 8 | `cross_reference` | Find matching BOM/drawings for spec value | `query`, `source_value`, `project`, `n_results` |
| 9 | `validate_specification` | Verify claim against source docs | `claim`, `project`, `n_results` |
| 10 | `get_context_window` | Get broader context around a hit | `query`, `file_name`, `section`, `doc_type`, `project`, `n_results` |

### Backward Compatibility
The `dispatch()` function maps old `search_*` names (with `filters` dict) to new
flat parameters for backward compatibility if any external callers still use old format.

---

## Phase 3: Smart Workflow Engine

### Result Formatting
Every tool result includes a `_meta` dict:
```json
{
  "_meta": {
    "tool": "get_specifications",
    "confidence": "high",
    "result_count": 3,
    "collections_searched": ["specs"],
    "suggested_next_steps": [
      "Use validate_specification to verify key claims.",
      "Use cross_reference to find matching BOM parts or drawings."
    ]
  }
}
```

### Confidence Scoring
- **high**: top relevance_score >= 0.8
- **medium**: top relevance_score >= 0.5
- **low**: top relevance_score < 0.5
- **none**: no results

### Auto-Broadening
If initial retrieval with `file_name`/`section` filters returns 0 results,
automatically retry without those filters (broader search).

### Project-Aware Descriptions
Tool descriptions reference "the current MV switchgear project" and explain
when to use each tool in context.

---

## Phase 4: Gemini Compatibility & Robustness

### Comprehensive `_sanitize_for_gemini()` Function
Replaces simple `_strip_additional_properties()` with a complete sanitizer that:
1. Strips `additionalProperties` everywhere (recursively)
2. Converts `anyOf: [type, null]` to just `type` (Gemini doesn't support null)
3. Removes empty `properties` dicts (prevents `whichOneof` errors)
4. Adds `"required": []` to all object types (avoids oneof generation for optional fields)
5. Strips `oneOf`/`allOf` constructs (not supported in proto3)

### Error Recovery in Agent Loop
In `agent.py`, if a tool call fails:
- Catch the specific error
- If it's a Gemini schema error, retry with simplified parameters
- Log the error for debugging

---

## Phase 5: MCP Server Quality

### Tool Annotations
Each MCP tool includes `annotations` per MCP spec:
- `title`: Human-readable name
- `read_only_hint`: True for all search tools
- `destructive_hint`: False for all tools
- `idempotent_hint`: True for search tools, False for search with side effects

### Structured Results
Tool results return structured dicts (not raw JSON strings) with:
- `citation`: Pre-formatted citation string
- `excerpt`: First 300 chars of chunk
- `relevance_score`: Float with 3 decimal places
- `file_name`, `section`, `page_number`: Metadata
- `parent_text`: First 500 chars of parent chunk (for context)
- `verification`: (validate_specification only) verified/unverified + detail

### Logging & Telemetry
Every tool call is logged with timing and result counts via the existing
`get_logger("tool_registry")`.

---

## Implementation Order

1. ✅ Rewrite `tool_registry.py` — new tool catalog, flat schemas, smart workflow
2. Update `agent.py` — adapt dispatch for new tool names, handle `_meta` in results
3. Update `server.py` — register new tools with annotations for MCP
4. Update `http_mount.py` — no changes needed (uses build_server())
5. Update frontend — no required changes (tool names shown in UI are from SSE events)
6. Test — backend build, frontend build, verify all tools work

---

## Files to Modify

### `backend/app/mcp/tool_registry.py` (COMPLETE REWRITE)
- Remove old 5 search_* tools
- Add 10 new tools with flat parameter schemas
- Add `_retrieve()` helper with auto-broadening
- Add `_format_tool_result()` with confidence + suggestions
- Add `_sanitize_for_gemini()` comprehensive sanitizer
- Update `dispatch()` with backward-compatible filters mapping
- Update `all_tools()`, `tool_by_name()`, `tools_for_provider()`

### `backend/app/llm/agent.py` (MODIFY)
- Update `dispatch` call to handle new result format (list[dict] instead of list[ToolResult])
- Parse `_meta` from tool results for workflow hints
- Inject project into flat tool args instead of nested filters
- Handle confidence info from tool results

### `backend/app/mcp/server.py` (MINOR UPDATE)
- Update `_register_tool` to handle new result format (already json.dumps)
- Add tool annotations to MCP registration

### `backend/app/api/settings_api.py` (NO CHANGE)
- Already updated for dynamic Gemini models

### `frontend/src/` (MINIMAL CHANGES)
- Tool name display in chat UI is generic (shows whatever tool name comes from SSE)
- No hardcoded search_* references found

---

## Key Code: `tool_registry.py` Structure

```python
# Flat parameter schema builder
def _search_params(extra_props=None) -> dict:
    props = {
        "query": {"type": "string", "description": "..."},
        "project": {"type": "string", "description": "..."},
        "file_name": {"type": "string", "description": "..."},
        "section": {"type": "string", "description": "..."},
        "n_results": {"type": "integer", "description": "..."},
    }
    if extra_props:
        props.update(extra_props)
    return {"type": "object", "properties": props, "required": ["query"]}

# Tool call implementations
def _search_documents(query, doc_types=None, project="default", ...) -> list[dict]
def _get_specifications(query, project="default", ...) -> list[dict]
def _get_materials(query, project="default", ...) -> list[dict]
def _get_drawings(query, project="default", ...) -> list[dict]
def _list_documents(project="default", doc_type=None) -> list[dict]
def _get_collection_stats(project="default") -> list[dict]
def _cross_reference(query, source_value="", project="default", ...) -> list[dict]
def _validate_specification(claim, project="default", ...) -> list[dict]
def _summarize_project(project="default") -> list[dict]
def _get_context_window(query, file_name="", section="", ...) -> list[dict]

# Comprehensive Gemini sanitizer
def _sanitize_for_gemini(schema: dict) -> dict:
    # Strips additionalProperties, handles anyOf, removes empty properties,
    # adds required=[] to avoid oneof generation for optional fields

# dispatch with backward compat
def dispatch(name: str, args: dict) -> list[dict]:
    t = tool_by_name(name)
    if t is None:
        raise ValueError(f"unknown tool: {name}")
    # Map old-style filters dict to flat params
    filters = args.pop("filters", None)
    if isinstance(filters, dict):
        args.setdefault("project", filters.get("project", args.get("project", "default")))
        args.setdefault("file_name", filters.get("file_name"))
        args.setdefault("section", filters.get("section"))
    clean_args = {k: v for k, v in args.items() if v is not None}
    return t.fn(**clean_args)
```

## Key Code: `agent.py` Changes

The main change in agent.py is adapting how tool results are handled:

```python
# OLD: dispatch returns list[ToolResult]
results = dispatch(tc.name, args)
# Tool result was ToolResult objects

# NEW: dispatch returns list[dict]
results = dispatch(tc.name, args)
# Results are dicts with citation, excerpt, _meta, etc.
# Extract RetrievedChunk info from results for citation verification
for r in results:
    ctx.retrieved_chunks.append(
        RetrievedChunk(
            text=r.get("excerpt", "") or r.get("text", ""),
            parent_text=r.get("parent_text", ""),
            file_name=r.get("file_name", ""),
            doc_type="",
            page_number=r.get("page_number", 1),
            section=r.get("section", ""),
            relevance_score=r.get("relevance_score", 0.0),
        )
    )
# Format tool result for LLM
tool_msg = Message(
    role="tool",
    tool_call_id=tc.id,
    name=tc.name,
    content=json.dumps(results, ensure_ascii=False),
)
```

The key difference: tool results are now dicts (not ToolResult objects),
so we extract fields via `.get()` instead of attribute access.