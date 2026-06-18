"""Application configuration loader (Pydantic Settings).

Reads `backend/config.json` (path overridable via SWITCHSCOPE_CONFIG env var).
All secrets stay backend-side; never expose API keys to the frontend.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ProviderCreds(BaseModel):
    api_key: str = ""
    model: str = ""
    base_url: str = ""


class LLMConfig(BaseModel):
    provider: str = "openai"
    openai: ProviderCreds = Field(default_factory=lambda: ProviderCreds(model="gpt-4o"))
    gemini: ProviderCreds = Field(
        default_factory=lambda: ProviderCreds(model="gemini-2.5-flash")
    )
    claude: ProviderCreds = Field(
        default_factory=lambda: ProviderCreds(model="claude-3-7-sonnet-latest")
    )
    opencode: ProviderCreds = Field(
        default_factory=lambda: ProviderCreds(model="opencode-go/glm-5.2")
    )

    @field_validator("provider")
    @classmethod
    def _valid_provider(cls, v: str) -> str:
        allowed = {"openai", "gemini", "claude", "opencode"}
        if v not in allowed:
            raise ValueError(f"llm.provider must be one of {allowed}, got '{v}'")
        return v

    def creds_for(self, provider: Optional[str] = None) -> tuple[str, ProviderCreds]:
        name = provider or self.provider
        creds_map = {
            "openai": self.openai,
            "gemini": self.gemini,
            "claude": self.claude,
            "opencode": self.opencode,
        }
        return name, creds_map[name]


class EmbeddingConfig(BaseModel):
    provider: str = "openai"
    model: str = "text-embedding-3-small"
    cache_path: str = "C:/Switchgear/cache/embeddings.db"


class RerankerConfig(BaseModel):
    model: str = "bce-reranker-base_v1"


class DataPaths(BaseModel):
    specs: str = "C:/Switchgear/data/specs"
    quotes: str = "C:/Switchgear/data/quotes"
    bom: str = "C:/Switchgear/data/bom"
    drawings: str = "C:/Switchgear/data/drawings"
    notes: str = "C:/Switchgear/data/notes"


class Settings(BaseSettings):
    """Top-level application settings."""

    model_config = SettingsConfigDict(extra="ignore")

    data_paths: DataPaths = Field(default_factory=DataPaths)
    chromadb_path: str = "C:/Switchgear/chromadb"
    project: str = "default"
    theme: str = "light"

    llm: LLMConfig = Field(default_factory=LLMConfig)
    embedding: EmbeddingConfig = Field(default_factory=EmbeddingConfig)
    reranker: RerankerConfig = Field(default_factory=RerankerConfig)

    offline_mode: bool = False

    chunk_size_tokens: int = 600
    chunk_overlap_tokens: int = 100
    parent_chunk_tokens: int = 1500

    retrieval_top_k: int = 5
    retrieval_candidate_k: int = 20

    max_context_tokens: int = 12000
    max_tokens_per_query: int = 8000

    watch_data_folders: bool = True

    # Derived helpers
    @property
    def doc_types(self) -> list[str]:
        return ["specs", "quotes", "bom", "drawings", "notes"]

    def path_for(self, doc_type: str) -> str:
        return getattr(self.data_paths, doc_type)


_config_cache: Optional[Settings] = None


def _config_path() -> Path:
    env = os.getenv("SWITCHSCOPE_CONFIG")
    if env:
        return Path(env)
    here = Path(__file__).resolve().parent.parent
    return here / "config.json"


def load_settings(force: bool = False) -> Settings:
    """Load and cache settings from config.json (or env override)."""
    global _config_cache
    if _config_cache is not None and not force:
        return _config_cache

    path = _config_path()
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        _config_cache = Settings(**data)
    else:
        _config_cache = Settings()
    return _config_cache


def reload_settings() -> Settings:
    return load_settings(force=True)
