"""Qdrant writer: chunks collection with acl_tags payload."""

from __future__ import annotations

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    FilterSelector,
    MatchValue,
    PointStruct,
    VectorParams,
)

from ingestion.chunker import Chunk


def get_client(url: str) -> QdrantClient:
    return QdrantClient(url=url)


def ensure_collection(client: QdrantClient, name: str, vector_size: int) -> None:
    if client.collection_exists(name):
        return
    client.create_collection(
        collection_name=name,
        vectors_config=VectorParams(size=vector_size, distance=Distance.COSINE),
    )


def upsert_chunks(
    client: QdrantClient,
    collection: str,
    chunks: list[Chunk],
    vectors: list[list[float]],
) -> int:
    if len(chunks) != len(vectors):
        raise ValueError(
            f"chunks/vectors length mismatch: {len(chunks)} vs {len(vectors)}"
        )
    points = []
    for chunk, vec in zip(chunks, vectors, strict=True):
        points.append(
            PointStruct(
                id=chunk.chunk_id,
                vector=vec,
                payload={
                    "doc_id": chunk.doc_id,
                    "page": chunk.page,
                    "chunk_index": chunk.chunk_index,
                    "text": chunk.text,
                    "acl_tags": chunk.acl_tags,
                },
            )
        )
    if points:
        client.upsert(collection_name=collection, points=points)
    return len(points)


def delete_by_doc_id(client: QdrantClient, collection: str, doc_id: str) -> None:
    if not client.collection_exists(collection):
        return
    client.delete(
        collection_name=collection,
        points_selector=FilterSelector(
            filter=Filter(
                must=[FieldCondition(key="doc_id", match=MatchValue(value=doc_id))]
            )
        ),
    )
