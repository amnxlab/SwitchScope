"""Sync endpoint: triggers ingestion for all 5 configured folders."""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks

from app.config import load_settings
from app.jobs.store import get_job_store
from app.schemas import JobResponse, SyncRequest

router = APIRouter(prefix="/api", tags=["sync"])


@router.post("/sync", response_model=JobResponse)
async def sync(req: SyncRequest, background: BackgroundTasks):
    """Trigger ingestion for all configured data folders as one job."""
    from app.ingestion.pipeline import sync_all

    settings = load_settings()
    project = req.project or settings.project
    job_store = get_job_store(settings)
    job = job_store.create("sync", total=len(settings.doc_types))

    # Override default folder paths to project-specific folders.
    # Keep the legacy root folders for the default project.
    from app.config import DataPaths
    from pathlib import Path

    if project == "default":
        sync_settings = settings
    else:
        project_root = Path(settings.path_for(settings.doc_types[0])).parent / project
        data_paths = DataPaths(
            **{dt: str(project_root / dt) for dt in settings.doc_types}
        )
        sync_settings = settings.model_copy(update={"data_paths": data_paths, "project": project})

    def _run() -> None:
        sync_all(
            project=project,
            settings=sync_settings,
            job_store=job_store,
            job_id=job.id,
        )

    background.add_task(_run)
    return JobResponse(job_id=job.id)
