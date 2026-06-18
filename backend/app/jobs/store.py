"""SQLite-backed job store for async ingestion / sync tasks.

Schema:
  jobs(id, type, status, progress, total, errors_json, started_at, finished_at, result_json)
"""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from app.config import Settings
from app.schemas import JobState, JobStatus, JobType


class JobStore:
    def __init__(self, settings: Settings) -> None:
        self._path = Path(settings.embedding.cache_path).parent / "jobs.db"
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    progress INTEGER DEFAULT 0,
                    total INTEGER DEFAULT 0,
                    errors_json TEXT DEFAULT '[]',
                    started_at TEXT,
                    finished_at TEXT,
                    result_json TEXT DEFAULT '{}'
                )"""
            )

    def create(self, job_type: JobType, total: int = 0) -> JobStatus:
        job = JobStatus(
            id=str(uuid.uuid4()),
            type=job_type,
            status="pending",
            total=total,
            started_at=datetime.utcnow(),
        )
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO jobs (id, type, status, progress, total, errors_json, "
                "started_at, finished_at, result_json) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    job.id,
                    job.type,
                    job.status,
                    job.progress,
                    job.total,
                    json.dumps(job.errors),
                    job.started_at.isoformat(),
                    None,
                    json.dumps(job.result),
                ),
            )
        return job

    def update(
        self,
        job_id: str,
        status: Optional[JobState] = None,
        progress: Optional[int] = None,
        total: Optional[int] = None,
        errors: Optional[list[str]] = None,
        result: Optional[dict] = None,
        finished: bool = False,
    ) -> Optional[JobStatus]:
        fields: list[str] = []
        params: list[object] = []
        if status is not None:
            fields.append("status = ?")
            params.append(status)
        if progress is not None:
            fields.append("progress = ?")
            params.append(progress)
        if total is not None:
            fields.append("total = ?")
            params.append(total)
        if errors is not None:
            fields.append("errors_json = ?")
            params.append(json.dumps(errors))
        if result is not None:
            fields.append("result_json = ?")
            params.append(json.dumps(result))
        if finished:
            fields.append("finished_at = ?")
            params.append(datetime.utcnow().isoformat())
        if not fields:
            return self.get(job_id)
        params.append(job_id)
        with self._lock, self._connect() as conn:
            conn.execute(f"UPDATE jobs SET {', '.join(fields)} WHERE id = ?", params)
        return self.get(job_id)

    def get(self, job_id: str) -> Optional[JobStatus]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            return None
        return self._row_to_status(row)

    def list_recent(self, limit: int = 20) -> list[JobStatus]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs ORDER BY started_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._row_to_status(r) for r in rows]

    @staticmethod
    def _row_to_status(row: sqlite3.Row) -> JobStatus:
        return JobStatus(
            id=row["id"],
            type=row["type"],
            status=row["status"],
            progress=row["progress"],
            total=row["total"],
            errors=json.loads(row["errors_json"] or "[]"),
            started_at=datetime.fromisoformat(row["started_at"]) if row["started_at"] else None,
            finished_at=datetime.fromisoformat(row["finished_at"]) if row["finished_at"] else None,
            result=json.loads(row["result_json"] or "{}"),
        )


_store: Optional[JobStore] = None


def get_job_store(settings: Optional[Settings] = None) -> JobStore:
    global _store
    if _store is None:
        from app.config import load_settings

        _store = JobStore(settings or load_settings())
    return _store
