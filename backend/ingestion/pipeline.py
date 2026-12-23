"""End-to-end ingestion pipeline: parse → chunk → acl → extract → embed → write."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from ingestion.acl import normalize_acl, validate_acl
from ingestion.chunker import chunk_pages
from ingestion.embedder import Embedder, HashEmbedder, HttpEmbedder
from ingestion.extractor import Entity, extract_entities_rule_based
from ingestion.parsers.pdf import parse_pdf
from ingestion.writers import neo4j as neo4j_writer
from ingestion.writers import postgres as pg_writer
from ingestion.writers import qdrant as qdrant_writer
from shared.config import Settings
from shared.logging import get_logger

_log = get_logger(__name__)


@dataclass
class IngestResult:
    doc_id: str
    pages: int
    scanned_pages: int
    chunks: int
    entities: int
    acl_empty_warning: str | None
    embedder: str


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _make_embedder(settings: Settings) -> Embedder:
    """Try HTTP embedder, fall back to hash if unreachable."""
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


def ingest_document(
    settings: Settings,
    source: Path | bytes,
    *,
    doc_id: str,
    title: str,
    source_path: str,
    classification: str = "internal",
    owner_dept: str | None = None,
    acl_tags: list[str] | None = None,
    embedder: Embedder | None = None,
) -> IngestResult:
    """Parse a PDF and write to PostgreSQL, Qdrant, Neo4j."""
    data = source if isinstance(source, (bytes, bytearray)) else source.read_bytes()
    tags = normalize_acl(acl_tags)
    ok, msg = validate_acl(tags)
    acl_warn = None if ok else msg
    if acl_warn:
        _log.warning("doc_id=%s: %s", doc_id, acl_warn)

    # 1. parse
    pages = parse_pdf(data)
    scanned_pages = sum(1 for p in pages if p.is_scanned)

    # 2. chunk (skips scanned / empty pages)
    chunks = chunk_pages(pages, doc_id=doc_id, acl_tags=tags)

    # 3. embed
    emb = embedder or _make_embedder(settings)
    vectors = emb.embed([c.text for c in chunks]) if chunks else []

    # 4. extract entities (rule-based)
    entities_by_chunk: dict[str, list[Entity]] = {
        c.chunk_id: extract_entities_rule_based(c.text) for c in chunks
    }
    total_entities = sum(len(v) for v in entities_by_chunk.values())

    # 5. write PostgreSQL
    pg_conn = pg_writer.connect_postgres(settings.postgres_dsn)
    try:
        pg_writer.ensure_schema_ready(pg_conn)
        pg_writer.upsert_document(
            pg_conn,
            doc_id=doc_id,
            title=title,
            source_path=source_path,
            classification=classification,
            owner_dept=owner_dept,
            acl_tags=tags,
            checksum_sha256=_sha256_hex(data),
            page_count=len(pages),
            ingestion_status="processing",
        )
        job_id = pg_writer.create_ingestion_job(pg_conn, doc_id, phase="parse")
        pg_writer.insert_chunks(pg_conn, chunks)
    finally:
        pg_conn.close()

    # 6. write Qdrant
    qd_client = qdrant_writer.get_client(settings.qdrant_url)
    qdrant_writer.ensure_collection(qd_client, settings.qdrant_collection, settings.qdrant_vector_size)
    qdrant_writer.upsert_chunks(qd_client, settings.qdrant_collection, chunks, vectors)

    # 7. write Neo4j
    driver = neo4j_writer.get_driver(
        settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password
    )
    try:
        neo4j_writer.ensure_roles(driver, tags)
        neo4j_writer.write_document(
            driver,
            doc={
                "doc_id": doc_id,
                "title": title,
                "classification": classification,
                "owner_dept": owner_dept,
                "acl_tags": tags,
                "page_count": len(pages),
            },
            chunks=chunks,
        )
        for c in chunks:
            neo4j_writer.write_chunk_entities(driver, c, entities_by_chunk[c.chunk_id])
    finally:
        driver.close()

    # 8. finalize job
    pg_conn = pg_writer.connect_postgres(settings.postgres_dsn)
    try:
        pg_writer.update_ingestion_job(
            pg_conn,
            job_id,
            status="done",
            phase="graph",
            chunks_created=len(chunks),
            entities_extracted=total_entities,
            relations_extracted=0,
            finished=True,
        )
        pg_writer.upsert_document(
            pg_conn,
            doc_id=doc_id,
            title=title,
            source_path=source_path,
            classification=classification,
            owner_dept=owner_dept,
            acl_tags=tags,
            checksum_sha256=_sha256_hex(data),
            page_count=len(pages),
            ingestion_status="done",
        )
    finally:
        pg_conn.close()

    return IngestResult(
        doc_id=doc_id,
        pages=len(pages),
        scanned_pages=scanned_pages,
        chunks=len(chunks),
        entities=total_entities,
        acl_empty_warning=acl_warn,
        embedder=type(emb).__name__,
    )
