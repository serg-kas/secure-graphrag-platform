-- secure-graphrag-platform — PostgreSQL schema
-- Mirrors ADD §8.1 (ER Diagram) and ADR-003 §4 (RBAC)

-- =========================================================================
-- USERS / ROLES / PERMISSIONS
-- =========================================================================

CREATE TABLE users (
    user_id       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    username      TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    department    TEXT,
    is_active     BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE roles (
    role_id     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name        TEXT UNIQUE NOT NULL,
    description TEXT
);

CREATE TABLE user_roles (
    user_id    UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    role_id    UUID NOT NULL REFERENCES roles(role_id) ON DELETE CASCADE,
    granted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, role_id)
);

CREATE TABLE permissions (
    permission_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    resource_type TEXT NOT NULL CHECK (resource_type IN ('document','chunk','entity','concept')),
    resource_id   TEXT NOT NULL,
    role_id       UUID NOT NULL REFERENCES roles(role_id) ON DELETE CASCADE,
    acl_tag       TEXT NOT NULL,
    UNIQUE (resource_type, resource_id, role_id, acl_tag)
);
CREATE INDEX permissions_resource_idx ON permissions(resource_type, resource_id);

-- =========================================================================
-- DOCUMENTS / CHUNKS / INGESTION
-- =========================================================================

CREATE TABLE documents (
    doc_id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title             TEXT NOT NULL,
    source_path       TEXT NOT NULL,
    classification    TEXT NOT NULL DEFAULT 'internal'
                      CHECK (classification IN ('public','internal','confidential','secret')),
    owner_dept        TEXT,
    acl_tags          TEXT[] NOT NULL DEFAULT '{}',
    checksum_sha256   TEXT,
    page_count        INT,
    ingestion_status  TEXT NOT NULL DEFAULT 'pending'
                      CHECK (ingestion_status IN ('pending','processing','done','failed')),
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX documents_status_idx ON documents(ingestion_status);
CREATE INDEX documents_dept_idx   ON documents(owner_dept);
CREATE INDEX documents_acl_idx    ON documents USING GIN (acl_tags);

CREATE TABLE document_chunks (
    chunk_id     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    doc_id       UUID NOT NULL REFERENCES documents(doc_id) ON DELETE CASCADE,
    page         INT,
    chunk_index  INT NOT NULL,
    text_preview TEXT,
    embedding_id TEXT,            -- Qdrant point id (= chunk_id)
    acl_tags     TEXT[] NOT NULL DEFAULT '{}',
    token_count  INT,
    UNIQUE (doc_id, chunk_index)
);
CREATE INDEX chunks_doc_idx ON document_chunks(doc_id);

CREATE TABLE ingestion_jobs (
    job_id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    doc_id             UUID NOT NULL REFERENCES documents(doc_id) ON DELETE CASCADE,
    status             TEXT NOT NULL DEFAULT 'pending'
                       CHECK (status IN ('pending','running','done','failed')),
    phase              TEXT CHECK (phase IN ('parse','chunk','embed','ner','graph')),
    chunks_created     INT DEFAULT 0,
    entities_extracted INT DEFAULT 0,
    relations_extracted INT DEFAULT 0,
    error_message      TEXT,
    started_at         TIMESTAMPTZ,
    finished_at        TIMESTAMPTZ
);

-- =========================================================================
-- SESSIONS (LangGraph thread_id)
-- =========================================================================

CREATE TABLE sessions (
    thread_id     UUID PRIMARY KEY,
    user_id       UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    title         TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    message_count INT NOT NULL DEFAULT 0,
    is_archived   BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE INDEX sessions_user_idx ON sessions(user_id);
CREATE INDEX sessions_updated_idx ON sessions(updated_at DESC);

-- =========================================================================
-- AUDIT
-- =========================================================================

--CREATE TABLE audit_logs (
--    log_id         BIGSERIAL PRIMARY KEY,
--    user_id        UUID REFERENCES users(user_id) ON DELETE SET NULL,
--    thread_id      UUID REFERENCES sessions(thread_id) ON DELETE SET NULL,
--    query          TEXT,               -- PII-masked / normalized
--    roles          TEXT[] NOT NULL DEFAULT '{}',
--    decision       TEXT NOT NULL CHECK (decision IN ('allowed','blocked')),
--    blocked_reason TEXT,               -- pii | prompt_injection | output_guardrail
--    iteration_count INT,
--    latency_ms     INT,
--    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
--);
CREATE TABLE audit_logs (
    log_id         BIGSERIAL PRIMARY KEY,
    user_id        UUID,               -- no FK: stub users may not exist in users
    thread_id      UUID,               -- no FK: thread may not be persisted in sessions
    query          TEXT,               -- PII-masked / normalized
    roles          TEXT[] NOT NULL DEFAULT '{}',
    decision       TEXT NOT NULL CHECK (decision IN ('allowed','blocked')),
    blocked_reason TEXT,               -- pii | prompt_injection | output_guardrail | rbac_denied_all
    iteration_count INT,
    latency_ms     INT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX audit_logs_user_idx ON audit_logs(user_id, created_at DESC);
CREATE INDEX audit_logs_time_idx ON audit_logs(created_at DESC);
CREATE INDEX audit_logs_roles_idx ON audit_logs USING GIN (roles);

CREATE TABLE audit_events (
    event_id      BIGSERIAL PRIMARY KEY,
    log_id        BIGINT NOT NULL REFERENCES audit_logs(log_id) ON DELETE CASCADE,
    resource_type TEXT NOT NULL CHECK (resource_type IN ('chunk','node','edge')),
    resource_id   TEXT NOT NULL,
    access        TEXT NOT NULL CHECK (access IN ('allowed','denied')),
    source_store  TEXT NOT NULL CHECK (source_store IN ('qdrant','neo4j'))
);
CREATE INDEX audit_events_log_idx ON audit_events(log_id);
CREATE INDEX audit_events_resource_idx ON audit_events(resource_type, resource_id);
CREATE INDEX audit_events_access_idx ON audit_events(access);

-- =========================================================================
-- SEED: базовые роли (ACL-теги совпадают с roles.name — ADR-003 §4.2)
-- =========================================================================

INSERT INTO roles (name, description) VALUES
    ('employee', 'Базовый доступ сотрудника'),
    ('finance',  'Доступ к финансовым документам'),
    ('hr',       'Доступ к HR-документам'),
    ('admin',    'Полный доступ, служебные функции'),
    ('viewer',   'Только просмотр публичных документов')
ON CONFLICT (name) DO NOTHING;
