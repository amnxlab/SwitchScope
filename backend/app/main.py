"""FastAPI app factory.

Wires CORS, structlog middleware with request IDs, mounts all routers.
MCP HTTP transport mounted at /mcp once Phase 4 lands (currently optional import).
"""
from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import load_settings
from app.observability.logging import (
    bind_request_context,
    configure_logging,
    get_logger,
)


class RequestIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        bind_request_context(request_id=request_id, path=request.url.path)
        response = await call_next(request)
        response.headers["x-request-id"] = request_id
        return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings()
    configure_logging(json_output=False)
    log = get_logger("startup")
    log.info("switchscope_starting", provider=settings.llm.provider, project=settings.project)
    # Start file watcher for auto-ingestion
    try:
        from app.ingestion.watcher import start_watcher, stop_watcher

        start_watcher(settings)
    except Exception as e:
        log.warning("watcher_start_failed", error=str(e))
    yield
    log = get_logger("shutdown")
    try:
        from app.ingestion.watcher import stop_watcher

        stop_watcher()
    except Exception:
        pass
    log.info("switchscope_stopping")


def _static_dir() -> Path | None:
    """Locate built frontend static files (../frontend/dist from backend/app)."""
    candidate = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if (candidate / "index.html").exists():
        return candidate
    # Packaged app layout: backend lives inside resources/backend/app, frontend statics next to it
    packaged = Path(__file__).resolve().parents[3] / "frontend" / "dist"
    if (packaged / "index.html").exists():
        return packaged
    return None


def create_app() -> FastAPI:
    settings = load_settings()

    app = FastAPI(
        title="SwitchScope",
        description="RAG + MCP Engineering Copilot for MV Switchgear",
        version="0.1.0",
        lifespan=lifespan,
    )

    # CORS: desktop app may be served from the static server at :8000, the Vite
    # dev server at :5173, or a packaged app origin. Use a permissive local-only
    # policy. Credentials are not used for auth, so allow_credentials stays False.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(RequestIdMiddleware)

    from app.api.health import router as health_router
    from app.api.settings_api import router as settings_router
    from app.api.projects import router as projects_router

    app.include_router(health_router, tags=["health"])
    app.include_router(settings_router)
    app.include_router(projects_router)

    # Phase 4+: mount chat, documents, sync, jobs, conversations, MCP
    import importlib

    _log = get_logger("router_load")
    for module_name, attr in [
        ("app.api.chat", "router"),
        ("app.api.documents", "router"),
        ("app.api.sync", "router"),
        ("app.api.jobs", "router"),
        ("app.api.conversations", "router"),
    ]:
        try:
            mod = importlib.import_module(module_name)
            app.include_router(getattr(mod, attr))
        except ModuleNotFoundError as e:
            _log.warning("router_missing_dep", module=module_name, error=str(e))
        except Exception as e:
            _log.exception("router_load_failed", module=module_name, error=str(e))

    # Mount MCP HTTP transport at /mcp if available
    try:
        from app.mcp.http_mount import mount_mcp

        mount_mcp(app)
    except Exception:
        pass

    # Serve built frontend static files for desktop app mode
    static_dir = _static_dir()
    if static_dir:
        app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="static")

    return app


app = create_app()
