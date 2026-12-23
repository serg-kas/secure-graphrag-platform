"""Reranker: pass-through MVP; HTTP cross-encoder later."""

from __future__ import annotations

from typing import Any, Protocol


class Reranker(Protocol):
    def rerank(
        self, query: str, context: list[dict[str, Any]], top_n: int
    ) -> list[dict[str, Any]]: ...


class SimpleReranker:
    """Pass-through: truncate to top_n, preserve input order.

    Deterministic — safe for tests. Replaced with bge-reranker-v2-m3
    (HttpReranker) when the reranker sidecar is deployed (ADR-001 §2.8).
    """

    def rerank(
        self, query: str, context: list[dict[str, Any]], top_n: int
    ) -> list[dict[str, Any]]:
        return context[:top_n]
