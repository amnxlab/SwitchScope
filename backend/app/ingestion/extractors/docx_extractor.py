"""DOCX extractor using python-docx.

Extracts paragraphs + tables; tracks heading hierarchy as `section`
(e.g., "1.2 > Electrical Characteristics").
"""
from __future__ import annotations

from pathlib import Path

from app.observability.logging import get_logger
from app.schemas import ExtractedPage

from .base import BaseExtractor, register_extractor


@register_extractor
class DOCXExtractor(BaseExtractor):
    extensions = ("docx",)

    def extract(self, file_path: Path, doc_type: str, project: str) -> list[ExtractedPage]:
        import docx

        log = get_logger("extractor.docx")
        doc = docx.Document(str(file_path))
        pages: list[ExtractedPage] = []
        section_path: list[str] = []
        page_number = 1
        current_text: list[str] = []
        extra = self._read_metadata(file_path)

        def flush() -> None:
            nonlocal current_text
            text = "\n".join(current_text).strip()
            if text:
                pages.append(
                    ExtractedPage(
                        text=text,
                        page_number=page_number,
                        section=" > ".join(section_path) if section_path else "",
                        source_file=file_path.name,
                        doc_type=doc_type,
                        project=project,
                        extra_metadata=extra,
                    )
                )
                page_number += 1
            current_text = []

        for para in doc.paragraphs:
            style = (para.style.name or "").lower() if para.style else ""
            text = (para.text or "").strip()
            if not text:
                continue
            if style.startswith("heading"):
                # Flush previous block, then update section path
                flush()
                try:
                    level = int(style.replace("heading", "").strip() or "1")
                except ValueError:
                    level = 1
                section_path = section_path[: level - 1] + [text]
                continue
            current_text.append(text)

        # Tables as their own blocks (tagged with current section)
        for table in doc.tables:
            rows = []
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells]
                rows.append(" | ".join(cells))
            if rows:
                flush()
                pages.append(
                    ExtractedPage(
                        text="\n".join(rows),
                        page_number=page_number,
                        section=" > ".join(section_path) if section_path else "",
                        source_file=file_path.name,
                        doc_type=doc_type,
                        project=project,
                        extra_metadata={**extra, "is_table": True},
                    )
                )
                page_number += 1

        flush()
        log.debug("docx_extracted", file=file_path.name, blocks=len(pages))
        return pages
