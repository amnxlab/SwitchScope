"""Excel extractor using openpyxl.

Each sheet -> one ExtractedPage containing the sheet's rows as pipe-delimited text.
Sheet name is recorded as `section`; first row is treated as the header.
"""
from __future__ import annotations

from pathlib import Path

from app.observability.logging import get_logger
from app.schemas import ExtractedPage

from .base import BaseExtractor, register_extractor


@register_extractor
class ExcelExtractor(BaseExtractor):
    extensions = ("xlsx", "xls")

    def extract(self, file_path: Path, doc_type: str, project: str) -> list[ExtractedPage]:
        from openpyxl import load_workbook

        log = get_logger("extractor.excel")
        wb = load_workbook(str(file_path), data_only=True, read_only=True)
        pages: list[ExtractedPage] = []
        extra = self._read_metadata(file_path)
        page_number = 1
        for sheet in wb.worksheets:
            rows: list[str] = []
            for row in sheet.iter_rows(values_only=True):
                cells = ["" if c is None else str(c) for c in row]
                if any(c.strip() for c in cells):
                    rows.append(" | ".join(cells))
            if rows:
                pages.append(
                    ExtractedPage(
                        text="\n".join(rows),
                        page_number=page_number,
                        section=sheet.title,
                        source_file=file_path.name,
                        doc_type=doc_type,
                        project=project,
                        extra_metadata={**extra, "is_table": True, "sheet": sheet.title},
                    )
                )
                page_number += 1
        wb.close()
        log.debug("excel_extracted", file=file_path.name, sheets=len(pages))
        return pages
