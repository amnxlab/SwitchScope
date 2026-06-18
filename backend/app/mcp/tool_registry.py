"""SwitchScope MCP tool registry — designer-grade assistant tools.

Used by:
- The MCP server (registers them as MCP tools via FastMCP)
- The LLM agent (translates schemas to provider-specific function-calling formats)

Tool catalog:
  search_documents      — Cross-collection semantic search (replaces 5 individual tools)
  get_specifications    — Specialized search in specs for electrical ratings & standards
  get_materials         — Search BOM for part numbers, quantities, costs
  get_drawings          — Search drawings for layout, dimensions, arrangement
  list_documents        — List indexed files grouped by doc type
  get_collection_stats  — Chunk counts per collection, per project
  cross_reference       — Given a spec value, find matching BOM parts and drawings
  validate_specification — Check if a claimed value appears in authoritative docs
  summarize_project     — High-level overview: doc counts, types, coverage
  get_context_window    — Return surrounding chunks for deeper reading around a hit
"""
from __future__ import annotations

import json
from typing import Any, Callable, Optional

from app.config import Settings, load_settings
from app.observability.logging import get_logger
from app.rag.retriever import Retriever
from app.rag.vector_store import VectorStore
from app.schemas import RetrievedChunk, ToolResult

log = get_logger("tool_registry")

DOC_TYPES = ["specs", "quotes", "bom", "drawings", "notes"]

DOC_TYPE_LABELS: dict[str, str] = {
    "specs": "Specifications",
    "quotes": "Quotes",
    "bom": "Bill of Materials",
    "drawings": "Drawings",
    "notes": "Engineering Notes",
}

# ---------------------------------------------------------------------------
# Helper: retrieve with auto-broadening
# ---------------------------------------------------------------------------


def _retrieve(
    collections: list[str],
    query: str,
    n_results: int = 5,
    project: str = "default",
    file_name: str | None = None,
    section: str | None = None,
    use_reranker: bool = True,
) -> list[RetrievedChunk]:
    # LLMs may pass numeric parameters as strings; coerce them.
    try:
        n_results = int(n_results)
    except (TypeError, ValueError):
        n_results = 5
    """Retrieve from one or more collections with automatic broadening."""
    settings = load_settings()
    retriever = Retriever(settings)
    filters: dict[str, str] = {"project": project}
    if file_name:
        filters["file_name"] = file_name
    if section:
        filters["section"] = section

    all_chunks: list[RetrievedChunk] = []
    for coll in collections:
        try:
            chunks = retriever.retrieve(
                collection=coll,
                query=query,
                n_results=n_results,
                filters=filters or None,
                use_reranker=use_reranker,
            )
            for c in chunks:
                c.doc_type = coll
            all_chunks.extend(chunks)
        except Exception as exc:
            log.warning("retrieve_failed", collection=coll, error=str(exc))

    # If no results with filters, retry without file_name/section
    if not all_chunks and (file_name or section):
        log.info("retrieve_broadening", reason="no results with filters")
        broad_filters: dict[str, str] = {"project": project}
        for coll in collections:
            try:
                chunks = retriever.retrieve(
                    collection=coll,
                    query=query,
                    n_results=n_results,
                    filters=broad_filters,
                    use_reranker=use_reranker,
                )
                for c in chunks:
                    c.doc_type = coll
                all_chunks.extend(chunks)
            except Exception as exc:
                log.warning("retrieve_failed_broadened", collection=coll, error=str(exc))

    all_chunks.sort(key=lambda c: c.relevance_score, reverse=True)
    return all_chunks[:n_results]


def _chunks_to_results(chunks: list[RetrievedChunk]) -> list[ToolResult]:
    return [
        ToolResult(
            text=c.text,
            parent_text=c.parent_text,
            file_name=c.file_name,
            section=c.section,
            page_number=c.page_number,
            excerpt=c.text[:300],
            relevance_score=c.relevance_score,
        )
        for c in chunks
    ]


def _confidence(results: list[ToolResult]) -> str:
    if not results:
        return "none"
    top = results[0].relevance_score
    if top >= 0.8:
        return "high"
    if top >= 0.5:
        return "medium"
    return "low"


def _suggested_next_steps(
    tool_name: str, results: list[ToolResult], collections: list[str]
) -> list[str]:
    hints: list[str] = []
    if not results:
        hints.append("Try search_documents with broader terms or different doc_types.")
        return hints
    if tool_name in ("search_documents", "get_specifications") and "specs" in collections:
        hints.append(
            "Use validate_specification to verify key claims against source documents."
        )
        if "bom" in DOC_TYPES and "drawings" in DOC_TYPES:
            hints.append("Use cross_reference to find matching BOM parts or drawings.")
    if tool_name == "get_materials" and "bom" in collections:
        hints.append("Use cross_reference to find the specification or drawing for this part.")
    if tool_name == "get_drawings":
        hints.append(
            "Use get_specifications to find the technical requirements for this arrangement."
        )
    if tool_name in ("get_specifications", "get_materials", "get_drawings"):
        if len(results) == 1:
            hints.append("Use get_context_window to read more context around this result.")
    if tool_name == "search_documents" and len(results) < 3:
        hints.append("Try get_context_window around the top result to read surrounding content.")
    return hints


# ---------------------------------------------------------------------------
# Tool call implementations
# ---------------------------------------------------------------------------


def _search_documents(
    query: str,
    doc_types: list[str] | None = None,
    project: str = "default",
    file_name: str | None = None,
    section: str | None = None,
    n_results: int = 5,
) -> list[dict]:
    """Unified cross-collection search."""
    colls = doc_types if doc_types else DOC_TYPES
    chunks = _retrieve(
        colls, query, n_results=n_results, project=project, file_name=file_name, section=section
    )
    results = _chunks_to_results(chunks)
    return _format_tool_result("search_documents", results, colls)


def _get_specifications(
    query: str,
    project: str = "default",
    file_name: str | None = None,
    section: str | None = None,
    n_results: int = 5,
) -> list[dict]:
    """Specialized specs search for electrical ratings and standards."""
    chunks = _retrieve(
        ["specs"], query, n_results=n_results, project=project, file_name=file_name, section=section
    )
    results = _chunks_to_results(chunks)
    return _format_tool_result("get_specifications", results, ["specs"])


def _get_materials(
    query: str,
    project: str = "default",
    file_name: str | None = None,
    section: str | None = None,
    n_results: int = 5,
) -> list[dict]:
    """Search BOM for part numbers, quantities, costs."""
    chunks = _retrieve(
        ["bom"], query, n_results=n_results, project=project, file_name=file_name, section=section
    )
    results = _chunks_to_results(chunks)
    return _format_tool_result("get_materials", results, ["bom"])


def _get_drawings(
    query: str,
    project: str = "default",
    file_name: str | None = None,
    section: str | None = None,
    n_results: int = 5,
) -> list[dict]:
    """Search drawings for layout, dimensions, physical arrangement."""
    chunks = _retrieve(
        ["drawings"],
        query,
        n_results=n_results,
        project=project,
        file_name=file_name,
        section=section,
    )
    results = _chunks_to_results(chunks)
    return _format_tool_result("get_drawings", results, ["drawings"])


def _list_documents(project: str = "default", doc_type: str | None = None) -> list[dict]:
    """List indexed files grouped by document type."""
    settings = load_settings()
    vs = VectorStore(settings)
    result: dict[str, list[dict]] = {}
    types_to_check = [doc_type] if doc_type else DOC_TYPES

    def _chunks_for_file(metas: list[dict], file_name: str, project: str) -> int:
        return sum(
            1
            for m in metas
            if m.get("file_name") == file_name and m.get("project", "default") == project
        )

    for dt in types_to_check:
        try:
            coll = vs._collection(dt)
            count = coll.count()
            peek = coll.peek(limit=min(count, 200))
            metas = peek.get("metadatas", []) or []
            files = sorted({m.get("file_name", "unknown") for m in metas if m.get("file_name")})
            filtered = [f for f in files if any(m.get("file_name") == f and m.get("project", "default") == project for m in metas)]
            result[dt] = [
                {
                    "file_name": f,
                    "collection": dt,
                    "chunk_count": _chunks_for_file(metas, f, project),
                }
                for f in filtered
            ]
        except Exception:
            result[dt] = []
    return [{"doc_type": dt, "files": result.get(dt, [])} for dt in types_to_check]


def _get_collection_stats(project: str = "default") -> list[dict]:
    """Return chunk counts per collection for the project."""
    settings = load_settings()
    vs = VectorStore(settings)
    stats = []
    for dt in DOC_TYPES:
        try:
            coll = vs._collection(dt)
            total = coll.count()
            # Filter by project
            all_metas = coll.get(include=["metadatas"])["metadatas"]
            project_count = sum(
                1 for m in all_metas if m.get("project", "default") == project
            )
            stats.append(
                {
                    "collection": dt,
                    "label": DOC_TYPE_LABELS.get(dt, dt),
                    "total_chunks": total,
                    "project_chunks": project_count,
                }
            )
        except Exception:
            stats.append(
                {
                    "collection": dt,
                    "label": DOC_TYPE_LABELS.get(dt, dt),
                    "total_chunks": 0,
                    "project_chunks": 0,
                }
            )
    return stats


def _cross_reference(
    query: str,
    source_value: str = "",
    project: str = "default",
    n_results: int = 3,
) -> list[dict]:
    """Given a spec value, find matching BOM parts and drawings."""
    search_term = f"{query} {source_value}".strip() if source_value else query
    chunks: list[RetrievedChunk] = []
    for coll in ["bom", "drawings"]:
        try:
            settings = load_settings()
            retriever = Retriever(settings)
            hits = retriever.retrieve(
                collection=coll,
                query=search_term,
                n_results=n_results,
                filters={"project": project},
            )
            for h in hits:
                h.doc_type = coll
            chunks.extend(hits)
        except Exception as exc:
            log.warning("cross_reference_failed", collection=coll, error=str(exc))
    results = _chunks_to_results(chunks)
    return _format_tool_result("cross_reference", results, ["bom", "drawings"])


def _validate_specification(
    claim: str,
    project: str = "default",
    n_results: int = 3,
) -> list[dict]:
    """Check if a claimed value appears in authoritative documents."""
    chunks = _retrieve(
        ["specs", "drawings"], claim, n_results=n_results, project=project
    )
    results = _chunks_to_results(chunks)

    verified = False
    verification_detail = "No supporting documents found."
    if results:
        claim_lower = claim.lower()
        for r in results:
            if claim_lower in r.text.lower() or claim_lower in (r.parent_text or "").lower():
                verified = True
                verification_detail = (
                    f"Claim verified in {r.file_name}, section {r.section}, page {r.page_number}."
                )
                break
        if not verified:
            best = results[0]
            verification_detail = (
                f"Closest match found in {best.file_name} "
                f"(relevance: {best.relevance_score:.2f}), but exact claim not confirmed."
            )

    formatted = _format_tool_result("validate_specification", results, ["specs", "drawings"])
    if formatted:
        formatted[0]["verification"] = {
            "verified": verified,
            "detail": verification_detail,
        }
    return formatted


def _summarize_project(project: str = "default") -> list[dict]:
    """High-level project overview: doc counts, types, coverage."""
    stats = _get_collection_stats(project)
    total_chunks = sum(s.get("project_chunks", 0) for s in stats)
    populated = [s for s in stats if s.get("project_chunks", 0) > 0]
    summary = {
        "project": project,
        "total_chunks": total_chunks,
        "populated_collections": [
            f"{s['collection']} ({s['project_chunks']} chunks)" for s in populated
        ],
        "empty_collections": [
            s["collection"] for s in stats if s.get("project_chunks", 0) == 0
        ],
        "collections": stats,
    }
    return [summary]


def _get_context_window(
    query: str,
    file_name: str = "",
    section: str = "",
    doc_type: str = "specs",
    project: str = "default",
    n_results: int = 5,
) -> list[dict]:
    """Return surrounding chunks for deeper reading around a specific hit."""
    chunks = _retrieve(
        [doc_type] if doc_type else DOC_TYPES,
        query,
        n_results=n_results * 2,
        project=project,
        file_name=file_name or None,
        section=section or None,
    )
    results = _chunks_to_results(chunks)
    return _format_tool_result(
        "get_context_window", results, [doc_type] if doc_type else DOC_TYPES
    )


# ---------------------------------------------------------------------------
# Result formatting
# ---------------------------------------------------------------------------


def _format_tool_result(
    tool_name: str,
    results: list[ToolResult],
    collections: list[str],
) -> list[dict]:
    """Format tool results with confidence, suggestions, and structured citations."""
    conf = _confidence(results)
    suggestions = _suggested_next_steps(tool_name, results, collections)

    formatted = []
    for r in results:
        entry = {
            "citation": f"File: {r.file_name} | Section: {r.section} | Page: {r.page_number}",
            "excerpt": r.excerpt,
            "relevance_score": round(r.relevance_score, 3),
            "file_name": r.file_name,
            "section": r.section,
            "page_number": r.page_number,
        }
        if r.parent_text:
            entry["parent_text"] = r.parent_text[:500]
        formatted.append(entry)

    if formatted:
        formatted[0]["_meta"] = {
            "tool": tool_name,
            "confidence": conf,
            "result_count": len(results),
            "collections_searched": collections,
            "suggested_next_steps": suggestions,
        }

    return formatted


# ---------------------------------------------------------------------------
# ToolSpec definitions — flat schemas for Gemini compatibility
# ---------------------------------------------------------------------------


class ToolSpec:
    """One tool definition with name, description, flat parameter schema, and callable."""

    def __init__(
        self,
        name: str,
        description: str,
        params: dict,
        fn: Callable[..., list[dict]],
    ):
        self.name = name
        self.description = description
        self.params = params
        self.fn = fn

    def call(self, **kwargs) -> list[dict]:
        return self.fn(**kwargs)


def _search_params(extra_props: dict | None = None) -> dict:
    """Build a flat parameter schema (no nested objects) for search-like tools.

    All filter fields are top-level optional strings — Gemini-compatible.
    """
    props: dict[str, Any] = {
        "query": {
            "type": "string",
            "description": "Natural language or keyword search query. "
            "For exact matches (part numbers, ratings, standards), use the exact string.",
        },
        "project": {
            "type": "string",
            "description": "Project name to scope results. Defaults to 'default'.",
        },
        "file_name": {
            "type": "string",
            "description": "Optional: filter results to a specific file name.",
        },
        "section": {
            "type": "string",
            "description": "Optional: filter results to a specific section heading.",
        },
        "n_results": {
            "type": "integer",
            "description": "Number of results to return. Default 5.",
        },
    }
    if extra_props:
        props.update(extra_props)

    return {
        "type": "object",
        "properties": props,
        "required": ["query"],
    }


_TOOL_DEFINITIONS: list[dict] = [
    {
        "name": "search_documents",
        "description": (
            "Search across all project documents (specs, BOM, drawings, quotes, notes) "
            "using hybrid vector + keyword retrieval with reranking. "
            "This is the primary search tool — use it when you need broad coverage "
            "or are unsure which document type contains the answer. "
            "Returns ranked results with citation metadata."
        ),
        "params": _search_params(
            {
                "doc_types": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Document types to search: 'specs', 'bom', 'drawings', 'quotes', 'notes'. "
                    "Default: all types.",
                },
            }
        ),
        "fn": _search_documents,
    },
    {
        "name": "get_specifications",
        "description": (
            "Search customer specification documents for electrical ratings, standards, "
            "and technical requirements. This is the PRIMARY source of truth for electrical values "
            "in MV switchgear projects. Use for: voltage ratings, current ratings, "
            "IP codes, IEC standards, insulation levels, short-circuit values."
        ),
        "params": _search_params(),
        "fn": _get_specifications,
    },
    {
        "name": "get_materials",
        "description": (
            "Search the Bill of Materials (BOM) for part numbers, quantities, manufacturers, "
            "and component-level specifications. Use for: part lookups, material costs, "
            "vendor information, quantity rollups, component cross-references."
        ),
        "params": _search_params(),
        "fn": _get_materials,
    },
    {
        "name": "get_drawings",
        "description": (
            "Search engineering drawings for layout, dimensions, physical arrangement, "
            "and single-line diagrams. Use when the user asks about physical dimensions, "
            "panel arrangement, cable routing, or equipment placement."
        ),
        "params": _search_params(),
        "fn": _get_drawings,
    },
    {
        "name": "list_documents",
        "description": (
            "List indexed documents grouped by type (specs, BOM, drawings, quotes, notes). "
            "Use this FIRST to understand what documents are available before searching. "
            "Returns file names and chunk counts per collection."
        ),
        "params": {
            "type": "object",
            "properties": {
                "project": {
                    "type": "string",
                    "description": "Project name. Defaults to 'default'.",
                },
                "doc_type": {
                    "type": "string",
                    "description": "Optional: filter to one document type ('specs', 'bom', 'drawings', 'quotes', 'notes').",
                },
            },
            "required": [],
        },
        "fn": _list_documents,
    },
    {
        "name": "get_collection_stats",
        "description": (
            "Get chunk counts per document collection for the project. "
            "Use to check data coverage before running searches. "
            "Returns total chunks and project-scoped chunks per collection."
        ),
        "params": {
            "type": "object",
            "properties": {
                "project": {
                    "type": "string",
                    "description": "Project name. Defaults to 'default'.",
                },
            },
            "required": [],
        },
        "fn": _get_collection_stats,
    },
    {
        "name": "cross_reference",
        "description": (
            "Cross-reference a specification value across BOM and drawings. "
            "Given a technical specification value (e.g., '630A', '12kV'), "
            "find matching parts in the BOM and relevant drawings. "
            "Use after get_specifications to verify and locate related components."
        ),
        "params": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The specification value or term to cross-reference (e.g., '630A rated current').",
                },
                "source_value": {
                    "type": "string",
                    "description": "Optional: the exact value from specs to search for in BOM/drawings.",
                },
                "project": {
                    "type": "string",
                    "description": "Project name. Defaults to 'default'.",
                },
                "n_results": {
                    "type": "integer",
                    "description": "Number of results per collection. Default 3.",
                },
            },
            "required": ["query"],
        },
        "fn": _cross_reference,
    },
    {
        "name": "validate_specification",
        "description": (
            "Verify whether a claimed specification value appears in authoritative "
            "project documents (specs and drawings). Returns a verification verdict "
            "(verified/unverified) with supporting citations. "
            "Use this to fact-check LLM claims before presenting them to the user."
        ),
        "params": {
            "type": "object",
            "properties": {
                "claim": {
                    "type": "string",
                    "description": "The specification claim to verify (e.g., 'The rated voltage is 12kV').",
                },
                "project": {
                    "type": "string",
                    "description": "Project name. Defaults to 'default'.",
                },
                "n_results": {
                    "type": "integer",
                    "description": "Number of results to check. Default 3.",
                },
            },
            "required": ["claim"],
        },
        "fn": _validate_specification,
    },
    {
        "name": "summarize_project",
        "description": (
            "Get a high-level overview of the current project: total document count, "
            "which collections are populated, which are empty. "
            "Use at the start of a conversation to orient yourself about available data."
        ),
        "params": {
            "type": "object",
            "properties": {
                "project": {
                    "type": "string",
                    "description": "Project name. Defaults to 'default'.",
                },
            },
            "required": [],
        },
        "fn": _summarize_project,
    },
    {
        "name": "get_context_window",
        "description": (
            "Retrieve broader context around a specific search hit. "
            "Given a file name and section, returns neighboring chunks for deeper reading. "
            "Use after an initial search when you need more detail about a specific finding."
        ),
        "params": _search_params(
            {
                "doc_type": {
                    "type": "string",
                    "description": "Document type to search in: 'specs', 'bom', 'drawings', 'quotes', 'notes'.",
                },
            }
        ),
        "fn": _get_context_window,
    },
]


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


def all_tools() -> list[ToolSpec]:
    """Build the canonical list of all tools."""
    return [
        ToolSpec(
            name=t["name"],
            description=t["description"],
            params=t["params"],
            fn=t["fn"],
        )
        for t in _TOOL_DEFINITIONS
    ]


def tool_by_name(name: str) -> ToolSpec | None:
    for t in all_tools():
        if t.name == name:
            return t
    return None


def dispatch(name: str, args: dict) -> list[dict]:
    """Dispatch a tool call by name with the given arguments."""
    t = tool_by_name(name)
    if t is None:
        raise ValueError(f"unknown tool: {name}")
    # Inject project from args, defaulting to 'default'
    if "project" not in args:
        args["project"] = "default"
    # Map old-style 'filters' dict to flat params for backward compat
    filters = args.pop("filters", None)
    if isinstance(filters, dict):
        args.setdefault("project", filters.get("project", args.get("project", "default")))
        args.setdefault("file_name", filters.get("file_name"))
        args.setdefault("section", filters.get("section"))
    # Filter out None-valued args for cleaner dispatch
    clean_args = {k: v for k, v in args.items() if v is not None}
    return t.fn(**clean_args)


# ---------------------------------------------------------------------------
# Provider-specific schema translation (with Gemini sanitizer)
# ---------------------------------------------------------------------------


def to_openai_tools() -> list[dict]:
    """OpenAI / opencode-go function-calling schema."""
    return [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description,
                "parameters": t.params,
            },
        }
        for t in all_tools()
    ]


def to_claude_tools() -> list[dict]:
    """Anthropic Claude tool schema."""
    return [
        {
            "name": t.name,
            "description": t.description,
            "input_schema": t.params,
        }
        for t in all_tools()
    ]


def _sanitize_for_gemini(schema: dict) -> dict:
    """Comprehensive Gemini FunctionDeclaration schema sanitizer.

    Gemini's protobuf-based FunctionDeclaration API rejects:
    - `additionalProperties` (proto3 has no open maps)
    - Nested objects with optional fields (triggers `whichOneof` errors)
    - `anyOf`/`oneOf`/`allOf` (not supported in proto3 schema)
    - `null` types or nullable fields (proto3 doesn't have null)
    - Empty `properties` dicts (confuses proto3 oneof generation)

    This sanitizer:
    1. Strips `additionalProperties` everywhere
    2. Ensures all objects have at least one property
    3. Converts `anyOf: [type, null]` to just `type`
    4. Removes empty `properties` objects
    5. Adds `"required"` for all non-optional fields to avoid oneof issues
    """
    cleaned: dict = {}
    for k, v in schema.items():
        if k == "additionalProperties":
            continue
        if isinstance(v, dict):
            # Handle anyOf used for nullable: [{"type": "string"}, {"type": "null"}]
            if "anyOf" in v:
                non_null = [opt for opt in v["anyOf"] if opt.get("type") != "null"]
                if len(non_null) == 1:
                    v = non_null[0]
                else:
                    v["anyOf"] = non_null
            # Recurse into nested objects
            sanitized = _sanitize_for_gemini(v)
            # Remove empty properties dicts (causes whichOneof)
            if k == "properties" and not sanitized:
                continue
            cleaned[k] = sanitized
        elif isinstance(v, list):
            cleaned[k] = [
                _sanitize_for_gemini(item) if isinstance(item, dict) else item
                for item in v
            ]
        else:
            cleaned[k] = v
    # If this is an object type with properties, ensure all fields are in required
    # to avoid protobuf oneof generation for optional fields
    if cleaned.get("type") == "object" and "properties" in cleaned and "required" not in cleaned:
        cleaned["required"] = []
    return cleaned


def to_gemini_tools() -> list[dict]:
    """Google Gemini FunctionDeclaration (via google-generativeai)."""
    return [
        {
            "name": t.name,
            "description": t.description,
            "parameters": _sanitize_for_gemini(t.params),
        }
        for t in all_tools()
    ]


def tools_for_provider(provider: str) -> list[dict]:
    """Return tool schemas formatted for the given LLM provider."""
    if provider in ("openai", "opencode"):
        return to_openai_tools()
    if provider == "claude":
        return to_claude_tools()
    if provider == "gemini":
        return to_gemini_tools()
    raise ValueError(f"unknown provider: {provider}")
