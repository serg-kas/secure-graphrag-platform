"""End-to-end ingestion test. Requires running infra services.

Run: pytest -m integration
Skip automatically if services are not reachable.
"""

from __future__ import annotations

import socket
from uuid import uuid4

# import fitz
import pymupdf as fitz

import pytest

from ingestion.embedder import HashEmbedder
from ingestion.pipeline import ingest_document
from ingestion.writers import neo4j as neo4j_writer
from ingestion.writers import postgres as pg_writer
from ingestion.writers import qdrant as qdrant_writer
from shared.config import get_settings

pytestmark = pytest.mark.integration


def _tcp_open(host: str, port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _services_up(settings) -> bool:
    host_pg = settings.postgres_dsn.split("@")[-1].split(":")[0]
    host_qd = settings.qdrant_url.replace("http://", "").replace("https://", "").split(":")[0]
    host_neo = settings.neo4j_uri.replace("bolt://", "").split(":")[0]
    return (
        _tcp_open(host_pg, 5432)
        and _tcp_open(host_qd, 6333)
        and _tcp_open(host_neo, 7687)
    )


def _make_pdf(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def test_ingest_end_to_end() -> None:
    settings = get_settings()
    if not _services_up(settings):
        pytest.skip("infra services not reachable (postgres/qdrant/neo4j)")

    doc_id = str(uuid4())
    text = (
        "Договор поставки заключён между ООО «Ромашка» и АО «Вектор». "
        "Срок действия — 12 месяцев. Ответственный — Иванов И.И. "
        "Общая сумма контракта — 1 000 000 рублей."
    )

    try:
        result = ingest_document(
            settings,
            _make_pdf(text),
            doc_id=doc_id,
            title="Тестовый договор",
            source_path="test://integration/contract.pdf",
            classification="internal",
            owner_dept="Legal",
            acl_tags=["finance", "admin"],
            embedder=HashEmbedder(dim=settings.qdrant_vector_size),
        )
        assert result.chunks >= 1
        assert result.entities >= 1

        # PostgreSQL
        conn = pg_writer.connect_postgres(settings.postgres_dsn)
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT title, ingestion_status, acl_tags FROM documents WHERE doc_id = %s", (doc_id,))
                row = cur.fetchone()
                assert row is not None
                assert row["title"] == "Тестовый договор"
                assert row["ingestion_status"] == "done"
                assert set(row["acl_tags"]) == {"finance", "admin"}

                cur.execute("SELECT COUNT(*) AS cnt FROM document_chunks WHERE doc_id = %s", (doc_id,))
                cnt = cur.fetchone()["cnt"]
                assert cnt >= 1
        finally:
            conn.close()

        # Qdrant
        qd = qdrant_writer.get_client(settings.qdrant_url)
        points = qd.scroll(
            collection_name=settings.qdrant_collection,
            scroll_filter={
                "must": [{"key": "doc_id", "match": {"value": doc_id}}]
            },
            limit=10,
        )
        assert len(points[0]) >= 1

        # Neo4j
        driver = neo4j_writer.get_driver(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
        try:
            with driver.session() as s:
                rec = s.run(
                    "MATCH (d:Document {doc_id: $doc_id}) RETURN count(d) AS cnt",
                    doc_id=doc_id,
                ).single()
                assert rec["cnt"] == 1
                rec = s.run(
                    "MATCH (d:Document {doc_id: $doc_id})<-[:CAN_ACCESS]-(r:Role) RETURN collect(r.name) AS roles",
                    doc_id=doc_id,
                ).single()
                assert set(rec["roles"]) == {"finance", "admin"}
        finally:
            driver.close()
    finally:
        # Cleanup
        try:
            conn = pg_writer.connect_postgres(settings.postgres_dsn)
            pg_writer.delete_document(conn, doc_id)
            conn.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            qd = qdrant_writer.get_client(settings.qdrant_url)
            qdrant_writer.delete_by_doc_id(qd, settings.qdrant_collection, doc_id)
        except Exception:  # noqa: BLE001
            pass
        try:
            driver = neo4j_writer.get_driver(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
            neo4j_writer.delete_document(driver, doc_id)
            driver.close()
        except Exception:  # noqa: BLE001
            pass
