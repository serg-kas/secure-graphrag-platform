"""Neo4j writer: Document, Chunk, Entity + PART_OF / MENTIONS / CAN_ACCESS."""

from __future__ import annotations

from neo4j import Driver, GraphDatabase

from ingestion.chunker import Chunk
from ingestion.extractor import Entity


def get_driver(uri: str, user: str, password: str) -> Driver:
    return GraphDatabase.driver(uri, auth=(user, password))


def ensure_roles(driver: Driver, roles: list[str]) -> None:
    with driver.session() as s:
        for r in roles:
            s.run("MERGE (:Role {name: $name})", name=r)


def write_document(driver: Driver, doc: dict, chunks: list[Chunk]) -> None:
    """MERGE Document + Chunks + PART_OF + CAN_ACCESS."""
    with driver.session() as s:
        s.run(
            """
            MERGE (d:Document {doc_id: $doc_id})
            SET d.title          = $title,
                d.classification = $classification,
                d.owner_dept     = $owner_dept,
                d.acl_tags       = $acl_tags,
                d.page_count     = $page_count
            WITH d
            UNWIND $acl_tags AS tag
            MERGE (r:Role {name: tag})
            MERGE (r)-[:CAN_ACCESS]->(d)
            """,
            doc_id=doc["doc_id"],
            title=doc["title"],
            classification=doc["classification"],
            owner_dept=doc["owner_dept"],
            acl_tags=doc["acl_tags"],
            page_count=doc["page_count"],
        )
        for c in chunks:
            s.run(
                """
                MATCH (d:Document {doc_id: $doc_id})
                MERGE (ch:Chunk {chunk_id: $chunk_id})
                SET ch.doc_id      = $doc_id,
                    ch.page        = $page,
                    ch.chunk_index = $chunk_index,
                    ch.text        = $text,
                    ch.acl_tags    = $acl_tags
                MERGE (ch)-[:PART_OF]->(d)
                WITH ch
                UNWIND $acl_tags AS tag
                MERGE (r:Role {name: tag})
                MERGE (r)-[:CAN_ACCESS]->(ch)
                """,
                doc_id=doc["doc_id"],
                chunk_id=c.chunk_id,
                page=c.page,
                chunk_index=c.chunk_index,
                text=c.text,
                acl_tags=c.acl_tags,
            )


def write_chunk_entities(
    driver: Driver,
    chunk: Chunk,
    entities: list[Entity],
) -> int:
    """MERGE Entity nodes + MENTIONS edges + CAN_ACCESS. Returns entities written."""
    if not entities:
        return 0
    with driver.session() as s:
        for e in entities:
            s.run(
                """
                MATCH (c:Chunk {chunk_id: $cid})
                MERGE (ent:Entity {entity_id: $eid})
                SET ent.name     = $name,
                    ent.type     = $type,
                    ent.acl_tags = $acl_tags
                MERGE (c)-[m:MENTIONS]->(ent)
                SET m.confidence = 1.0
                WITH ent
                UNWIND $acl_tags AS tag
                MERGE (r:Role {name: tag})
                MERGE (r)-[:CAN_ACCESS]->(ent)
                """,
                cid=chunk.chunk_id,
                eid=e.entity_id,
                name=e.name,
                type=e.type,
                acl_tags=chunk.acl_tags,
            )
    return len(entities)


def delete_document(driver: Driver, doc_id: str) -> None:
    with driver.session() as s:
        s.run(
            """
            MATCH (d:Document {doc_id: $doc_id})
            OPTIONAL MATCH (c:Chunk {doc_id: $doc_id})
            DETACH DELETE c, d
            """,
            doc_id=doc_id,
        )
