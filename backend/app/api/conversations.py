"""Conversation endpoints."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.config import load_settings
from app.conversations.store import get_conversation_store
from app.schemas import ConversationDetail, ConversationSummary

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


@router.get("", response_model=list[ConversationSummary])
def list_conversations(project: str | None = None, limit: int = 50):
    settings = load_settings()
    project = project or settings.project
    store = get_conversation_store(settings)
    recent = store.list_recent(limit=limit)
    return [c for c in recent if c.project == project]


@router.get("/{conversation_id}", response_model=ConversationDetail)
def get_conversation(conversation_id: str):
    settings = load_settings()
    conv = get_conversation_store(settings).get(conversation_id)
    if not conv:
        raise HTTPException(404, "conversation not found")
    return conv


@router.delete("/{conversation_id}")
def delete_conversation(conversation_id: str):
    settings = load_settings()
    deleted = get_conversation_store(settings).delete(conversation_id)
    if not deleted:
        raise HTTPException(404, "conversation not found")
    return {"deleted": True, "id": conversation_id}
