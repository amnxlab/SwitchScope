"""Project management API.

A project is an isolated workspace: its own conversations and (via metadata
filtering in ChromaDB) its own RAG unit.
"""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.config import load_settings
from app.conversations.store import get_conversation_store

router = APIRouter(prefix="/api/projects", tags=["projects"])


class CreateProjectRequest(BaseModel):
    name: str


class ProjectInfo(BaseModel):
    name: str
    conversation_count: int


class ProjectsListResponse(BaseModel):
    projects: list[ProjectInfo]
    default: str


def _valid_project_name(name: str) -> str:
    name = name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Project name cannot be empty")
    if "/" in name or "\\" in name or ".." in name:
        raise HTTPException(status_code=400, detail="Project name contains invalid characters")
    return name


def _default_project_data_dir() -> Path:
    settings = load_settings()
    return Path(settings.path_for("specs")).parent


def _discover_project_dirs(settings) -> set[str]:
    """Return directory names that are actual project folders.

    A project folder contains doc-type subfolders (specs, quotes, bom, drawings,
    notes). The legacy default project has its doc-type folders directly under
    the data root, so those root-level doc-type folders are NOT projects.
    """
    data_dir = _default_project_data_dir()
    if not data_dir.exists():
        return set()

    doc_types = set(settings.doc_types)
    projects: set[str] = set()
    for child in data_dir.iterdir():
        if not child.is_dir():
            continue
        # Skip the root-level doc-type folders (legacy layout for default project)
        if child.name in doc_types:
            continue
        # A project directory should contain doc-type subfolders
        if any((child / dt).is_dir() for dt in doc_types):
            projects.add(child.name)
    return projects


@router.get("", response_model=ProjectsListResponse)
def list_projects() -> ProjectsListResponse:
    settings = load_settings()
    store = get_conversation_store(settings)
    all_conversations = store.list_recent(limit=10000)
    counts: dict[str, int] = {}
    for conv in all_conversations:
        counts[conv.project] = counts.get(conv.project, 0) + 1

    # Ensure real project directories and the configured default are listed
    for project_name in _discover_project_dirs(settings):
        if project_name not in counts:
            counts[project_name] = 0

    default_project = settings.project or "default"
    if default_project not in counts:
        counts[default_project] = 0

    projects = sorted(
        [ProjectInfo(name=name, conversation_count=count) for name, count in counts.items()],
        key=lambda p: p.name.lower(),
    )
    return ProjectsListResponse(projects=projects, default=default_project)


@router.post("", response_model=ProjectInfo)
def create_project(req: CreateProjectRequest) -> ProjectInfo:
    name = _valid_project_name(req.name)
    settings = load_settings()

    # Create project-specific data folders under the configured data root.
    # For the default project we keep using the legacy root folders, so don't
    # create a nested "default" directory.
    if name != "default":
        data_root = _default_project_data_dir()
        project_dir = data_root / name
        for doc_type in settings.doc_types:
            (project_dir / doc_type).mkdir(parents=True, exist_ok=True)

    return ProjectInfo(name=name, conversation_count=0)
