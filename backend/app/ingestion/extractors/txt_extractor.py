"""Plain text extractor: reads file, splits on blank-line boundaries as sections."""
from __future__ import annotations

from pathlib import Path

from app.observability.logging import get_logger
from app.schemas import ExtractedPage

from .base import BaseExtractor, register_extractor


@register_extractor
class TXTExtractor(BaseExtractor):
    extensions = ("txt", "md", "csv", "log")

    def extract(self, file_path: Path, doc_type: str, project: str) -> list[ExtractedPage]:
        log = get_logger("extractor.txt")
        raw = file_path.read_text(encoding="utf-8", errors="replace")
        blocks = [b.strip() for b in raw.split("\n\n") if b.strip()]
        if not blocks:
            blocks = [raw.strip()] if raw.strip() else []
        extra = self._read_metadata(file_path)
        pages = [
            ExtractedPage(
                text=b,
                page_number=i + 1,
                section="",
                source_file=file_path.name,
                doc_type=doc_type,
                project=project,
                extra_metadata=extra,
            )
            for i, b in enumerate(blocks)
        ]
        log.debug("txt_extracted", file=file_path.name, blocks=len(pages))
        return pages
