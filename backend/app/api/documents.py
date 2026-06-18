"""Document management endpoints.

POST   /api/ingest    - ingest a folder (async job)
POST   /api/upload    - upload a single file (async job)
GET    /api/documents - list indexed files per collection
DELETE /api/documents/{file_name} - remove a file's chunks
"""
from __future__ import annotations

import asyncio
import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, UploadFile

from app.config import load_settings
from app.jobs.store import get_job_store
from app.observability.logging import get_logger
from app.rag.bm25_index import BM25Index
from app.rag.vector_store import VectorStore
from app.schemas import DocumentInfo, DocumentsListResponse, IngestRequest, JobResponse

router = APIRouter(prefix="/api", tags=["documents"])
log = get_logger("api.documents")


@router.post("/ingest", response_model=JobResponse)
async def ingest(req: IngestRequest, background: BackgroundTasks):
    """Trigger folder ingestion as a background job."""
    from app.ingestion.pipeline import ingest_folder

    settings = load_settings()
    if req.doc_type not in settings.doc_types:
        raise HTTPException(400, f"doc_type must be one of {settings.doc_types}")
    project = req.project or settings.project
    folder_path = req.folder_path
    if not folder_path:
        # Default to project-specific folder, but keep the legacy root for the
        # default project so existing data keeps working.
        if project == "default":
            folder_path = settings.path_for(req.doc_type)
        else:
            folder_path = str(Path(settings.path_for(req.doc_type)).parent / project / req.doc_type)
    job_store = get_job_store(settings)
    job = job_store.create("ingest_folder", total=0)

    def _run() -> None:
        ingest_folder(
            doc_type=req.doc_type,
            folder_path=folder_path,
            project=project,
            settings=settings,
            job_store=job_store,
            job_id=job.id,
        )

    background.add_task(_run)
    return JobResponse(job_id=job.id)


@router.post("/upload", response_model=JobResponse)
async def upload(
    background: BackgroundTasks,
    file: UploadFile = File(...),
    doc_type: str = Form(...),
    project: str | None = Form(None),
):
    """Upload a single file and ingest it (async job)."""
    from app.ingestion.pipeline import ingest_file

    settings = load_settings()
    if doc_type not in settings.doc_types:
        raise HTTPException(400, f"doc_type must be one of {settings.doc_types}")
    project = project or settings.project

    # Save to a project-specific folder under the configured data root.
    # Keep the legacy root folder for the default project.
    project = project or settings.project
    if project == "default":
        target_dir = Path(settings.path_for(doc_type))
    else:
        target_dir = Path(settings.path_for(doc_type)).parent / project / doc_type
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(file.filename or "upload.bin").name
    target_path = target_dir / safe_name
    with target_path.open("wb") as f:
        shutil.copyfileobj(file.file, f)

    job_store = get_job_store(settings)
    job = job_store.create("upload", total=1)

    def _run() -> None:
        try:
            report = ingest_file(target_path, doc_type, project=project, settings=settings)
            job_store.update(
                job.id,
                status="done",
                progress=1,
                total=1,
                result=report.model_dump(),
                finished=True,
            )
        except Exception as e:
            job_store.update(
                job.id,
                status="failed",
                errors=[str(e)],
                finished=True,
            )

    background.add_task(_run)
    return JobResponse(job_id=job.id)


@router.get("/documents", response_model=DocumentsListResponse)
def list_documents(project: str | None = None):
    """List indexed files per collection with chunk counts for a project."""
    settings = load_settings()
    project = project or settings.project
    vs = VectorStore(settings)
    summary = vs.get_documents_summary(settings.doc_types, project=project)
    out: dict[str, list[DocumentInfo]] = {}
    for dt, files in summary.items():
        out[dt] = [
            DocumentInfo(
                file_name=f["file_name"],
                doc_type=dt,
                chunk_count=f["chunk_count"],
                project=f.get("project", project),
            )
            for f in files
        ]
    return DocumentsListResponse(collections=out)


@router.delete("/documents/{file_name}")
def delete_document(file_name: str, doc_type: str | None = None, project: str | None = None):
    """Remove a file's chunks from all (or one) collection(s) within a project.

    Also removes the generated Markdown sidecar if one exists.
    """
    settings = load_settings()
    project = project or settings.project
    vs = VectorStore(settings)
    targets = [doc_type] if doc_type else settings.doc_types
    if doc_type and doc_type not in settings.doc_types:
        raise HTTPException(400, f"doc_type must be one of {settings.doc_types}")

    # Resolve the folder where the original file (and its sidecar) lives.
    if project == "default":
        folders = [Path(settings.path_for(dt)) for dt in targets]
    else:
        folders = [Path(settings.path_for(dt)).parent / project / dt for dt in targets]

    deleted = 0
    for dt, folder in zip(targets, folders):
        deleted += vs.delete_by_file(dt, file_name, project=project)
        BM25Index(settings, dt).rebuild(vs.all_chunks(dt, project=project))
        # Remove Markdown sidecar if present
        original_path = folder / file_name
        sidecar = original_path.parent / (original_path.stem + ".extracted.md")
        if sidecar.exists():
            try:
                sidecar.unlink()
            except Exception as e:
                log.warning("sidecar_delete_failed", path=str(sidecar), error=str(e))

    return {"file_name": file_name, "chunks_deleted": deleted}
