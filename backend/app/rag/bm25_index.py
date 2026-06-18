"""Per-collection BM25 index for exact-match / keyword search.

Engineering docs need exact match for part numbers, ratings, standards
(IEC 62271, 12kV, etc.); pure vector search frequently misses these.

Rebuilt on ingestion; persisted to disk (pickle) so restart is fast.
Tokenized on whitespace + simple engineering tokens (keeps "12kV", "40kA"
intact rather than splitting on the digit/letter boundary).
"""
from __future__ import annotations

import pickle
import re
from pathlib import Path
from typing import Any, Optional

from app.config import Settings
from app.observability.logging import get_logger


_TOKEN = re.compile(r"[A-Za-z0-9]+[A-Za-z0-9\-/\.]*")


def tokenize(text: str) -> list[str]:
    """Engineering-friendly tokenizer.

    Splits on whitespace but keeps alnum runs with internal -/. (e.g. '12kV',
    'IEC-62271', '3.5/12'). Lowercases for matching.
    """
    return [t.lower() for t in _TOKEN.findall(text)]


class BM25Index:
    def __init__(self, settings: Settings, collection: str) -> None:
        self._settings = settings
        self._collection = collection
        self._log = get_logger("bm25")
        self._cache_dir = Path(settings.embedding.cache_path).parent / "bm25"
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._cache_file = self._cache_dir / f"{collection}.pkl"
        self._ids: list[str] = []
        self._texts: list[str] = []
        self._metadatas: list[dict[str, Any]] = []
        self._bm25 = None
        self._load()

    def _load(self) -> None:
        if self._cache_file.exists():
            try:
                with self._cache_file.open("rb") as f:
                    data = pickle.load(f)
                self._ids = data["ids"]
                self._texts = data["texts"]
                self._metadatas = data["metadatas"]
                self._rebuild_in_memory()
            except Exception as e:
                self._log.warning("bm25_load_failed", collection=self._collection, error=str(e))

    def _rebuild_in_memory(self) -> None:
        if not self._texts:
            self._bm25 = None
            return
        from rank_bm25 import BM25Okapi

        tokenized = [tokenize(t) for t in self._texts]
        self._bm25 = BM25Okapi(tokenized)

    def rebuild(self, chunks: list[dict[str, Any]]) -> None:
        """Replace the index with the given chunks (each {id, text, metadata})."""
        self._ids = [c["id"] for c in chunks]
        self._texts = [c["text"] for c in chunks]
        self._metadatas = [c.get("metadata", {}) for c in chunks]
        self._rebuild_in_memory()
        with self._cache_file.open("wb") as f:
            pickle.dump(
                {"ids": self._ids, "texts": self._texts, "metadatas": self._metadatas},
                f,
                protocol=pickle.HIGHEST_PROTOCOL,
            )
        self._log.info("bm25_rebuilt", collection=self._collection, docs=len(self._ids))

    def query(self, query: str, k: int = 20) -> list[dict[str, Any]]:
        if self._bm25 is None or not self._ids:
            return []
        scores = self._bm25.get_scores(tokenize(query))
        ranked = sorted(
            enumerate(scores), key=lambda x: x[1], reverse=True
        )[:k]
        out: list[dict[str, Any]] = []
        for idx, score in ranked:
            if score <= 0:
                continue
            out.append(
                {
                    "id": self._ids[idx],
                    "text": self._texts[idx],
                    "metadata": self._metadatas[idx],
                    "bm25_score": float(score),
                }
            )
        return out

    @property
    def size(self) -> int:
        return len(self._ids)


def rebuild_all(settings: Optional[Settings] = None) -> None:
    """Rebuild every collection's BM25 index from ChromaDB contents."""
    from app.rag.vector_store import VectorStore

    settings = settings or _load_settings()
    vs = VectorStore(settings)
    for dt in settings.doc_types:
        chunks = vs.all_chunks(dt)
        BM25Index(settings, dt).rebuild(chunks)


def _load_settings():
    from app.config import load_settings

    return load_settings()
