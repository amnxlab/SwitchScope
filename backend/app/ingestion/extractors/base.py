"""Base extractor interface + registry/dispatcher by file extension."""
from __future__ import annotations

import os
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from app.schemas import ExtractedPage


class BaseExtractor(ABC):
    """Convert one file on disk into a list of ExtractedPage objects."""

    extensions: tuple[str, ...] = ()

    @abstractmethod
    def extract(self, file_path: Path, doc_type: str, project: str) -> list[ExtractedPage]:
        ...

    @staticmethod
    def _read_metadata(file_path: Path) -> dict:
        return {
            "file_size": file_path.stat().st_size,
            "mtime": file_path.stat().st_mtime,
        }


_REGISTRY: dict[str, type[BaseExtractor]] = {}


def register_extractor(cls: type[BaseExtractor]) -> type[BaseExtractor]:
    for ext in cls.extensions:
        _REGISTRY[ext.lower().lstrip(".")] = cls
    return cls


def get_extractor(file_path: Path) -> Optional[BaseExtractor]:
    ext = file_path.suffix.lower().lstrip(".")
    cls = _REGISTRY.get(ext)
    return cls() if cls else None


def supported_extensions() -> list[str]:
    return sorted(_REGISTRY.keys())
