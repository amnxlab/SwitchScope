"""Job status endpoints."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.config import load_settings
from app.jobs.store import get_job_store
from app.schemas import JobStatus

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


@router.get("/{job_id}", response_model=JobStatus)
def get_job(job_id: str):
    settings = load_settings()
    job = get_job_store(settings).get(job_id)
    if not job:
        raise HTTPException(404, "job not found")
    return job


@router.get("", response_model=list[JobStatus])
def list_jobs(limit: int = 20):
    settings = load_settings()
    return get_job_store(settings).list_recent(limit=limit)
