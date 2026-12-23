"""End-to-end RBAC test (ADR-003 §7 TC-01, TC-02). Requires running infra.

Run: pytest -m integration
Skipped if services unavailable.
"""

from __future__ import annotations

import socket
from uuid import uuid4

import pymupdf as fitz
import pytest

from ingestion.pipeline import ingest_document
from ingestion.writers import neo4j as neo4j_writer
from ingestion.writers import postgres as pg_writer
from ingestion.writers import qdrant as qdrant_writer
from orchestrator.graph import run_agent
from shared.config import get_settings
from shared.embedder import HashEmbedder

pytestmark = pytest.mark.integration


def _tcp_open(host: str, port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _services_up(settings) -> bool:
    return (
        _tcp_open("localhost", 5432)
        and _tcp_open("localhost", 6333)
        and _tcp_open("localhost", 7687)
    )


def _make_pdf(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture
def ingested_doc():
    """Ingest a document with acl=['finance'] and yield its id; cleanup after."""
    settings = get_settings()
    if not _services_up(settings):
        pytest.skip("infra services not reachable")

    doc_id = str(uuid4())
    text = (
        "Секретный договор. Сумма контракта — 5 000 000 рублей. "
        "Организация: ООО Ромашка. Ответственный: Петров П.П. "
        "Уникальное слово: КВАЗАР-2026."
    )
    ingest_document(
        settings,
        _make_pdf(text),
        doc_id=doc_id,
        title="Секретный договор",
        source_path="test://rbac/secret.pdf",
        classification="secret",
        owner_dept="Finance",
        acl_tags=["finance"],
        embedder=HashEmbedder(dim=settings.qdrant_vector_size),
    )
    yield doc_id

    # cleanup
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
        driver = neo4j_writer.get_driver(
            settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password
        )
        neo4j_writer.delete_document(driver, doc_id)
        driver.close()
    except Exception:  # noqa: BLE001
        pass


def test_rbac_user_with_role_sees_secret(ingested_doc: str) -> None:
    """ADR-003 §7 TC-01 (allowed): finance sees the secret doc."""
    final = run_agent("Какая сумма контракта КВАЗАР-2026?", roles=["finance"])
    assert not final["blocked"]
    assert not final["output_blocked"]
    assert final["used_chunk_ids"], "expected citations from the ingested chunk"
    assert "КВАЗАР-2026" in final["answer"] or "5 000 000" in final["answer"]


def test_rbac_user_without_role_does_not_see_secret(ingested_doc: str) -> None:
    """ADR-003 §7 TC-01 (denied): viewer must NOT see the secret doc."""
    final = run_agent("Какая сумма контракта КВАЗАР-2026?", roles=["viewer"])
    assert not final["blocked"]
    # No citations from the secret doc must appear
    assert "КВАЗАР-2026" not in final["answer"]
    # Context should not contain the secret text
    for c in final.get("reranked_context", []):
        assert "КВАЗАР-2026" not in c.get("text", "")


def test_rbac_empty_roles_fail_closed(ingested_doc: str) -> None:
    """Fail-closed: no roles → no data."""
    final = run_agent("Какая сумма контракта КВАЗАР-2026?", roles=[])
    assert "КВАЗАР-2026" not in final["answer"]
    assert final.get("used_chunk_ids") == []
