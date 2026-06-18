"""Base LLM provider interface.

A provider emits a stream of typed events the agent loop consumes:
- TextDelta: a chunk of the final answer
- ToolCall: provider requests a tool execution
- Usage: token counts for cost tracking
- Done: stream finished, includes final text

This keeps the agent loop provider-agnostic: it just reacts to events.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Optional


@dataclass
class TextDelta:
    text: str


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict[str, Any]


@dataclass
class Usage:
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class Done:
    final_text: str = ""
    finish_reason: str = ""


@dataclass
class Message:
    """One message in the conversation, provider-agnostic."""
    role: str  # system | user | assistant | tool
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_call_id: Optional[str] = None  # for role=tool
    name: Optional[str] = None  # tool name for role=tool


class LLMProvider(ABC):
    """Provider-agnostic LLM interface."""

    name: str = "base"

    @property
    @abstractmethod
    def model(self) -> str: ...

    @abstractmethod
    async def stream(
        self,
        messages: list[Message],
        tools: list[dict],
    ) -> AsyncIterator[Any]:
        """Yield TextDelta | ToolCall | Usage | Done events.

        Implementations must:
        - yield TextDelta events as the answer streams
        - yield ToolCall events when the model requests a tool
        - yield exactly one Usage event with totals
        - yield exactly one Done event at the end
        """
        ...
        # pragma: no cover
        # The `...` after the docstring makes this a generator for typing
        if False:
            yield  # noqa: E701
