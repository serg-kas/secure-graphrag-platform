"""Tests for LLM client + Echo fallback."""

from __future__ import annotations

from orchestrator.llm import EchoLLM


def test_echo_no_context() -> None:
    llm = EchoLLM()
    r = llm.generate("что такое X?", context=[], roles=["finance"])
    assert "Недостаточно информации" in r.answer
    assert r.used_chunk_ids == []
    assert r.model == "echo-fallback"


def test_echo_with_context() -> None:
    llm = EchoLLM()
    ctx = [
        {"id": "c-001", "type": "chunk", "text": "Договор поставки заключён."},
        {"id": "c-002", "type": "chunk", "text": "Срок — 12 месяцев."},
    ]
    r = llm.generate("какой срок?", context=ctx, roles=["finance"])
    assert "c-001" in r.used_chunk_ids
    assert "c-002" in r.used_chunk_ids
    assert "[c-001]" in r.answer


def test_echo_citations_subset_of_context() -> None:
    llm = EchoLLM()
    ctx = [{"id": "abc", "type": "chunk", "text": "some text"}]
    r = llm.generate("q", context=ctx, roles=[])
    assert set(r.used_chunk_ids).issubset({"abc"})
