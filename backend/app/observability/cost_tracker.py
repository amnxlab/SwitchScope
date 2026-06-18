"""Cost tracking per provider.

Lightweight, in-memory + sqlite-backed. Exposed via /api/health.
"""
from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Optional

from app.config import Settings


_PROVIDER_PRICING = {
    "openai": {"gpt-4o": (0.0025, 0.010), "gpt-4o-mini": (0.00015, 0.0006)},
    "claude": {
        "claude-3-7-sonnet-latest": (0.003, 0.015),
        "claude-3-5-haiku-latest": (0.0008, 0.004),
    },
    "gemini": {"gemini-2.0-flash": (0.0001, 0.0004), "gemini-1.5-pro": (0.00125, 0.005)},
    "opencode": {"opencode-go/glm-5.2": (0.001, 0.003)},
}


class CostTracker:
    def __init__(self, settings: Settings):
        self._settings = settings
        self._lock = threading.Lock()
        self._cache_path = Path(settings.embedding.cache_path).parent / "costs.db"
        self._cache_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS costs (
                    provider TEXT,
                    model TEXT,
                    input_tokens INTEGER,
                    output_tokens INTEGER,
                    cost_usd REAL,
                    ts TEXT DEFAULT (datetime('now'))
                )"""
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._cache_path)

    def record(
        self, provider: str, model: str, input_tokens: int, output_tokens: int
    ) -> float:
        pricing = _PROVIDER_PRICING.get(provider, {}).get(model, (0.0, 0.0))
        cost = (input_tokens / 1000.0) * pricing[0] + (output_tokens / 1000.0) * pricing[1]
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO costs (provider, model, input_tokens, output_tokens, cost_usd) "
                "VALUES (?, ?, ?, ?, ?)",
                (provider, model, input_tokens, output_tokens, cost),
            )
        return cost

    def total(self) -> dict[str, dict[str, float]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT provider, model, SUM(input_tokens), SUM(output_tokens), SUM(cost_usd) "
                "FROM costs GROUP BY provider, model"
            ).fetchall()
        out: dict[str, dict[str, float]] = {}
        for provider, model, it, ot, cost in rows:
            out.setdefault(provider, {})[model] = {
                "input_tokens": it or 0,
                "output_tokens": ot or 0,
                "cost_usd": cost or 0.0,
            }
        return out


_tracker: Optional[CostTracker] = None


def get_tracker(settings: Optional[Settings] = None) -> CostTracker:
    global _tracker
    if _tracker is None:
        from app.config import load_settings

        _tracker = CostTracker(settings or load_settings())
    return _tracker
