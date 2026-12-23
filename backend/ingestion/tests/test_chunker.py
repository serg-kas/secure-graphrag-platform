"""Tests for chunker."""

from __future__ import annotations

from ingestion.chunker import Chunk, chunk_pages, count_tokens, split_sentences
from ingestion.parsers.pdf import ParsedPage


def test_count_tokens_empty() -> None:
    assert count_tokens("") == 0


def test_count_tokens_non_empty() -> None:
    assert count_tokens("hello world") >= 1


def test_split_sentences() -> None:
    sents = split_sentences("One. Two! Three? Four")
    assert sents == ["One.", "Two!", "Three?", "Four"]


def test_chunking_basic() -> None:
    # 50 sentences × ~5 tokens each → several chunks
    text = " ".join(["Sentence number one is here."] * 50)
    pages = [ParsedPage(page=1, text=text, is_scanned=False)]

    chunks = chunk_pages(
        pages, doc_id="d1", acl_tags=["finance"], max_tokens=100, overlap_tokens=10
    )
    assert len(chunks) > 1
    for c in chunks:
        assert isinstance(c, Chunk)
        assert c.doc_id == "d1"
        assert c.page == 1
        assert c.acl_tags == ["finance"]
        assert c.token_count <= 100 + 20  # allow slight overshoot from overlap
    # chunk_index is sequential
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))


def test_chunking_skips_scanned() -> None:
    pages = [ParsedPage(page=1, text="some", is_scanned=True)]
    chunks = chunk_pages(pages, doc_id="d1", acl_tags=["finance"])
    assert chunks == []


def test_chunking_skips_empty() -> None:
    pages = [ParsedPage(page=1, text="", is_scanned=False)]
    chunks = chunk_pages(pages, doc_id="d1", acl_tags=["finance"])
    assert chunks == []


def test_chunking_overlap_present() -> None:
    text = "Alpha. Beta. Gamma. Delta. Epsilon. Zeta. Eta. Theta. Iota. Kappa."
    pages = [ParsedPage(page=1, text=text, is_scanned=False)]

    chunks = chunk_pages(
        pages, doc_id="d1", acl_tags=["finance"], max_tokens=10, overlap_tokens=5
    )
    assert len(chunks) >= 2
    # Last sentence of chunk 0 must appear at start of chunk 1
    last_sent = chunks[0].text.split(". ")[-1]
    assert last_sent in chunks[1].text


def test_chunking_long_sentence_split() -> None:
    long_sent = "x" * 5000
    pages = [ParsedPage(page=1, text=long_sent, is_scanned=False)]
    chunks = chunk_pages(pages, doc_id="d1", acl_tags=["finance"], max_tokens=50)
    assert len(chunks) > 1
    for c in chunks:
        assert len(c.text) > 0


def test_chunking_acl_normalized() -> None:
    pages = [ParsedPage(page=1, text="One two three. Four five six.", is_scanned=False)]
    chunks = chunk_pages(pages, doc_id="d1", acl_tags=[" finance ", "hr", "", "finance"])
    assert chunks[0].acl_tags == ["finance", "hr"]
