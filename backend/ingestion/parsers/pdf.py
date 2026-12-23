"""PDF parser for text-based PDFs (PyMuPDF).

Scanned pages (little/no extractable text) are flagged `is_scanned=True`
and skipped by the chunker — they go to the VLM/OCR path later (ADR-005).

Tables via pdfplumber and layout analysis are TODO (ADR-002 §6).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

try:
    import pymupdf as fitz  # type: ignore[no-redef]
except ImportError:  # pragma: no cover
    import fitz  # PyMuPDF legacy import name

# If a page has fewer than this many non-whitespace chars, treat as scanned.
MIN_TEXT_CHARS = 50


@dataclass
class ParsedPage:
    """One page of a parsed PDF."""

    page: int          # 1-based page number
    text: str          # extracted text (stripped)
    is_scanned: bool   # True if page has too little text → needs OCR/VLM


def parse_pdf(source: Path | bytes) -> list[ParsedPage]:
    """Parse a PDF into pages.

    Args:
        source: path to PDF file, or raw PDF bytes (useful for tests).

    Returns:
        List of ParsedPage, one per page, 1-based numbering.
    """
    if isinstance(source, (bytes, bytearray)):
        doc = fitz.open(stream=source, filetype="pdf")
    else:
        doc = fitz.open(source)

    pages: list[ParsedPage] = []
    try:
        for i, page in enumerate(doc, start=1):
            text = page.get_text("text").strip()
            is_scanned = len(text) < MIN_TEXT_CHARS
            pages.append(ParsedPage(page=i, text=text, is_scanned=is_scanned))
    finally:
        doc.close()

    return pages
