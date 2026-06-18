"""Cross-encoder reranker.

Takes vector+BM25 merged top-20 -> reranks -> returns top-k.

Primary model: bce-reranker-base_v1
Fallback (lighter): ms-marco-MiniLM-L-6-v2

The model is loaded lazily and cached across calls. If neither model is
available (e.g., no network on first run), we fall back to a no-op reranker
that preserves incoming order — retrieval still works, just less precise.
"""
from __future__ import annotations

from typing import Optional

from app.config import Settings
from app.observability.logging import get_logger


class Reranker:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._log = get_logger("reranker")
        self._model = None
        self._model_name = settings.reranker.model

    def _load(self) -> None:
        if self._model is not None:
            return
        from sentence_transformers import CrossEncoder

        candidates = [self._model_name, "cross-encoder/ms-marco-MiniLM-L-6-v2"]
        last_err: Optional[Exception] = None
        for name in candidates:
            try:
                self._model = CrossEncoder(name)
                self._model_name = name
                self._log.info("reranker_loaded", model=name)
                return
            except Exception as e:
                last_err = e
                self._log.warning("reranker_load_failed", model=name, error=str(e))
        self._log.warning("reranker_no_model_available", error=str(last_err))

    def rerank(self, query: str, candidates: list[dict], top_k: int = 5) -> list[dict]:
        """Re-score candidates and return top_k sorted by relevance.

        Each candidate is a dict with at least a 'text' key. The returned
        dicts have 'relevance_score' updated to the reranker score.
        """
        if not candidates:
            return []
        if self._model is None:
            self._load()
        if self._model is None:
            # No-op fallback: keep incoming order, cap to top_k
            for c in candidates:
                c.setdefault("relevance_score", c.get("bm25_score", 1.0))
            return candidates[:top_k]

        pairs = [(query, c["text"]) for c in candidates]
        scores = self._model.predict(pairs)
        for c, s in zip(candidates, scores):
            c["relevance_score"] = float(s)
        ranked = sorted(candidates, key=lambda x: x["relevance_score"], reverse=True)
        return ranked[:top_k]


_reranker: Optional[Reranker] = None


def get_reranker(settings: Optional[Settings] = None) -> Reranker:
    global _reranker
    if _reranker is None:
        from app.config import load_settings

        _reranker = Reranker(settings or load_settings())
    return _reranker
