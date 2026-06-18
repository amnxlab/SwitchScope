"""Embedder with sqlite-backed cache.

Primary: OpenAI text-embedding-3-small
Fallback: sentence-transformers/all-MiniLM-L6-v2 (when offline_mode=True)

Cache: sqlite {content_hash, provider, model, embedding (blob pickle)}.
Lookup happens before any API call. Batch embedding with rate-limit retry.
"""
from __future__ import annotations

import pickle
import sqlite3
import threading
import time
from pathlib import Path
from typing import Optional

from app.config import Settings
from app.observability.logging import get_logger


class EmbeddingCache:
    def __init__(self, cache_path: str) -> None:
        self._path = Path(cache_path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._path)

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS embeddings (
                    content_hash TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    embedding BLOB NOT NULL,
                    PRIMARY KEY (content_hash, provider, model)
                )"""
            )

    def get(self, content_hash: str, provider: str, model: str) -> Optional[list[float]]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT embedding FROM embeddings WHERE content_hash=? AND provider=? AND model=?",
                (content_hash, provider, model),
            ).fetchone()
        if row is None:
            return None
        return pickle.loads(row[0])

    def put(self, content_hash: str, provider: str, model: str, embedding: list[float]) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO embeddings (content_hash, provider, model, embedding) "
                "VALUES (?, ?, ?, ?)",
                (content_hash, provider, model, pickle.dumps(embedding, protocol=pickle.HIGHEST_PROTOCOL)),
            )


class Embedder:
    """Embeds text via OpenAI (online) or sentence-transformers (offline)."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._log = get_logger("embedder")
        self._cache = EmbeddingCache(settings.embedding.cache_path)
        self._provider = settings.embedding.provider
        self._model = settings.embedding.model
        self._local_model = None  # lazy

    @property
    def provider(self) -> str:
        return self._provider

    @property
    def model(self) -> str:
        return self._model

    def _embed_openai(self, texts: list[str]) -> list[list[float]]:
        from openai import OpenAI, RateLimitError, APIError

        client = OpenAI(api_key=self._settings.llm.openai.api_key)
        out: list[list[float]] = []
        # OpenAI supports batches up to 2048 inputs; chunk to 256 for safety
        batch_size = 256
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            for attempt in range(3):
                try:
                    res = client.embeddings.create(model=self._model, input=batch)
                    out.extend([d.embedding for d in res.data])
                    break
                except RateLimitError:
                    if attempt == 2:
                        raise
                    time.sleep(2 ** attempt + (attempt * 0.5))
                except APIError as e:
                    if attempt == 2:
                        raise
                    self._log.warning("openai_embed_retry", error=str(e), attempt=attempt)
                    time.sleep(2 ** attempt)
        return out

    def _embed_local(self, texts: list[str]) -> list[list[float]]:
        if self._local_model is None:
            from sentence_transformers import SentenceTransformer

            self._local_model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
        return self._local_model.encode(texts, show_progress_bar=False).tolist()

    def embed(self, texts: list[str], content_hashes: Optional[list[str]] = None) -> list[list[float]]:
        """Embed a list of texts, using cache when content_hashes provided."""
        if not texts:
            return []
        if content_hashes is None:
            content_hashes = [""] * len(texts)

        results: list[Optional[list[float]]] = [None] * len(texts)
        to_compute_idx: list[int] = []
        to_compute_texts: list[str] = []

        for i, (txt, h) in enumerate(zip(texts, content_hashes)):
            if h:
                cached = self._cache.get(h, self._provider, self._model)
                if cached is not None:
                    results[i] = cached
                    continue
            to_compute_idx.append(i)
            to_compute_texts.append(txt)

        if to_compute_texts:
            use_openai = (
                self._provider == "openai"
                and not self._settings.offline_mode
                and bool(self._settings.llm.openai.api_key)
            )
            if use_openai:
                try:
                    new_embeddings = self._embed_openai(to_compute_texts)
                    eff_provider = self._provider
                    eff_model = self._model
                except Exception as e:
                    self._log.warning(
                        "openai_embed_failed_fallback_local", error=str(e)
                    )
                    new_embeddings = self._embed_local(to_compute_texts)
                    eff_provider = "local"
                    eff_model = "all-MiniLM-L6-v2"
            else:
                if self._provider == "openai" and not self._settings.llm.openai.api_key:
                    self._log.info("embedder_no_openai_key_using_local")
                new_embeddings = self._embed_local(to_compute_texts)
                eff_provider = "local"
                eff_model = "all-MiniLM-L6-v2"
            for idx, emb, txt in zip(to_compute_idx, new_embeddings, to_compute_texts):
                results[idx] = emb
                h = content_hashes[idx]
                if h:
                    self._cache.put(h, eff_provider, eff_model, emb)

        return [r for r in results if r is not None]


_embedder: Optional[Embedder] = None


def get_embedder(settings: Optional[Settings] = None) -> Embedder:
    global _embedder
    if _embedder is None:
        from app.config import load_settings

        _embedder = Embedder(settings or load_settings())
    return _embedder
