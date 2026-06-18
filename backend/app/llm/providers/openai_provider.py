"""OpenAI provider (also used for opencode-go since it's OpenAI-compatible)."""
from __future__ import annotations

import json
from typing import Any, AsyncIterator, Optional

from app.config import Settings
from app.llm.providers.base import (
    Done,
    LLMProvider,
    Message,
    TextDelta,
    ToolCall,
    Usage,
)


class OpenAIProvider(LLMProvider):
    name = "openai"

    def __init__(self, settings: Settings, base_url: Optional[str] = None,
                 api_key: Optional[str] = None, model: Optional[str] = None) -> None:
        from openai import AsyncOpenAI

        self._settings = settings
        creds = settings.llm.openai
        self._model = model or creds.model
        self._client = AsyncOpenAI(
            api_key=api_key or creds.api_key,
            base_url=base_url or creds.base_url or None,
        )

    @property
    def model(self) -> str:
        return self._model

    def _to_openai_messages(self, messages: list[Message]) -> list[dict]:
        out: list[dict] = []
        for m in messages:
            if m.role == "tool":
                out.append(
                    {
                        "role": "tool",
                        "tool_call_id": m.tool_call_id or "",
                        "content": m.content,
                    }
                )
            elif m.role == "assistant" and m.tool_calls:
                out.append(
                    {
                        "role": "assistant",
                        "content": m.content or None,
                        "tool_calls": [
                            {
                                "id": tc.id,
                                "type": "function",
                                "function": {
                                    "name": tc.name,
                                    "arguments": json.dumps(tc.args, ensure_ascii=False),
                                },
                            }
                            for tc in m.tool_calls
                        ],
                    }
                )
            else:
                out.append({"role": m.role, "content": m.content})
        return out

    async def stream(
        self,
        messages: list[Message],
        tools: list[dict],
    ) -> AsyncIterator[Any]:
        in_tokens = out_tokens = 0
        final_parts: list[str] = []
        pending_tool_calls: dict[int, dict] = {}

        stream = await self._client.chat.completions.create(
            model=self._model,
            messages=self._to_openai_messages(messages),
            tools=tools or None,
            stream=True,
            stream_options={"include_usage": True},
        )

        async for chunk in stream:
            if chunk.usage:
                in_tokens = chunk.usage.prompt_tokens
                out_tokens = chunk.usage.completion_tokens

            if not chunk.choices:
                continue
            choice = chunk.choices[0]
            delta = choice.delta

            if delta.content:
                final_parts.append(delta.content)
                yield TextDelta(text=delta.content)

            if delta.tool_calls:
                for tc in delta.tool_calls:
                    slot = tc.index
                    if slot not in pending_tool_calls:
                        pending_tool_calls[slot] = {
                            "id": tc.id or "",
                            "name": "",
                            "args": "",
                        }
                    if tc.id:
                        pending_tool_calls[slot]["id"] = tc.id
                    if tc.function:
                        if tc.function.name:
                            pending_tool_calls[slot]["name"] = tc.function.name
                        if tc.function.arguments:
                            pending_tool_calls[slot]["args"] += tc.function.arguments

            if choice.finish_reason:
                # Emit any completed tool calls
                for slot in sorted(pending_tool_calls):
                    tc_data = pending_tool_calls[slot]
                    try:
                        args = json.loads(tc_data["args"] or "{}")
                    except json.JSONDecodeError:
                        args = {}
                    yield ToolCall(id=tc_data["id"], name=tc_data["name"], args=args)

        yield Usage(provider=self.name, model=self._model,
                    input_tokens=in_tokens, output_tokens=out_tokens)
        yield Done(final_text="".join(final_parts), finish_reason="stop")
