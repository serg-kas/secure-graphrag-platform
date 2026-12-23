"""Tests for ACL propagation."""

from __future__ import annotations

from ingestion.acl import normalize_acl, propagate_acl, validate_acl
from ingestion.chunker import Chunk


def test_normalize_acl() -> None:
    assert normalize_acl(["  finance ", "hr", "", "finance"]) == ["finance", "hr"]


def test_normalize_acl_empty() -> None:
    assert normalize_acl([]) == []
    assert normalize_acl(None) == []


def test_propagate_acl() -> None:
    chunks = [
        Chunk(chunk_id="c1", doc_id="d1", page=1, chunk_index=0, text="t", token_count=1),
        Chunk(chunk_id="c2", doc_id="d1", page=2, chunk_index=1, text="t", token_count=1),
    ]
    propagate_acl(["finance", " hr "], chunks)
    assert chunks[0].acl_tags == ["finance", "hr"]
    assert chunks[1].acl_tags == ["finance", "hr"]


def test_validate_acl_empty_fail_closed() -> None:
    ok, msg = validate_acl([])
    assert not ok
    assert "fail-closed" in msg


def test_validate_acl_non_empty() -> None:
    ok, msg = validate_acl(["finance"])
    assert ok
    assert msg == ""
