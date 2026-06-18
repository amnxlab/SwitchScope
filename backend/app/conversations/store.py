"""SQLite-backed conversation persistence.

Schema:
  conversations(id, title, project, created_at, updated_at)
  messages(id, conversation_id, role, content, sources_json, created_at)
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
from app.schemas import (
    Citation,
    ConversationDetail,
    ConversationMessage,
    ConversationSummary,
)


class ConversationStore:
    def __init__(self, settings: Settings) -> None:
        self._path = Path(settings.embedding.cache_path).parent / "conversations.db"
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
                """CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    project TEXT NOT NULL DEFAULT 'default',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    sources_json TEXT DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (conversation_id) REFERENCES conversations(id)
                )"""
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_messages_conv "
                "ON messages(conversation_id, created_at)"
            )

    def create(self, title: str, project: str = "default") -> ConversationSummary:
        now = datetime.utcnow()
        cid = str(uuid.uuid4())
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO conversations (id, title, project, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (cid, title, project, now.isoformat(), now.isoformat()),
            )
        return ConversationSummary(
            id=cid, title=title, project=project, created_at=now, updated_at=now
        )

    def get(self, conversation_id: str) -> Optional[ConversationDetail]:
        with self._lock, self._connect() as conn:
            conv = conn.execute(
                "SELECT * FROM conversations WHERE id = ?", (conversation_id,)
            ).fetchone()
            if not conv:
                return None
            rows = conn.execute(
                "SELECT * FROM messages WHERE conversation_id = ? "
                "ORDER BY created_at ASC",
                (conversation_id,),
            ).fetchall()
        messages = [
            ConversationMessage(
                id=r["id"],
                role=r["role"],
                content=r["content"],
                sources=[Citation(**s) for s in json.loads(r["sources_json"] or "[]")],
                created_at=datetime.fromisoformat(r["created_at"]),
            )
            for r in rows
        ]
        return ConversationDetail(
            id=conv["id"],
            title=conv["title"],
            project=conv["project"],
            created_at=datetime.fromisoformat(conv["created_at"]),
            updated_at=datetime.fromisoformat(conv["updated_at"]),
            messages=messages,
        )

    def list_recent(self, limit: int = 50) -> list[ConversationSummary]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM conversations ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            ConversationSummary(
                id=r["id"],
                title=r["title"],
                project=r["project"],
                created_at=datetime.fromisoformat(r["created_at"]),
                updated_at=datetime.fromisoformat(r["updated_at"]),
            )
            for r in rows
        ]

    def append_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        sources: Optional[list[Citation]] = None,
    ) -> ConversationMessage:
        mid = str(uuid.uuid4())
        now = datetime.utcnow()
        sources_json = json.dumps(
            [s.model_dump() for s in (sources or [])], default=str
        )
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO messages (id, conversation_id, role, content, sources_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (mid, conversation_id, role, content, sources_json, now.isoformat()),
            )
            conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (now.isoformat(), conversation_id),
            )
        return ConversationMessage(
            id=mid, role=role, content=content,
            sources=sources or [], created_at=now,
        )

    def delete(self, conversation_id: str) -> bool:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
            cur = conn.execute(
                "DELETE FROM conversations WHERE id = ?", (conversation_id,)
            )
            return cur.rowcount > 0

    def history_for_agent(self, conversation_id: str, limit: int = 10) -> list[dict]:
        """Return last N messages as plain dicts suitable for the LLM agent."""
        detail = self.get(conversation_id)
        if not detail:
            return []
        msgs = detail.messages[-limit:]
        return [{"role": m.role, "content": m.content} for m in msgs if m.role in ("user", "assistant")]


_store: Optional[ConversationStore] = None


def get_conversation_store(settings: Optional[Settings] = None) -> ConversationStore:
    global _store
    if _store is None:
        from app.config import load_settings

        _store = ConversationStore(settings or load_settings())
    return _store
