"""Google Gemini provider."""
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

# Monkey-patch google.generativeai's protobuf usage for protobuf 5.x compatibility.
# The SDK calls .whichOneof() (lowercase) on generated proto messages, which was
# removed in protobuf 5.x in favor of .WhichOneof(). We patch the generated Part
# proto class to expose .whichOneof as an alias of .WhichOneof().
try:
    from google.generativeai import protos

    _PartProto = type(protos.Part.pb(protos.Part()))
    if not hasattr(_PartProto, "whichOneof") and hasattr(_PartProto, "WhichOneof"):
        _PartProto.whichOneof = _PartProto.WhichOneof
except Exception:
    pass




class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self, settings: Settings, api_key: Optional[str] = None,
                 model: Optional[str] = None) -> None:
        import google.generativeai as genai

        creds = settings.llm.gemini
        genai.configure(api_key=api_key or creds.api_key)
        self._model_name = model or creds.model
        self._gen_model = genai.GenerativeModel(
            self._model_name,
            tools=self._empty_tools(),
        )

    @property
    def model(self) -> str:
        return self._model_name

    @staticmethod
    def _empty_tools() -> list[dict]:
        # Tools are added per-request via tool_config; placeholder for init.
        return []

    def _build_history(self, messages: list[Message]) -> tuple[str, list[dict], list[dict]]:
        """Return (system_prompt, history, tools_args)."""
        system = ""
        history: list[dict] = []
        for m in messages:
            if m.role == "system":
                system = (system + "\n\n" + m.content).strip() if system else m.content
                continue
            if m.role == "tool":
                history.append(
                    {
                        "role": "function",
                        "parts": [{"function_response": {
                            "name": m.name or "tool",
                            "response": {"result": m.content},
                        }}],
                    }
                )
            elif m.role == "assistant" and m.tool_calls:
                parts: list[dict] = []
                if m.content:
                    parts.append({"text": m.content})
                for tc in m.tool_calls:
                    parts.append({"function_call": {"name": tc.name, "args": tc.args}})
                history.append({"role": "model", "parts": parts})
            else:
                history.append({"role": m.role, "parts": [{"text": m.content}]})
        return system, history, []

    async def stream(
        self,
        messages: list[Message],
        tools: list[dict],
    ) -> AsyncIterator[Any]:
        import google.generativeai as genai

        system, history, _ = self._build_history(messages)
        if system:
            history = [{"role": "user", "parts": [{"text": system}]},
                       {"role": "model", "parts": [{"text": "Understood."}]}] + history

        # Gemini's function declarations
        decls = [
            {"name": t["name"], "description": t["description"],
             "parameters": t.get("parameters", {})}
            for t in tools
        ]
        model = genai.GenerativeModel(self._model_name, tools=[decls])

        final_parts: list[str] = []
        in_tokens = out_tokens = 0

        chat = model.start_chat(history=history[:-1] if len(history) > 1 else [])
        last = history[-1] if history else {"role": "user", "parts": [{"text": ""}]}

        response = await chat.send_message_async(last["parts"], stream=True)
        async for chunk in response:
            try:
                text = chunk.text
            except ValueError:
                # chunk.text raises when the chunk contains a function_call.
                text = ""
            if text:
                final_parts.append(text)
                yield TextDelta(text=text)
            # Tool calls
            for cand in getattr(chunk, "candidates", []) or []:
                for part in cand.content.parts:
                    if hasattr(part, "function_call") and part.function_call:
                        fc = part.function_call
                        yield ToolCall(
                            id=str(getattr(fc, "id", "") or fc.name),
                            name=fc.name,
                            args=dict(fc.args) if fc.args else {},
                        )
            if getattr(chunk, "usage_metadata", None):
                in_tokens = chunk.usage_metadata.prompt_token_count or 0
                out_tokens = chunk.usage_metadata.candidates_token_count or 0

        yield Usage(provider=self.name, model=self._model_name,
                    input_tokens=in_tokens, output_tokens=out_tokens)
        yield Done(final_text="".join(final_parts), finish_reason="stop")
