"""Health endpoint: liveness + readiness + config sanity + cost summary."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.config import Settings, load_settings
from app.llm.providers import ProviderNotAvailableError
from app.schemas import HealthResponse

router = APIRouter()


class CostSummary(BaseModel):
    providers: dict[str, dict[str, dict[str, float]]] = Field(default_factory=dict)


class ExtendedHealthResponse(HealthResponse):
    costs: dict[str, dict[str, dict[str, float]]] = Field(default_factory=dict)


def _check_chromadb(settings: Settings, project: str | None = None) -> tuple[bool, dict[str, int]]:
    try:
        from app.rag.vector_store import VectorStore

        vs = VectorStore(settings)
        project = project or settings.project
        counts = {name: vs.count(name, project=project) for name in settings.doc_types}
        return True, counts
    except Exception:
        return False, {}


def _get_costs() -> dict:
    try:
        from app.observability.cost_tracker import get_tracker

        return get_tracker().total()
    except Exception:
        return {}


@router.get("/health", response_model=ExtendedHealthResponse)
@router.get("/api/health", response_model=ExtendedHealthResponse)
def health(project: str | None = None) -> ExtendedHealthResponse:
    settings = load_settings()
    project = project or settings.project
    chroma_ok, counts = _check_chromadb(settings, project=project)

    provider_name, creds = settings.llm.creds_for()
    key_ok = bool(creds.api_key)
    embedding_model = settings.embedding.model

    # Detect whether the configured provider's package is installed
    provider_available = True
    try:
        from app.llm.providers import get_provider

        get_provider(settings)
    except ProviderNotAvailableError:
        provider_available = False

    status = "ok" if chroma_ok and key_ok and provider_available else "degraded"
    if not chroma_ok:
        status = "down"

    return ExtendedHealthResponse(
        status=status,
        chromadb=chroma_ok,
        llm_provider=provider_name,
        llm_model=creds.model,
        llm_key_configured=key_ok,
        embedding_provider=settings.embedding.provider,
        embedding_model=embedding_model,
        collections=counts,
        costs=_get_costs(),
        project=project,
    )
