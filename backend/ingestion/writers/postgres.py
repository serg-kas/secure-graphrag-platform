"""PostgreSQL writer: documents, document_chunks, ingestion_jobs."""

from __future__ import annotations

from collections.abc import Iterable
from uuid import UUID

from psycopg import Connection
from psycopg.rows import dict_row

from ingestion.chunker import Chunk


def connect_postgres(dsn: str) -> Connection:
    return Connection.connect(dsn, row_factory=dict_row)


def ensure_schema_ready(conn: Connection) -> None:
    """Fail fast if init scripts were not applied."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT to_regclass('public.documents')      AS documents,
                   to_regclass('public.document_chunks') AS document_chunks,
                   to_regclass('public.ingestion_jobs')  AS ingestion_jobs
            """
        )
        row = cur.fetchone()
    if not row or not (row["documents"] and row["document_chunks"] and row["ingestion_jobs"]):
        raise RuntimeError(
            "PostgreSQL schema is not initialised. "
            "Run infra/postgres/init/001_schema.sql first."
        )


def upsert_document(
    conn: Connection,
    *,
    doc_id: str,
    title: str,
    source_path: str,
    classification: str,
    owner_dept: str | None,
    acl_tags: list[str],
    checksum_sha256: str,
    page_count: int,
    ingestion_status: str = "pending",
) -> str:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO documents
                (doc_id, title, source_path, classification, owner_dept,
                 acl_tags, checksum_sha256, page_count, ingestion_status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (doc_id) DO UPDATE SET
                title              = EXCLUDED.title,
                source_path        = EXCLUDED.source_path,
                classification     = EXCLUDED.classification,
                owner_dept         = EXCLUDED.owner_dept,
                acl_tags           = EXCLUDED.acl_tags,
                checksum_sha256    = EXCLUDED.checksum_sha256,
                page_count         = EXCLUDED.page_count,
                ingestion_status   = EXCLUDED.ingestion_status,
                updated_at         = now()
            RETURNING doc_id
            """,
            (
                UUID(doc_id),
                title,
                source_path,
                classification,
                owner_dept,
                acl_tags,
                checksum_sha256,
                page_count,
                ingestion_status,
            ),
        )
        row = cur.fetchone()
    conn.commit()
    return str(row["doc_id"])


def insert_chunks(
    conn: Connection,
    chunks: Iterable[Chunk],
    embedding_ids: dict[str, str] | None = None,
    preview_chars: int = 500,
) -> int:
    chunks = list(chunks)
    if not chunks:
        return 0
    rows = []
    for c in chunks:
        preview = c.text[:preview_chars]
        emb_id = (embedding_ids or {}).get(c.chunk_id, c.chunk_id)
        rows.append(
            (
                UUID(c.chunk_id),
                UUID(c.doc_id),
                c.page,
                c.chunk_index,
                preview,
                emb_id,
                c.acl_tags,
                c.token_count,
            )
        )
    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO document_chunks
                (chunk_id, doc_id, page, chunk_index, text_preview,
                 embedding_id, acl_tags, token_count)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (chunk_id) DO UPDATE SET
                page          = EXCLUDED.page,
                chunk_index   = EXCLUDED.chunk_index,
                text_preview  = EXCLUDED.text_preview,
                embedding_id  = EXCLUDED.embedding_id,
                acl_tags      = EXCLUDED.acl_tags,
                token_count   = EXCLUDED.token_count
            """,
            rows,
        )
    conn.commit()
    return len(rows)


def delete_document(conn: Connection, doc_id: str) -> None:
    with conn.cursor() as cur:
        cur.execute("DELETE FROM documents WHERE doc_id = %s", (UUID(doc_id),))
    conn.commit()


def create_ingestion_job(conn: Connection, doc_id: str, phase: str = "parse") -> str:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO ingestion_jobs (doc_id, status, phase, started_at)
            VALUES (%s, 'running', %s, now())
            RETURNING job_id
            """,
            (UUID(doc_id), phase),
        )
        row = cur.fetchone()
    conn.commit()
    return str(row["job_id"])


def update_ingestion_job(
    conn: Connection,
    job_id: str,
    *,
    status: str | None = None,
    phase: str | None = None,
    chunks_created: int | None = None,
    entities_extracted: int | None = None,
    relations_extracted: int | None = None,
    error_message: str | None = None,
    finished: bool = False,
) -> None:
    sets: list[str] = []
    params: list[object] = []
    if status is not None:
        sets.append("status = %s")
        params.append(status)
    if phase is not None:
        sets.append("phase = %s")
        params.append(phase)
    if chunks_created is not None:
        sets.append("chunks_created = %s")
        params.append(chunks_created)
    if entities_extracted is not None:
        sets.append("entities_extracted = %s")
        params.append(entities_extracted)
    if relations_extracted is not None:
        sets.append("relations_extracted = %s")
        params.append(relations_extracted)
    if error_message is not None:
        sets.append("error_message = %s")
        params.append(error_message)
    if finished:
        sets.append("finished_at = now()")
    if not sets:
        return
    params.append(UUID(job_id))
    sql = f"UPDATE ingestion_jobs SET {', '.join(sets)} WHERE job_id = %s"
    with conn.cursor() as cur:
        cur.execute(sql, params)
    conn.commit()
