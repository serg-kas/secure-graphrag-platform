// secure-graphrag-platform — Neo4j constraints & indexes
// Mirrors ADD §8.3 and ADR-002 §5

CREATE CONSTRAINT doc_id_unique IF NOT EXISTS
FOR (d:Document) REQUIRE d.doc_id IS UNIQUE;

CREATE CONSTRAINT chunk_id_unique IF NOT EXISTS
FOR (c:Chunk) REQUIRE c.chunk_id IS UNIQUE;

CREATE CONSTRAINT entity_id_unique IF NOT EXISTS
FOR (e:Entity) REQUIRE e.entity_id IS UNIQUE;

CREATE CONSTRAINT concept_id_unique IF NOT EXISTS
FOR (k:Concept) REQUIRE k.concept_id IS UNIQUE;

CREATE CONSTRAINT role_name_unique IF NOT EXISTS
FOR (r:Role) REQUIRE r.name IS UNIQUE;

// Indexes for RBAC and entity lookup
CREATE INDEX entity_name_idx IF NOT EXISTS FOR (e:Entity) ON (e.name);
CREATE INDEX entity_type_idx IF NOT EXISTS FOR (e:Entity) ON (e.type);
CREATE INDEX document_acl_idx IF NOT EXISTS FOR (d:Document) ON (d.acl_tags);
CREATE INDEX chunk_acl_idx IF NOT EXISTS FOR (c:Chunk) ON (c.acl_tags);
CREATE INDEX entity_acl_idx IF NOT EXISTS FOR (e:Entity) ON (e.acl_tags);

// Seed roles — synced with PostgreSQL `roles` table
MERGE (:Role {name: 'employee'})
MERGE (:Role {name: 'finance'})
MERGE (:Role {name: 'hr'})
MERGE (:Role {name: 'admin'})
MERGE (:Role {name: 'viewer'});
