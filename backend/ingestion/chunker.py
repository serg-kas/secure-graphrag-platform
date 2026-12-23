"""Chunker: split parsed pages into token-bounded chunks with overlap.

Approximate token count: ~3.5 chars/token for Russian/mixed text.
TODO: replace with Qwen tokenizer when local weights are available.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from uuid import uuid4

from ingestion.acl import normalize_acl
from ingestion.parsers.pdf import ParsedPage

_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")

# Heuristic: characters per token for Russian/mixed text.
_CHARS_PER_TOKEN = 3.5


@dataclass
class Chunk:
    """One chunk of a document, ready for embedding + graph."""

    chunk_id: str
    doc_id: str
    page: int
    chunk_index: int
    text: str
    token_count: int
    acl_tags: list[str] = field(default_factory=list)


def count_tokens(text: str) -> int:
    """Approximate token count (heuristic)."""
    if not text:
        return 0
    return max(1, int(len(text) / _CHARS_PER_TOKEN))


def split_sentences(text: str) -> list[str]:
    """Split text into sentences (simple regex)."""
    parts = _SENTENCE_RE.split(text)
    return [p.strip() for p in parts if p.strip()]


def _split_long_sentence(sentence: str, max_tokens: int) -> list[str]:
    """Split a sentence that alone exceeds max_tokens by characters."""
    max_chars = max(1, int(max_tokens * _CHARS_PER_TOKEN))
    if len(sentence) <= max_chars:
        return [sentence]
    return [sentence[i : i + max_chars].strip() for i in range(0, len(sentence), max_chars)]


def chunk_pages(
    pages: list[ParsedPage],
    doc_id: str,
    acl_tags: list[str] | None = None,
    max_tokens: int = 512,
    overlap_tokens: int = 64,
) -> list[Chunk]:
    """Chunk pages into token-bounded chunks with overlap.

    - Chunking is per-page (chunks do not cross page boundaries).
    - Scanned pages (is_scanned=True) are skipped — they need OCR/VLM.
    - Empty pages are skipped.
    - `acl_tags` are normalized and copied onto every chunk.
    """
    tags = normalize_acl(acl_tags)
    chunks: list[Chunk] = []
    idx = 0

    for p in pages:
        if p.is_scanned or not p.text.strip():
            continue

        sentences: list[str] = []
        for s in split_sentences(p.text):
            sentences.extend(_split_long_sentence(s, max_tokens))

        current: list[str] = []
        current_tokens = 0

        for sent in sentences:
            st = count_tokens(sent)
            if current and current_tokens + st > max_tokens:
                chunks.append(
                    Chunk(
                        chunk_id=str(uuid4()),
                        doc_id=doc_id,
                        page=p.page,
                        chunk_index=idx,
                        text=" ".join(current),
                        token_count=current_tokens,
                        acl_tags=list(tags),
                    )
                )
                idx += 1

                # Build overlap from tail of previous chunk.
                overlap: list[str] = []
                ot = 0
                for prev in reversed(current):
                    t = count_tokens(prev)
                    if ot + t > overlap_tokens:
                        break
                    overlap.insert(0, prev)
                    ot += t
                current = overlap
                current_tokens = ot

            current.append(sent)
            current_tokens += st

        if current:
            chunks.append(
                Chunk(
                    chunk_id=str(uuid4()),
                    doc_id=doc_id,
                    page=p.page,
                    chunk_index=idx,
                    text=" ".join(current),
                    token_count=current_tokens,
                    acl_tags=list(tags),
                )
            )
            idx += 1

    return chunks
