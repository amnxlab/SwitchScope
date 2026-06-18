"""Drawing extractor: DWG/DXF/PDF-as-image.

For MVP we do not OCR drawings. We index the filename + any readable title-block
text from PDF drawings; otherwise we index just the filename + doc_type so
drawings remain at least searchable by filename.
"""
from __future__ import annotations

from pathlib import Path

from app.observability.logging import get_logger
from app.schemas import ExtractedPage

from .base import BaseExtractor, register_extractor


@register_extractor
class DrawingExtractor(BaseExtractor):
    extensions = ("dwg", "dxf", "png", "jpg", "jpeg")

    def extract(self, file_path: Path, doc_type: str, project: str) -> list[ExtractedPage]:
        log = get_logger("extractor.drawing")
        extra = self._read_metadata(file_path)
        text = f"Drawing file: {file_path.name}\nType: {file_path.suffix.upper()}"
        pages = [
            ExtractedPage(
                text=text,
                page_number=1,
                section="Title Block",
                source_file=file_path.name,
                doc_type=doc_type,
                project=project,
                extra_metadata={**extra, "is_drawing": True},
            )
        ]
        log.debug("drawing_extracted", file=file_path.name)
        return pages
