"""Chat endpoint with SSE streaming.

POST /api/chat -> Server-Sent Events stream of:
  data: {"type": "token", "text": "..."}
  data: {"type": "tool_call", "name": "...", "args": {...}}
  data: {"type": "evidence", "citation": {...}}
  data: {"type": "done", "result": {...}}
  data: {"type": "error", "message": "..."}
"""
from __future__ import annotations

import asyncio
import json
from typing import Any, AsyncIterator

from fastapi import APIRouter
from sse_starlette.sse import EventSourceResponse

from app.config import load_settings
from app.observability.logging import get_logger
from app.schemas import ChatRequest

router = APIRouter(prefix="/api", tags=["chat"])
log = get_logger("api.chat")


@router.post("/chat")
async def chat(req: ChatRequest):
    """Stream agent events as SSE."""
    from app.llm.agent import run_agent

    async def event_gen() -> AsyncIterator[dict[str, str]]:
        try:
            async for ev in run_agent(
                user_message=req.message,
                conversation_id=req.conversation_id,
                project=req.project,
            ):
                yield {"event": "message", "data": json.dumps(ev, ensure_ascii=False, default=str)}
        except Exception as e:
            log.exception("chat_stream_error", error=str(e))
            yield {
                "event": "message",
                "data": json.dumps({"type": "error", "message": str(e)}),
            }

    return EventSourceResponse(event_gen())
