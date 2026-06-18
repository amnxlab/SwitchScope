"""File watcher for `data/*` folders.

On create/modify -> enqueue ingest_file job; on delete -> delete chunks for that file.
Debounced 2s to coalesce editor save storms.
"""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Optional

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from app.config import Settings
from app.ingestion.extractors.base import supported_extensions
from app.ingestion.pipeline import ingest_file
from app.jobs.store import JobStore, get_job_store
from app.observability.logging import get_logger
from app.rag.vector_store import VectorStore


_SUPPORTED_EXT = {f".{e}" for e in supported_extensions()}


class _DebouncedHandler(FileSystemEventHandler):
    def __init__(
        self,
        doc_type: str,
        project: str,
        settings: Settings,
        job_store: JobStore,
        debounce_seconds: float = 2.0,
    ) -> None:
        self.doc_type = doc_type
        self.project = project
        self.settings = settings
        self.job_store = job_store
        self.debounce = debounce_seconds
        self._pending: dict[str, float] = {}
        self._lock = threading.Lock()
        self._stop = False
        self._worker = threading.Thread(target=self._drain, daemon=True)
        self._worker.start()
        self._log = get_logger("watcher")

    def _enqueue(self, path: str) -> None:
        with self._lock:
            self._pending[path] = time.time() + self.debounce

    def on_created(self, event) -> None:
        if not event.is_directory:
            self._enqueue(event.src_path)

    def on_modified(self, event) -> None:
        if not event.is_directory:
            self._enqueue(event.src_path)

    def on_deleted(self, event) -> None:
        if event.is_directory:
            return
        p = Path(event.src_path)
        if p.suffix.lower() not in _SUPPORTED_EXT:
            return
        try:
            VectorStore(self.settings).delete_by_file(self.doc_type, p.name)
            self._log.info("watcher_delete", doc_type=self.doc_type, file=p.name)
        except Exception as e:
            self._log.warning("watcher_delete_failed", file=p.name, error=str(e))

    def _drain(self) -> None:
        while not self._stop:
            now = time.time()
            ready: list[str] = []
            with self._lock:
                for path, due in list(self._pending.items()):
                    if now >= due:
                        ready.append(path)
                        del self._pending[path]
            for path in ready:
                self._process(path)
            time.sleep(0.5)

    def _process(self, path: str) -> None:
        p = Path(path)
        if not p.exists() or p.suffix.lower() not in _SUPPORTED_EXT:
            return
        self._log.info("watcher_ingest", doc_type=self.doc_type, file=p.name)
        try:
            ingest_file(p, self.doc_type, self.project, settings=self.settings)
        except Exception as e:
            self._log.warning("watcher_ingest_failed", file=p.name, error=str(e))

    def stop(self) -> None:
        self._stop = True


class WatcherManager:
    """Manages watchdog observers for each configured data folder."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        from app.config import load_settings

        self.settings = settings or load_settings()
        self._observers: list[Observer] = []
        self._handlers: list[_DebouncedHandler] = []
        self._log = get_logger("watcher.manager")

    def start(self) -> None:
        if not self.settings.watch_data_folders:
            self._log.info("watcher_disabled_by_config")
            return
        job_store = get_job_store(self.settings)
        for dt in self.settings.doc_types:
            folder = Path(self.settings.path_for(dt))
            folder.mkdir(parents=True, exist_ok=True)
            handler = _DebouncedHandler(dt, self.settings.project, self.settings, job_store)
            obs = Observer()
            obs.schedule(handler, str(folder), recursive=True)
            obs.start()
            self._observers.append(obs)
            self._handlers.append(handler)
            self._log.info("watcher_started", doc_type=dt, folder=str(folder))

    def stop(self) -> None:
        for h in self._handlers:
            h.stop()
        for o in self._observers:
            o.stop()
            o.join(timeout=3)
        self._observers.clear()
        self._handlers.clear()


_watcher: Optional[WatcherManager] = None


def start_watcher(settings: Optional[Settings] = None) -> WatcherManager:
    global _watcher
    if _watcher is None:
        _watcher = WatcherManager(settings)
        _watcher.start()
    return _watcher


def stop_watcher() -> None:
    global _watcher
    if _watcher is not None:
        _watcher.stop()
        _watcher = None
