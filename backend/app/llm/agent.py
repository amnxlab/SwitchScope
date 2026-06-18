"""Multi-provider LLM agent with tool-calling loop + citation verification.

Stream events emitted to the frontend:
  {"type": "token", "text": "..."}                - answer token delta
  {"type": "tool_call", "name": "...", "args": {...}}  - tool being called
  {"type": "evidence", "citation": {...}}         - verified citation
  {"type": "notes", "text": "..."}                - engineering notes
  {"type": "done", "result": {...}}               - final ChatResult
  {"type": "error", "message": "..."}             - error
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, AsyncIterator, Optional

from app.config import Settings, load_settings
from app.conversations.store import get_conversation_store
from app.llm.prompts import NOT_FOUND, SYSTEM_PROMPT
from app.llm.providers import (
    Done,
    LLMProvider,
    Message,
    TextDelta,
    ToolCall,
    Usage,
    get_provider,
)
from app.llm.verify_citations import VerificationResult, verify
from app.mcp.tool_registry import dispatch, tools_for_provider
from app.observability.cost_tracker import get_tracker
from app.observability.logging import get_logger
from app.schemas import Citation, ChatResult, RetrievedChunk


MAX_ITERATIONS = 5


@dataclass
class AgentContext:
    settings: Settings
    provider: LLMProvider
    project: str
    messages: list[Message]
    retrieved_chunks: list[RetrievedChunk]
    tool_calls_made: list[str]
    answer_text: str


def _budget_chunks(
    chunks: list[RetrievedChunk], max_tokens: int
) -> list[RetrievedChunk]:
    """Truncate retrieved chunks to fit max_context_tokens (rough estimate)."""
    import tiktoken

    enc = tiktoken.get_encoding("cl100k_base")
    kept: list[RetrievedChunk] = []
    used = 0
    for c in chunks:
        # Use parent_text if available (richer context), else text
        body = c.parent_text or c.text
        n = len(enc.encode(body))
        if used + n > max_tokens:
            continue
        kept.append(c)
        used += n
    return kept


def _evidence_section(chunks: list[RetrievedChunk]) -> str:
    """Build the Evidence block the LLM is asked to produce."""
    lines = []
    for c in chunks:
        excerpt = (c.parent_text or c.text)[:200].replace("\n", " ")
        lines.append(
            f"- File: {c.file_name} | Section: {c.section} | "
            f"Page: {c.page_number} | Excerpt: {excerpt}"
        )
    return "\n".join(lines)


def _parse_engineering_notes(answer: str) -> tuple[str, str]:
    """Split Engineering Notes off the answer; return (answer_without_notes, notes)."""
    m = re.search(
        r"Engineering Notes:\s*(.+?)$",
        answer,
        re.DOTALL | re.IGNORECASE,
    )
    if m:
        notes = m.group(1).strip()
        clean = answer[: m.start()].rstrip()
        return clean, notes
    return answer, ""


async def run_agent(
    user_message: str,
    conversation_id: Optional[str] = None,
    project: Optional[str] = None,
    settings: Optional[Settings] = None,
    provider: Optional[LLMProvider] = None,
    history: Optional[list[dict]] = None,
) -> AsyncIterator[dict[str, Any]]:
    """Run the agent and yield stream events.

    On completion, persists the user message + assistant reply to the
    conversation store (creating a conversation if conversation_id is None).
    """
    settings = settings or load_settings()
    log = get_logger("agent")
    provider = provider or get_provider(settings)
    project = project or settings.project

    # Resolve / create conversation
    conv_store = get_conversation_store(settings)
    if conversation_id is None:
        title = user_message[:60] + ("..." if len(user_message) > 60 else "")
        conv = conv_store.create(title=title, project=project)
        conversation_id = conv.id
        conv_store.append_message(conversation_id, "user", user_message)
    else:
        conv_store.append_message(conversation_id, "user", user_message)
        if history is None:
            history = conv_store.history_for_agent(conversation_id, limit=10)

    # Build messages
    messages: list[Message] = [Message(role="system", content=SYSTEM_PROMPT)]
    for h in history or []:
        messages.append(Message(role=h["role"], content=h["content"]))
    messages.append(Message(role="user", content=user_message))

    ctx = AgentContext(
        settings=settings,
        provider=provider,
        project=project,
        messages=messages,
        retrieved_chunks=[],
        tool_calls_made=[],
        answer_text="",
    )

    try:
        async for ev in _agent_loop(ctx):
            yield ev
    except Exception as e:
        log.exception("agent_error", error=str(e))
        yield {"type": "error", "message": str(e)}
        return

    # Verify citations
    verif: VerificationResult = verify(ctx.answer_text, ctx.retrieved_chunks)
    answer_clean, notes = _parse_engineering_notes(verif.answer)
    if not notes:
        notes = verif.answer.split("Engineering Notes:")[-1].strip() if "Engineering Notes:" in verif.answer else ""

    # Persist assistant message
    citations = verif.citations
    conv_store.append_message(
        conversation_id,
        "assistant",
        answer_clean,
        sources=citations,
    )

    result = ChatResult(
        answer=answer_clean,
        evidence=citations,
        engineering_notes=notes,
        verified=verif.verified,
        conversation_id=conversation_id,
        tool_calls=ctx.tool_calls_made,
    )
    yield {"type": "done", "result": result.model_dump()}


async def _agent_loop(ctx: AgentContext) -> AsyncIterator[dict[str, Any]]:
    """Provider-agnostic tool-call loop."""
    log = get_logger("agent.loop")
    tools = tools_for_provider(ctx.provider.name)

    for iteration in range(MAX_ITERATIONS):
        log.debug("agent_iteration", iteration=iteration, provider=ctx.provider.name)

        tool_calls: list[ToolCall] = []
        text_parts: list[str] = []
        usage: Optional[Usage] = None

        async for event in ctx.provider.stream(ctx.messages, tools):
            if isinstance(event, TextDelta):
                text_parts.append(event.text)
                yield {"type": "token", "text": event.text}
            elif isinstance(event, ToolCall):
                tool_calls.append(event)
            elif isinstance(event, Usage):
                usage = event
            elif isinstance(event, Done):
                pass

        # Record usage / cost
        if usage:
            try:
                get_tracker(ctx.settings).record(
                    usage.provider, usage.model,
                    usage.input_tokens, usage.output_tokens,
                )
            except Exception:
                pass

        # Append assistant message (with any tool calls)
        assistant_msg = Message(
            role="assistant",
            content="".join(text_parts),
            tool_calls=tool_calls,
        )
        ctx.messages.append(assistant_msg)
        ctx.answer_text = "".join(text_parts)

        if not tool_calls:
            # No more tool calls -> we're done
            # Emit evidence events for verified citations
            verif = verify(ctx.answer_text, ctx.retrieved_chunks)
            for cite in verif.citations:
                yield {"type": "evidence", "citation": cite.model_dump()}
            if verif.dropped:
                yield {
                    "type": "notes",
                    "text": f"[unverified citations dropped: {', '.join(c.file_name for c in verif.dropped)}]",
                }
            return

        # Execute each tool call
        for tc in tool_calls:
            ctx.tool_calls_made.append(tc.name)
            yield {"type": "tool_call", "name": tc.name, "args": tc.args}
            try:
                # Force project isolation for all tools
                args = dict(tc.args)
                args["project"] = ctx.project
                results = dispatch(tc.name, args)
            except Exception as e:
                log.warning("tool_dispatch_failed", tool=tc.name, error=str(e))
                results = []

            # Collect retrieved chunks for verification later
            for r in results:
                if not isinstance(r, dict):
                    continue
                ctx.retrieved_chunks.append(
                    RetrievedChunk(
                        text=r.get("excerpt", "") or r.get("text", ""),
                        parent_text=r.get("parent_text", ""),
                        file_name=r.get("file_name", ""),
                        doc_type=r.get("doc_type", ""),
                        page_number=r.get("page_number", 1) or 1,
                        section=r.get("section", ""),
                        relevance_score=r.get("relevance_score", 0.0),
                    )
                )

            # Emit workflow hints from tool result metadata
            if results and isinstance(results[0], dict) and results[0].get("_meta"):
                meta = results[0]["_meta"]
                if meta.get("confidence") == "low" and meta.get("suggested_next_steps"):
                    yield {
                        "type": "notes",
                        "text": f"[{tc.name}] confidence is low. Suggested next steps: {', '.join(meta['suggested_next_steps'])}",
                    }

            # Format tool result for the LLM
            tool_msg = Message(
                role="tool",
                tool_call_id=tc.id,
                name=tc.name,
                content=json.dumps(results, ensure_ascii=False),
            )
            ctx.messages.append(tool_msg)

    log.warning("agent_max_iterations_reached")
    yield {
        "type": "notes",
        "text": "[agent stopped after max iterations]",
    }
