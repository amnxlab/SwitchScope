"""Hybrid retriever: vector + BM25 -> dedupe -> cross-encoder reranker -> top-k.

Pipeline:
  1. Vector search via ChromaDB (top candidate_k)
  2. BM25 search (top candidate_k)
  3. Union by chunk id, dedupe
  4. Cross-encoder reranker -> top_k
  5. Return RetrievedChunk objects with parent_text for LLM context

Supports metadata filters: {file_name, section, project}.
"""
from __future__ import annotations

from typing import Optional

from app.config import Settings, load_settings
from app.observability.logging import get_logger
from app.rag.bm25_index import BM25Index
from app.rag.reranker import Reranker, get_reranker
from app.rag.vector_store import VectorStore
from app.schemas import RetrievedChunk


def _build_where(filters: Optional[dict]) -> Optional[dict]:
    if not filters:
        return None
    where: dict = {}
    for k in ("file_name", "section", "project"):
        v = filters.get(k)
        if v:
            where[k] = v
    return where or None


def _meta_to_chunk(meta: dict, text: str, score: float, source: str) -> RetrievedChunk:
    return RetrievedChunk(
        text=text,
        parent_text=meta.get("parent_text", "") or "",
        file_name=meta.get("file_name", ""),
        doc_type=meta.get("doc_type", ""),
        page_number=int(meta.get("page_number", 1) or 1),
        section=meta.get("section", ""),
        project=meta.get("project", "default"),
        relevance_score=score,
        source_score=source,
    )


class Retriever:
    def __init__(
        self,
        settings: Optional[Settings] = None,
        vector_store: Optional[VectorStore] = None,
        reranker: Optional[Reranker] = None,
    ) -> None:
        self._settings = settings or load_settings()
        self._vs = vector_store or VectorStore(self._settings)
        self._reranker = reranker or get_reranker(self._settings)
        self._log = get_logger("retriever")
        self._bm25_cache: dict[str, BM25Index] = {}

    def _bm25(self, collection: str) -> BM25Index:
        if collection not in self._bm25_cache:
            self._bm25_cache[collection] = BM25Index(self._settings, collection)
        return self._bm25_cache[collection]

    def retrieve(
        self,
        collection: str,
        query: str,
        n_results: int = 5,
        filters: Optional[dict] = None,
        use_reranker: bool = True,
    ) -> list[RetrievedChunk]:
        candidate_k = self._settings.retrieval_candidate_k
        where = _build_where(filters)

        # 1. Vector search
        vec_hits = self._vs.query(collection, query, n_results=candidate_k, where=where)
        self._log.debug("retriever_vector", collection=collection, hits=len(vec_hits))

        # 2. BM25 search
        bm25 = self._bm25(collection)
        bm25_hits = bm25.query(query, k=candidate_k)
        # Apply filters post-hoc on BM25 (it doesn't support where clauses)
        if where:
            bm25_hits = [
                h for h in bm25_hits
                if all(h.get("metadata", {}).get(k) == v for k, v in where.items())
            ]
        self._log.debug("retriever_bm25", collection=collection, hits=len(bm25_hits))

        # 3. Union + dedupe by chunk id
        merged: dict[str, dict] = {}
        for h in vec_hits:
            cid = h.get("metadata", {}).get("content_hash", h.get("text", ""))[:32]
            merged[cid] = {
                "text": h["text"],
                "metadata": h["metadata"],
                "vector_distance": h.get("distance", 1.0),
                "bm25_score": 0.0,
                "source": "vector",
            }
        for h in bm25_hits:
            cid = h.get("metadata", {}).get("content_hash", h.get("text", ""))[:32]
            if cid in merged:
                merged[cid]["bm25_score"] = h.get("bm25_score", 0.0)
                merged[cid]["source"] = "both"
            else:
                merged[cid] = {
                    "text": h["text"],
                    "metadata": h.get("metadata", {}),
                    "vector_distance": 1.0,
                    "bm25_score": h.get("bm25_score", 0.0),
                    "source": "bm25",
                }

        candidates = list(merged.values())
        if not candidates:
            return []

        # 4. Rerank
        if use_reranker and len(candidates) > 1:
            ranked = self._reranker.rerank(query, candidates, top_k=n_results)
        else:
            # Fallback: blend vector distance (1 - dist) and bm25 score
            for c in candidates:
                c["relevance_score"] = max(
                    1.0 - c.get("vector_distance", 1.0),
                    min(c.get("bm25_score", 0.0) / 10.0, 1.0),
                )
            ranked = sorted(candidates, key=lambda x: x["relevance_score"], reverse=True)
            ranked = ranked[:n_results]

        # 5. Build RetrievedChunk
        return [
            _meta_to_chunk(c["metadata"], c["text"], c.get("relevance_score", 0.0), c["source"])
            for c in ranked
        ]


_retriever: Optional[Retriever] = None


def get_retriever(settings: Optional[Settings] = None) -> Retriever:
    global _retriever
    if _retriever is None:
        _retriever = Retriever(settings)
    return _retriever
