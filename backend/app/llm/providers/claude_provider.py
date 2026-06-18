"""Anthropic Claude provider."""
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


class ClaudeProvider(LLMProvider):
    name = "claude"

    def __init__(self, settings: Settings, api_key: Optional[str] = None,
                 model: Optional[str] = None) -> None:
        from anthropic import AsyncAnthropic

        creds = settings.llm.claude
        self._model = model or creds.model
        self._client = AsyncAnthropic(api_key=api_key or creds.api_key)

    @property
    def model(self) -> str:
        return self._model

    def _split_system(self, messages: list[Message]) -> tuple[str, list[dict]]:
        system = ""
        out: list[dict] = []
        for m in messages:
            if m.role == "system":
                system = (system + "\n\n" + m.content).strip() if system else m.content
                continue
            if m.role == "tool":
                out.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": m.tool_call_id or "",
                                "content": m.content,
                            }
                        ],
                    }
                )
            elif m.role == "assistant" and m.tool_calls:
                blocks: list[dict] = []
                if m.content:
                    blocks.append({"type": "text", "text": m.content})
                for tc in m.tool_calls:
                    blocks.append(
                        {
                            "type": "tool_use",
                            "id": tc.id,
                            "name": tc.name,
                            "input": tc.args,
                        }
                    )
                out.append({"role": "assistant", "content": blocks})
            else:
                out.append({"role": m.role, "content": m.content})
        return system, out

    async def stream(
        self,
        messages: list[Message],
        tools: list[dict],
    ) -> AsyncIterator[Any]:
        system, msgs = self._split_system(messages)
        in_tokens = out_tokens = 0
        final_parts: list[str] = []
        pending_tools: list[dict] = []

        async with self._client.messages.stream(
            model=self._model,
            system=system,
            messages=msgs,
            tools=tools,
            max_tokens=4096,
        ) as stream:
            async for event in stream:
                if event.type == "content_block_delta":
                    if event.delta.type == "text_delta":
                        final_parts.append(event.delta.text)
                        yield TextDelta(text=event.delta.text)
                    elif event.delta.type == "input_json_delta":
                        if pending_tools:
                            pending_tools[-1]["args"] += event.delta.partial_json
                elif event.type == "content_block_start":
                    if event.content_block.type == "tool_use":
                        pending_tools.append(
                            {
                                "id": event.content_block.id,
                                "name": event.content_block.name,
                                "args": "",
                            }
                        )
                elif event.type == "content_block_stop":
                    pass  # tool args complete; emitted at message_stop

            final_msg = await stream.get_final_message()
            in_tokens = final_msg.usage.input_tokens
            out_tokens = final_msg.usage.output_tokens

        for t in pending_tools:
            try:
                args = json.loads(t["args"] or "{}")
            except json.JSONDecodeError:
                args = {}
            yield ToolCall(id=t["id"], name=t["name"], args=args)

        yield Usage(provider=self.name, model=self._model,
                    input_tokens=in_tokens, output_tokens=out_tokens)
        yield Done(final_text="".join(final_parts), finish_reason="end_turn")
