"""Embedder protocol + implementations, shared by ingestion and orchestrator.

Must be the SAME embedder on both sides, otherwise query vectors
won't match document vectors in Qdrant.
"""

from __future__ import annotations

import hashlib
import math
import struct
from typing import Protocol

import httpx

from shared.config import Settings
from shared.logging import get_logger

_log = get_logger(__name__)


class Embedder(Protocol):
    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class HashEmbedder:
    """Deterministic hash-based embedder. For tests / no-GPU demo only."""

    def __init__(self, dim: int = 1024) -> None:
        self.dim = dim

    def _one(self, text: str) -> list[float]:
        h = hashlib.sha256(text.encode("utf-8")).digest()
        n_bytes = self.dim * 4
        buf = (h * ((n_bytes // len(h)) + 1))[:n_bytes]
        floats = list(struct.unpack(f"<{self.dim}f", buf))
        norm = math.sqrt(sum(x * x for x in floats)) or 1.0
        return [x / norm for x in floats]

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._one(t) for t in texts]


class HttpEmbedder:
    """OpenAI-compatible embeddings client (TEI / vLLM / Ollama)."""

    def __init__(
        self,
        url: str,
        model: str = "bge-m3",
        dim: int = 1024,
        timeout: float = 60.0,
    ) -> None:
        self.url = url.rstrip("/")
        self.model = model
        self.dim = dim
        self.timeout = timeout

    def embed(self, texts: list[str]) -> list[list[float]]:
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(
                f"{self.url}/v1/embeddings",
                json={"input": texts, "model": self.model},
            )
            resp.raise_for_status()
            data = resp.json()["data"]
        return [d["embedding"] for d in data]


def make_embedder(settings: Settings) -> Embedder:
    """Try HTTP embedder, fall back to HashEmbedder if unreachable."""
    try:
        http_embedder = HttpEmbedder(
            url=settings.embedding_url,
            model="bge-m3",
            dim=settings.qdrant_vector_size,
            timeout=5.0,
        )
        http_embedder.embed(["probe"])
        return http_embedder
    except Exception as exc:  # noqa: BLE001
        _log.warning("HTTP embedder unavailable (%s) — using HashEmbedder", exc)
        return HashEmbedder(dim=settings.qdrant_vector_size)
