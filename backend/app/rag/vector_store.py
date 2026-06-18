"""ChromaDB vector store: per-doc-type persistent collections.

Unified metadata schema across all collections:
  {file_name, doc_type, page_number, section, content_hash, project, chunk_index, parent_text}

Chunks are scoped by project through metadata filters (`where={"project": ...}`).
All read methods accept an optional `project` argument so that each project sees
only its own RAG unit.

Embeddings are pre-computed via our Embedder (cached) and passed to ChromaDB so the
collection is created without an embedding function — keeps the index consistent
across OpenAI / local modes and lets the sqlite cache save API cost.
"""
from __future__ import annotations

from typing import Any, Iterable, Optional

from app.config import Settings
from app.observability.logging import get_logger
from app.rag.embedder import Embedder, get_embedder
from app.schemas import Chunk


class VectorStore:
    def __init__(
        self,
        settings: Settings,
        embedder: Optional[Embedder] = None,
    ) -> None:
        import chromadb
        from chromadb.utils.embedding_functions import (
            SentenceTransformerEmbeddingFunction,
        )

        self._settings = settings
        self._log = get_logger("vector_store")
        self._client = chromadb.PersistentClient(path=settings.chromadb_path)
        self._embedder = embedder or get_embedder(settings)
        # Fallback embedding function for metadata-only collections (drawings)
        # used when we have no text to embed. Same model family as our embedder
        # so distances remain roughly comparable.
        self._fallback_ef = SentenceTransformerEmbeddingFunction(
            model_name="sentence-transformers/all-MiniLM-L6-v2"
        )

    def _collection(self, name: str):
        # Create without an embedding function: we always pass pre-computed embeddings.
        return self._client.get_or_create_collection(
            name=name,
            metadata={"hnsw:space": "cosine"},
            embedding_function=None,
        )

    def _project_filter(self, project: Optional[str]) -> Optional[dict]:
        return {"project": project} if project else None

    @staticmethod
    def _where_clause(**conditions: Any) -> Optional[dict]:
        """Build a ChromaDB where clause supporting multiple conditions via $and.

        ChromaDB requires logical operators when more than one metadata filter
        is supplied. Single conditions are passed directly.
        """
        present = {k: v for k, v in conditions.items() if v is not None}
        if not present:
            return None
        if len(present) == 1:
            key, value = next(iter(present.items()))
            return {key: value}
        return {"$and": [{k: v} for k, v in present.items()]}

    def _embed(self, texts: list[str], hashes: list[str]) -> list[list[float]]:
        return self._embedder.embed(texts, content_hashes=hashes)

    # --- read ------------------------------------------------------------

    def count(self, name: str, project: Optional[str] = None) -> int:
        try:
            if not project:
                return self._collection(name).count()
            # ChromaDB count() has no where argument; use get + len(ids)
            res = self._collection(name).get(
                where=self._project_filter(project), include=[]
            )
            return len(res.get("ids") or [])
        except Exception:
            return 0

    def list_files(self, name: str, project: Optional[str] = None) -> list[str]:
        try:
            coll = self._collection(name)
            if coll.count() == 0:
                return []
            where = self._project_filter(project)
            res = coll.get(where=where, include=["metadatas"])
            files = {m.get("file_name") for m in (res.get("metadatas") or []) if m}
            return sorted(f for f in files if f)
        except Exception as e:
            self._log.warning("list_files_failed", collection=name, error=str(e))
            return []

    def list_hashes_for_file(
        self, name: str, file_name: str, project: Optional[str] = None
    ) -> set[str]:
        try:
            coll = self._collection(name)
            if coll.count() == 0:
                return set()
            where = self._where_clause(file_name=file_name, project=project)
            res = coll.get(where=where, include=["metadatas"])
            return {
                m.get("content_hash")
                for m in (res.get("metadatas") or [])
                if m and m.get("content_hash")
            }
        except Exception:
            return set()

    def file_chunk_count(
        self, name: str, file_name: str, project: Optional[str] = None
    ) -> int:
        try:
            where = self._where_clause(file_name=file_name, project=project)
            res = self._collection(name).get(where=where, include=[])
            return len(res.get("ids") or [])
        except Exception:
            return 0

    def get_documents_summary(
        self, doc_types: list[str], project: Optional[str] = None
    ) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}
        for dt in doc_types:
            try:
                coll = self._collection(dt)
                if coll.count() == 0:
                    out[dt] = []
                    continue
                where = self._project_filter(project)
                res = coll.get(where=where, include=["metadatas"])
                by_file: dict[str, dict] = {}
                for m in res.get("metadatas") or []:
                    if not m:
                        continue
                    fn = m.get("file_name", "?")
                    rec = by_file.setdefault(
                        fn,
                        {
                            "file_name": fn,
                            "chunk_count": 0,
                            "project": m.get("project", "default"),
                        },
                    )
                    rec["chunk_count"] += 1
                out[dt] = list(by_file.values())
            except Exception:
                out[dt] = []
        return out

    def query(
        self,
        name: str,
        query_text: str,
        n_results: int = 5,
        where: Optional[dict] = None,
        project: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        try:
            coll = self._collection(name)
            if coll.count() == 0:
                return []
            query_emb = self._embedder.embed([query_text])[0]
            kwargs: dict[str, Any] = {
                "query_embeddings": [query_emb],
                "n_results": min(n_results, coll.count()),
                "include": ["documents", "metadatas", "distances"],
            }
            merged_where = self._where_clause(
                **{k: v for k, v in (where or {}).items() if v is not None and k != "project"},
                project=project,
            )
            if merged_where:
                kwargs["where"] = merged_where
            res = coll.query(**kwargs)
            docs = (res.get("documents") or [[]])[0]
            metas = (res.get("metadatas") or [[]])[0]
            dists = (res.get("distances") or [[]])[0]
            return [
                {"text": d, "metadata": m, "distance": dist}
                for d, m, dist in zip(docs, metas, dists)
            ]
        except Exception as e:
            self._log.warning("query_failed", collection=name, error=str(e))
            return []

    def all_chunks(self, name: str, project: Optional[str] = None) -> list[dict[str, Any]]:
        """Return every chunk in a collection (used to build BM25 index)."""
        try:
            coll = self._collection(name)
            if coll.count() == 0:
                return []
            where = self._project_filter(project)
            res = coll.get(where=where, include=["documents", "metadatas"])
            docs = res.get("documents") or []
            metas = res.get("metadatas") or []
            ids = res.get("ids") or []
            return [
                {"id": i, "text": d, "metadata": m}
                for i, d, m in zip(ids, docs, metas)
            ]
        except Exception as e:
            self._log.warning("all_chunks_failed", collection=name, error=str(e))
            return []

    # --- write ------------------------------------------------------------

    def upsert_chunks(self, chunks: Iterable[Chunk], name: str) -> int:
        chunk_list = list(chunks)
        if not chunk_list:
            return 0
        coll = self._collection(name)
        ids = [
            f"{c.metadata.get('file_name','?')}_{c.metadata.get('chunk_index', i)}"
            for i, c in enumerate(chunk_list)
        ]
        documents = [c.text for c in chunk_list]
        metadatas = [
            {
                "file_name": c.metadata.get("file_name", ""),
                "doc_type": c.metadata.get("doc_type", name),
                "page_number": int(c.metadata.get("page_number", 1)),
                "section": c.metadata.get("section", ""),
                "content_hash": c.content_hash,
                "project": c.metadata.get("project", "default"),
                "chunk_index": int(c.metadata.get("chunk_index", 0)),
                "parent_text": c.parent_text[:4000],
            }
            for c in chunk_list
        ]
        embeddings = self._embed(documents, [c.content_hash for c in chunk_list])
        coll.upsert(ids=ids, documents=documents, metadatas=metadatas, embeddings=embeddings)
        return len(chunk_list)

    def delete_by_file(
        self, name: str, file_name: str, project: Optional[str] = None
    ) -> int:
        try:
            coll = self._collection(name)
            if coll.count() == 0:
                return 0
            where = self._where_clause(file_name=file_name, project=project)
            res = coll.get(where=where)
            ids = res.get("ids") or []
            if ids:
                coll.delete(ids=ids)
            return len(ids)
        except Exception as e:
            self._log.warning("delete_failed", collection=name, file=file_name, error=str(e))
            return 0
