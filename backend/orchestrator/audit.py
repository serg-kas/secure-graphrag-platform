"""Audit logging: write audit_logs + audit_events to PostgreSQL (ADR-003 §6, ADD §9).

Writes:
    - audit_logs  : one row per request (who, query, decision, latency, iteration)
    - audit_events: one row per allowed source that reached the LLM
                    (chunk from qdrant / node from neo4j)

Notes:
    - `denied` events are NOT recorded in MVP. To track denied IDs you would
      need a second Qdrant query with `must_not` filter (see ADR-003 §11).
    - Audit failure never breaks the request: errors are logged as warnings.
"""

from __future__ import annotations

import contextlib
from typing import Any
from uuid import UUID

from psycopg import Connection
from psycopg.rows import dict_row

from shared.config import Settings
from shared.logging import get_logger

_log = get_logger(__name__)


def _try_uuid(value: str | None) -> str | None:
    if not value:
        return None
    try:
        UUID(value)
        return value
    except (ValueError, TypeError):
        return None


def write_audit(
    settings: Settings,
    *,
    user_id: str | None,
    thread_id: str | None,
    query: str,
    roles: list[str],
    decision: str,
    blocked_reason: str,
    iteration_count: int,
    latency_ms: int,
    allowed_items: list[dict[str, Any]],
) -> int | None:
    """Insert audit_logs + audit_events. Returns log_id or None on failure.

    allowed_items: [{"id": ..., "source": "qdrant"|"neo4j", "type": "chunk"|"entity"}]
    """
    try:
        conn = Connection.connect(settings.postgres_dsn, row_factory=dict_row)
    except Exception as exc:  # noqa: BLE001
        _log.warning("Audit: cannot connect to PostgreSQL: %s", exc)
        return None

    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO audit_logs
                    (user_id, thread_id, query, roles, decision,
                     blocked_reason, iteration_count, latency_ms)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING log_id
                """,
                (
                    _try_uuid(user_id),
                    _try_uuid(thread_id),
                    (query or "")[:4000],
                    roles,
                    decision,
                    blocked_reason or None,
                    iteration_count,
                    latency_ms,
                ),
            )
            log_id = cur.fetchone()["log_id"]

            for item in allowed_items:
                source = item.get("source", "qdrant")
                rtype = "chunk" if source == "qdrant" else "node"
                cur.execute(
                    """
                    INSERT INTO audit_events
                        (log_id, resource_type, resource_id, access, source_store)
                    VALUES (%s, %s, %s, 'allowed', %s)
                    """,
                    (log_id, rtype, str(item.get("id", "")), source),
                )
        conn.commit()
        return int(log_id)
    except Exception as exc:  # noqa: BLE001
        _log.warning("Audit write failed: %s", exc)
        with contextlib.suppress(Exception):
            conn.rollback()
        return None
    finally:
        conn.close()
