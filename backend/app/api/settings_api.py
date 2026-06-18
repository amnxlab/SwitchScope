"""Settings management API.

Allows the frontend to view and update backend configuration. API keys are
always stored backend-side in config.json; only masked representations are
sent to the frontend.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from app.config import LLMConfig, ProviderCreds, Settings, _config_path, reload_settings

router = APIRouter(tags=["settings"])


# ---------------------------------------------------------------------------
# Public models (never expose raw API keys)
# ---------------------------------------------------------------------------


class ProviderView(BaseModel):
    api_key: str  # masked, e.g. "sk-...abcd" or "not_set"
    api_key_set: bool
    model: str
    base_url: str


THEMES = ["light", "dark", "midnight", "slate"]


class SettingsResponse(BaseModel):
    provider: str
    providers: list[str]
    available_models: dict[str, list[str]]
    theme: str
    available_themes: list[str]
    openai: ProviderView
    gemini: ProviderView
    claude: ProviderView
    opencode: ProviderView


class ProviderUpdate(BaseModel):
    api_key: Optional[str] = None  # If None/empty => keep existing key
    model: Optional[str] = None
    base_url: Optional[str] = None


class SettingsUpdateRequest(BaseModel):
    provider: Optional[str] = None
    theme: Optional[str] = None
    openai: Optional[ProviderUpdate] = None
    gemini: Optional[ProviderUpdate] = None
    claude: Optional[ProviderUpdate] = None
    opencode: Optional[ProviderUpdate] = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_PROVIDER_NAMES = ["openai", "gemini", "claude", "opencode"]

_GEMINI_FALLBACK_MODELS = [
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.5-pro",
    "gemini-2.0-flash",
    "gemini-2.0-flash-lite",
    "gemini-2.0-flash-thinking-exp",
    "gemini-1.5-flash",
    "gemini-1.5-flash-latest",
    "gemini-1.5-pro",
    "gemini-1.5-pro-latest",
]

_AVAILABLE_MODELS_STATIC: dict[str, list[str]] = {
    "openai": [
        "gpt-4o",
        "gpt-4o-mini",
        "gpt-4-turbo",
        "gpt-4-turbo-preview",
        "gpt-4",
        "gpt-3.5-turbo",
        "o1",
        "o1-mini",
        "o3-mini",
    ],
    "claude": [
        "claude-3-7-sonnet-latest",
        "claude-3-5-sonnet-latest",
        "claude-3-5-sonnet-20241022",
        "claude-3-opus-latest",
        "claude-3-haiku-latest",
    ],
    "opencode": [
        "opencode-go/glm-5.2",
    ],
}

# ---------------------------------------------------------------------------
# Dynamic model lists (cached)
# ---------------------------------------------------------------------------

_GEMINI_MODEL_CACHE: tuple[float, list[str]] | None = None
_GEMINI_CACHE_TTL_SECONDS = 300


def _list_gemini_models(api_key: str) -> list[str]:
    """Fetch available Gemini models from Google's ModelService.ListModels.

    Falls back to a safe static list if the API call fails.
    """
    import google.generativeai as genai

    genai.configure(api_key=api_key)
    models = genai.list_models()
    names: list[str] = []
    for m in models:
        name = str(m.name).removeprefix("models/")
        methods = getattr(m, "supported_generation_methods", []) or []
        if "generateContent" in methods and name:
            names.append(name)
    return sorted(set(names), key=lambda n: n.lower())


def _get_gemini_models(api_key: str) -> list[str]:
    global _GEMINI_MODEL_CACHE
    now = time.time()
    if _GEMINI_MODEL_CACHE is not None:
        cached_at, models = _GEMINI_MODEL_CACHE
        if now - cached_at < _GEMINI_CACHE_TTL_SECONDS:
            return models
    try:
        models = _list_gemini_models(api_key)
        _GEMINI_MODEL_CACHE = (now, models)
        return models
    except Exception:
        return _GEMINI_FALLBACK_MODELS


def _mask_key(key: str) -> str:
    if not key:
        return "not_set"
    if len(key) <= 8:
        return "set"
    return f"{key[:4]}...{key[-4:]}"


def _provider_view(creds: ProviderCreds) -> ProviderView:
    return ProviderView(
        api_key=_mask_key(creds.api_key),
        api_key_set=bool(creds.api_key),
        model=creds.model,
        base_url=creds.base_url,
    )


def _available_models(settings: Settings) -> dict[str, list[str]]:
    """Build provider -> model list map. Gemini is resolved live when a key is set."""
    result = dict(_AVAILABLE_MODELS_STATIC)

    gemini_key = settings.llm.gemini.api_key
    gemini_current = settings.llm.gemini.model
    gemini_models = _get_gemini_models(gemini_key) if gemini_key else _GEMINI_FALLBACK_MODELS
    # Always include the currently configured model so the dropdown can select it.
    if gemini_current and gemini_current not in gemini_models:
        gemini_models = sorted([*gemini_models, gemini_current], key=lambda n: n.lower())
    result["gemini"] = gemini_models

    return result


def _settings_response(settings: Settings) -> SettingsResponse:
    return SettingsResponse(
        provider=settings.llm.provider,
        providers=_PROVIDER_NAMES,
        available_models=_available_models(settings),
        theme=settings.theme,
        available_themes=THEMES,
        openai=_provider_view(settings.llm.openai),
        gemini=_provider_view(settings.llm.gemini),
        claude=_provider_view(settings.llm.claude),
        opencode=_provider_view(settings.llm.opencode),
    )


def _apply_provider_update(current: ProviderCreds, update: ProviderUpdate) -> None:
    # An empty string from the frontend means "do not change" because the form
    # masks existing keys with placeholder text. Only overwrite when a non-empty
    # value is supplied.
    if update.api_key is not None and update.api_key.strip():
        current.api_key = update.api_key.strip()
    if update.model is not None and update.model.strip():
        current.model = update.model.strip()
    if update.base_url is not None:
        current.base_url = update.base_url.strip()


def _write_config(settings: Settings) -> None:
    path = _config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = settings.model_dump(mode="json")
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get("/api/settings", response_model=SettingsResponse)
def get_settings() -> SettingsResponse:
    settings = reload_settings()
    return _settings_response(settings)


@router.put("/api/settings", response_model=SettingsResponse)
def update_settings(payload: SettingsUpdateRequest) -> SettingsResponse:
    settings = reload_settings()

    if payload.provider is not None:
        if payload.provider not in _PROVIDER_NAMES:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid provider '{payload.provider}'. Must be one of {_PROVIDER_NAMES}.",
            )
        settings.llm.provider = payload.provider

    if payload.theme is not None:
        if payload.theme not in THEMES:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid theme '{payload.theme}'. Must be one of {THEMES}.",
            )
        settings.theme = payload.theme

    if payload.openai:
        _apply_provider_update(settings.llm.openai, payload.openai)
    if payload.gemini:
        _apply_provider_update(settings.llm.gemini, payload.gemini)
    if payload.claude:
        _apply_provider_update(settings.llm.claude, payload.claude)
    if payload.opencode:
        _apply_provider_update(settings.llm.opencode, payload.opencode)

    _write_config(settings)
    return _settings_response(reload_settings())
