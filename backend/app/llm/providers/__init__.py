"""LLM provider factory."""
from __future__ import annotations

from typing import Optional

from app.config import Settings, load_settings
from app.llm.providers.base import (
    Done,
    LLMProvider,
    Message,
    TextDelta,
    ToolCall,
    Usage,
)


class ProviderNotAvailableError(RuntimeError):
    """Raised when the configured provider's Python package is not installed."""

    def __init__(self, provider: str, package: str) -> None:
        super().__init__(
            f"Provider '{provider}' is not available because package '{package}' "
            f"is not installed. Run: pip install {package}"
        )
        self.provider = provider
        self.package = package


def get_provider(settings: Optional[Settings] = None) -> LLMProvider:
    """Build the configured LLM provider."""
    settings = settings or load_settings()
    name = settings.llm.provider
    try:
        if name == "openai":
            from app.llm.providers.openai_provider import OpenAIProvider

            return OpenAIProvider(settings)
        if name == "claude":
            from app.llm.providers.claude_provider import ClaudeProvider

            return ClaudeProvider(settings)
        if name == "gemini":
            from app.llm.providers.gemini_provider import GeminiProvider

            return GeminiProvider(settings)
        if name == "opencode":
            from app.llm.providers.opencode_provider import OpencodeProvider

            return OpencodeProvider(settings)
    except ModuleNotFoundError as e:
        package_map = {
            "openai": "openai",
            "claude": "anthropic",
            "gemini": "google-generativeai",
            "opencode": "openai",
        }
        raise ProviderNotAvailableError(name, package_map.get(name, name)) from e
    raise ValueError(f"unknown llm.provider: {name}")


__all__ = [
    "Done",
    "LLMProvider",
    "Message",
    "TextDelta",
    "ToolCall",
    "Usage",
    "ProviderNotAvailableError",
    "get_provider",
]
