"""opencode-go provider (OpenAI-compatible API).

opencode-go exposes an OpenAI-compatible chat completions endpoint, so we
reuse the OpenAI provider implementation with a different base_url + model.
"""
from __future__ import annotations

from typing import Optional

from app.config import Settings
from app.llm.providers.openai_provider import OpenAIProvider


class OpencodeProvider(OpenAIProvider):
    name = "opencode"

    def __init__(self, settings: Settings, api_key: Optional[str] = None,
                 model: Optional[str] = None) -> None:
        creds = settings.llm.opencode
        super().__init__(
            settings,
            base_url=creds.base_url or None,
            api_key=api_key or creds.api_key,
            model=model or creds.model,
        )
