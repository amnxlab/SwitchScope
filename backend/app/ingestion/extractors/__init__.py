"""Extractor package: importing this module registers all extractors."""
from app.ingestion.extractors.base import (
    BaseExtractor,
    get_extractor,
    register_extractor,
    supported_extensions,
)
from app.ingestion.extractors.docx_extractor import DOCXExtractor
from app.ingestion.extractors.drawing_extractor import DrawingExtractor
from app.ingestion.extractors.excel_extractor import ExcelExtractor
from app.ingestion.extractors.pdf_extractor import PDFExtractor
from app.ingestion.extractors.txt_extractor import TXTExtractor

__all__ = [
    "BaseExtractor",
    "DOCXExtractor",
    "DrawingExtractor",
    "ExcelExtractor",
    "PDFExtractor",
    "TXTExtractor",
    "get_extractor",
    "register_extractor",
    "supported_extensions",
]
