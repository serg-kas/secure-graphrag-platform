"""Tests for embedder."""

from __future__ import annotations

import math

from ingestion.embedder import HashEmbedder


def test_hash_embedder_shape() -> None:
    emb = HashEmbedder(dim=64)
    vecs = emb.embed(["hello", "world"])
    assert len(vecs) == 2
    assert all(len(v) == 64 for v in vecs)


def test_hash_embedder_unit_norm() -> None:
    emb = HashEmbedder(dim=64)
    (vec,) = emb.embed(["hello"])
    norm = math.sqrt(sum(x * x for x in vec))
    assert abs(norm - 1.0) < 1e-6


def test_hash_embedder_deterministic() -> None:
    emb = HashEmbedder(dim=64)
    a = emb.embed(["same text"])[0]
    b = emb.embed(["same text"])[0]
    assert a == b


def test_hash_embedder_different_texts_differ() -> None:
    emb = HashEmbedder(dim=64)
    a = emb.embed(["alpha"])[0]
    b = emb.embed(["beta"])[0]
    assert a != b
