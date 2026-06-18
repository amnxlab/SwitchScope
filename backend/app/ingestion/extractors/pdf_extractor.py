"""PDF extractor using PyMuPDF (fitz).

Page-by-page text extraction; preserves simple table structures as text.
Records page_number and PDF metadata (title, author).
"""
from __future__ import annotations

from pathlib import Path

from app.observability.logging import get_logger
from app.schemas import ExtractedPage

from .base import BaseExtractor, register_extractor


@register_extractor
class PDFExtractor(BaseExtractor):
    extensions = ("pdf",)

    def extract(self, file_path: Path, doc_type: str, project: str) -> list[ExtractedPage]:
        import fitz  # PyMuPDF

        log = get_logger("extractor.pdf")
        pages: list[ExtractedPage] = []
        doc = fitz.open(str(file_path))
        try:
            meta = doc.metadata or {}
            extra = {
                "title": meta.get("title", "") or "",
                "author": meta.get("author", "") or "",
                "page_count": doc.page_count,
                **self._read_metadata(file_path),
            }
            for i, page in enumerate(doc, start=1):
                text = page.get_text("text") or ""
                text = text.strip()
                if not text:
                    continue
                pages.append(
                    ExtractedPage(
                        text=text,
                        page_number=i,
                        section="",
                        source_file=file_path.name,
                        doc_type=doc_type,
                        project=project,
                        extra_metadata=extra,
                    )
                )
            log.debug("pdf_extracted", file=file_path.name, pages=len(pages))
        finally:
            doc.close()
        return pages
