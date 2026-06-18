"""Ingestion pipeline: orchestrates extract -> chunk -> upsert, with idempotency
and deleted-file cleanup. Reports progress to the job store.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from app.config import Settings, load_settings
from app.ingestion.chunker import chunk_pages
from app.ingestion.extractors import get_extractor, supported_extensions
from app.jobs.store import JobStore
from app.observability.logging import get_logger
from app.rag.bm25_index import BM25Index
from app.rag.vector_store import VectorStore
from app.schemas import ExtractedPage, IngestionReport


SUPPORTED_EXT = {f".{e}" for e in supported_extensions()}

# Markdown sidecars generated from PDF/DOCX/etc. should not be re-ingested.
_MD_SIDECAR_SUFFIX = ".extracted.md"


def _discover_files(folder: Path) -> list[Path]:
    if not folder.exists():
        return []
    return sorted(
        p for p in folder.rglob("*")
        if p.is_file()
        and p.suffix.lower() in SUPPORTED_EXT
        and not p.name.endswith(_MD_SIDECAR_SUFFIX)
    )


def _write_markdown(file_path: Path, pages: list[ExtractedPage]) -> Path:
    """Write extracted text as a Markdown sidecar next to the original.

    The sidecar is named `{stem}.extracted.md` so it is easy to find and is
    excluded from re-ingestion. This gives users and LLMs clean access to the
    full text content without needing to open PDFs, Word docs, or Excel sheets.
    """
    md_path = file_path.parent / (file_path.stem + _MD_SIDECAR_SUFFIX)
    lines: list[str] = [f"# {file_path.name}\n", f"*Source: {file_path}*\n"]
    for p in pages:
        if getattr(p, "section", ""):
            lines.append(f"\n## {p.section}\n")
        if getattr(p, "page_number", None):
            lines.append(f"*Page {p.page_number}*\n")
        lines.append(getattr(p, "text", "") or "")
        lines.append("\n---\n")
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return md_path


def _ingest_one_file(
    file_path: Path,
    doc_type: str,
    project: str,
    vs: VectorStore,
    settings: Settings,
) -> tuple[int, bool, Optional[str]]:
    """Returns (chunks_created, skipped, error_message)."""
    from app.ingestion.extractors.drawing_extractor import DrawingExtractor

    log = get_logger("ingest.file")
    extractor = get_extractor(file_path)
    if extractor is None:
        return 0, False, f"no extractor for {file_path.suffix}"
    try:
        pages = extractor.extract(file_path, doc_type, project)
    except Exception as e:
        log.warning("extract_failed", file=file_path.name, error=str(e))
        return 0, False, f"extract error: {e}"

    # Write a Markdown sidecar for text-heavy documents so LLMs/users can read them easily.
    if pages and not isinstance(extractor, DrawingExtractor):
        try:
            _write_markdown(file_path, pages)
        except Exception as e:
            log.warning("markdown_sidecar_failed", file=file_path.name, error=str(e))

    if not pages:
        return 0, True, None  # nothing to index

    chunks = chunk_pages(pages, settings)
    if not chunks:
        return 0, True, None

    # Idempotency: skip if every chunk hash is already present for this file/project
    existing = vs.list_hashes_for_file(doc_type, file_path.name, project=project)
    new_chunks = [c for c in chunks if c.content_hash not in existing]
    if not new_chunks and existing:
        return 0, True, None

    # Replace this file's chunks atomically: delete-then-upsert (scoped to project)
    vs.delete_by_file(doc_type, file_path.name, project=project)
    vs.upsert_chunks(new_chunks, doc_type)
    # Rebuild BM25 index for this collection/project so new chunk is searchable
    BM25Index(settings, doc_type).rebuild(vs.all_chunks(doc_type, project=project))
    return len(new_chunks), False, None


def _cleanup_orphans(
    doc_type: str,
    folder: Path,
    project: str,
    vs: VectorStore,
    settings: Settings,
) -> int:
    """Delete chunks whose source_file no longer exists on disk for this project."""
    on_disk = {p.name for p in _discover_files(folder)}
    indexed = vs.list_files(doc_type, project=project)
    orphans = [f for f in indexed if f not in on_disk]
    for f in orphans:
        vs.delete_by_file(doc_type, f, project=project)
    if orphans:
        BM25Index(settings, doc_type).rebuild(vs.all_chunks(doc_type, project=project))
    return len(orphans)


def ingest_file(
    file_path: Path | str,
    doc_type: str,
    project: Optional[str] = None,
    settings: Optional[Settings] = None,
) -> IngestionReport:
    settings = settings or load_settings()
    vs = VectorStore(settings)
    file_path = Path(file_path)
    project = project or settings.project
    created, skipped, err = _ingest_one_file(file_path, doc_type, project, vs, settings)
    # _ingest_one_file already rebuilds BM25 when chunks are created; only rebuild here
    # if nothing changed but we want to ensure the index exists.
    if skipped and not err:
        BM25Index(settings, doc_type).rebuild(vs.all_chunks(doc_type, project=project))
    report = IngestionReport(
        files_processed=1 if not skipped else 0,
        chunks_created=created,
        files_skipped=1 if skipped else 0,
        errors=[err] if err else [],
    )
    return report


def ingest_folder(
    doc_type: str,
    folder_path: Optional[str] = None,
    project: Optional[str] = None,
    settings: Optional[Settings] = None,
    job_store: Optional[JobStore] = None,
    job_id: Optional[str] = None,
) -> IngestionReport:
    settings = settings or load_settings()
    vs = VectorStore(settings)
    project = project or settings.project
    folder = Path(folder_path or settings.path_for(doc_type))

    files = _discover_files(folder)
    total = len(files)
    if job_store and job_id:
        job_store.update(job_id, status="running", total=total, progress=0)

    log = get_logger("ingest.folder")
    log.info("ingest_folder_start", doc_type=doc_type, folder=str(folder), files=total)

    report = IngestionReport()
    for i, fp in enumerate(files, start=1):
        created, skipped, err = _ingest_one_file(fp, doc_type, project, vs, settings)
        report.chunks_created += created
        if skipped:
            report.files_skipped += 1
        else:
            report.files_processed += 1
        if err:
            report.errors.append(f"{fp.name}: {err}")
        if job_store and job_id:
            job_store.update(job_id, progress=i)

    deleted = _cleanup_orphans(doc_type, folder, project, vs, settings)
    report.files_deleted = deleted

    if job_store and job_id:
        job_store.update(
            job_id,
            status="done" if not report.errors else "done",
            result=report.model_dump(),
            finished=True,
        )
    log.info(
        "ingest_folder_done",
        doc_type=doc_type,
        processed=report.files_processed,
        chunks=report.chunks_created,
        skipped=report.files_skipped,
        deleted=report.files_deleted,
        errors=len(report.errors),
    )
    return report


def sync_all(
    project: Optional[str] = None,
    settings: Optional[Settings] = None,
    job_store: Optional[JobStore] = None,
    job_id: Optional[str] = None,
) -> dict[str, IngestionReport]:
    settings = settings or load_settings()
    project = project or settings.project
    results: dict[str, IngestionReport] = {}
    total = len(settings.doc_types)
    if job_store and job_id:
        job_store.update(job_id, status="running", total=total, progress=0)
    for i, dt in enumerate(settings.doc_types, start=1):
        results[dt] = ingest_folder(dt, project=project, settings=settings)
        if job_store and job_id:
            job_store.update(job_id, progress=i)
    if job_store and job_id:
        agg = {
            dt: r.model_dump() for dt, r in results.items()
        }
        job_store.update(job_id, status="done", result={"collections": agg}, finished=True)
    return results
