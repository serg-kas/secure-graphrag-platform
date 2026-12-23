"""Retrieval layer: Qdrant vector search + Neo4j graph expand with RBAC."""

from __future__ import annotations

from typing import Any

from neo4j import GraphDatabase
from qdrant_client import QdrantClient

from rbac import (
    GRAPH_PATH_FILTER_TEMPLATE,
    build_graph_params,
    build_qdrant_filter,
)
from shared.config import Settings
from shared.embedder import Embedder, make_embedder
from shared.logging import get_logger

_log = get_logger(__name__)


def vector_search(
    settings: Settings,
    query: str,
    roles: list[str],
    *,
    top_k: int | None = None,
    embedder: Embedder | None = None,
) -> list[dict[str, Any]]:
    """Qdrant vector search with RBAC pre-filter (ADR-003 §6).

    Returns normalized hits:
        [{"id": chunk_id, "type": "chunk", "text": ..., "score": ..., "source": "qdrant"}]
    """
    k = top_k or settings.agent_retrieval_top_k
    emb = embedder or make_embedder(settings)
    q_vec = emb.embed([query])[0]

    client = QdrantClient(url=settings.qdrant_url)
    try:
        if not client.collection_exists(settings.qdrant_collection):
            return []
        flt = build_qdrant_filter(roles)
        # hits = client.search(
        #     collection_name=settings.qdrant_collection,
        #     query_vector=q_vec,
        #     query_filter=flt,
        #     limit=k,
        #     with_payload=True,
        # )
        hits = client.query_points(
            collection_name=settings.qdrant_collection,
            query=q_vec,
            query_filter=flt,
            limit=k,
            with_payload=True,
        ).points
    except Exception as exc:  # noqa: BLE001
        _log.warning("Qdrant search failed: %s", exc)
        return []
    finally:
        client.close()

    out: list[dict[str, Any]] = []
    for h in hits:
        payload = h.payload or {}
        out.append(
            {
                "id": str(h.id),
                "type": "chunk",
                "text": payload.get("text", ""),
                "doc_id": payload.get("doc_id", ""),
                "page": payload.get("page", 0),
                "score": float(h.score),
                "source": "qdrant",
            }
        )
    return out


def graph_expand(
    settings: Settings,
    chunk_ids: list[str],
    roles: list[str],
    *,
    max_hops: int | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Expand from retrieved chunks via Neo4j, RBAC on every node of path.

    Seeds from Chunks (found via vector search) → MENTIONS → Entity →
    RELATED_TO 1..max_hops. Filter on every node: `all(x IN nodes(path) ...)`.

    Returns (nodes, edges) normalized.
    """
    if not chunk_ids:
        return [], []
    hops = max_hops or settings.agent_graph_max_hops
    params = build_graph_params(roles)

    # NOTE: variable-length path cannot take a Cypher parameter, so `hops`
    # is interpolated (it is an int from config — safe).
    cypher = f"""
    MATCH (c:Chunk)
    WHERE c.chunk_id IN $chunk_ids
      AND any(r IN $user_roles WHERE r IN c.acl_tags)
    MATCH (c)-[:MENTIONS]->(e:Entity)
    WHERE any(r IN $user_roles WHERE r IN e.acl_tags)
    WITH DISTINCT e
    MATCH path = (e)-[:RELATED_TO*1..{hops}]-(n)
    {GRAPH_PATH_FILTER_TEMPLATE}
    RETURN path
    LIMIT 100
    """

    driver = GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_user, settings.neo4j_password),
    )
    nodes: dict[str, dict[str, Any]] = {}
    edges: dict[str, dict[str, Any]] = {}
    try:
        with driver.session() as s:
            result = s.run(cypher, chunk_ids=list(chunk_ids), **params)
            for rec in result:
                path = rec["path"]
                for node in path.nodes:
                    nid = node.get("entity_id") or node.get("chunk_id") or node.get("doc_id")
                    if not nid:
                        continue
                    nodes[str(nid)] = {
                        "id": str(nid),
                        "type": node.get("type") or "entity",
                        "text": node.get("name") or node.get("text") or "",
                        "source": "neo4j",
                    }
                for rel in path.relationships:
                    src = rel.start_node.get("entity_id") or rel.start_node.get("chunk_id")
                    dst = rel.end_node.get("entity_id") or rel.end_node.get("chunk_id")
                    if not src or not dst:
                        continue
                    eid = f"{src}->{dst}:{rel.type}"
                    edges[eid] = {
                        "id": eid,
                        "source": "neo4j",
                        "type": rel.type,
                        "from": str(src),
                        "to": str(dst),
                        "confidence": float(rel.get("confidence", 1.0)),
                    }
    except Exception as exc:  # noqa: BLE001
        _log.warning("Neo4j graph_expand failed: %s", exc)
        return [], []
    finally:
        driver.close()

    return list(nodes.values()), list(edges.values())
