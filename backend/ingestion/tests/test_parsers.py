"""Tests for PDF parser."""

from __future__ import annotations

# import fitz
import pymupdf as fitz

from ingestion.parsers.pdf import parse_pdf


def _make_pdf(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def test_parse_text_pdf() -> None:
    text = (
        "Hello world. This is a test document with enough text to be considered "
        "not scanned by the parser threshold."
    )
    pages = parse_pdf(_make_pdf(text))
    assert len(pages) == 1
    assert pages[0].page == 1
    assert "Hello world" in pages[0].text
    assert not pages[0].is_scanned


def test_parse_scanned_pdf() -> None:
    doc = fitz.open()
    doc.new_page()  # empty page
    data = doc.tobytes()
    doc.close()

    pages = parse_pdf(data)
    assert len(pages) == 1
    assert pages[0].is_scanned
    assert pages[0].text == ""


def test_parse_multipage() -> None:
    doc = fitz.open()
    for i in range(2):
        page = doc.new_page()
        page.insert_text(
            (72, 72),
            f"Page {i + 1} text with enough characters to pass the scanned threshold easily.",
        )
    data = doc.tobytes()
    doc.close()

    pages = parse_pdf(data)
    assert len(pages) == 2
    assert pages[0].page == 1
    assert pages[1].page == 2
    assert "Page 1" in pages[0].text
    assert "Page 2" in pages[1].text
