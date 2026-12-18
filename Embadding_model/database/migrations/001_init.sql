-- =============================================================================
-- Migration 001 — initial schema for ai_memory database
-- Embadding Model project · PostgreSQL 16 + pgvector 0.6
-- Idempotent: safe to re-run on a fresh database.
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- ---------------------------------------------------------------- users ----
CREATE TABLE IF NOT EXISTS users (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    display_name  TEXT NOT NULL DEFAULT 'piyush',
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ------------------------------------------------------- agent profiles ----
CREATE TABLE IF NOT EXISTS agent_profiles (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id       UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    profile_name  TEXT NOT NULL,                -- Hermes profile, e.g. 'embadding-model'
    hermes_home   TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (user_id, profile_name)
);

-- ------------------------------------------------------------- projects ----
CREATE TABLE IF NOT EXISTS projects (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id       UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    project_key   TEXT NOT NULL,                -- 'general', 'desktop_as_server', ...
    display_name  TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (user_id, project_key)
);

-- -------------------------------------------- embedding model versions ----
-- Distinct vector spaces; never mix embeddings across active model versions.
CREATE TABLE IF NOT EXISTS embedding_model_versions (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    model_name      TEXT NOT NULL,              -- service alias, e.g. 'qwen-embedding'
    model_file      TEXT NOT NULL,
    gguf_sha256     TEXT,
    dimensions      INT  NOT NULL,
    pooling         TEXT NOT NULL DEFAULT 'last',
    quantization    TEXT,
    context_length  INT,
    is_active       BOOLEAN NOT NULL DEFAULT false,
    registered_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    deactivated_at  TIMESTAMPTZ
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_embmv_active
    ON embedding_model_versions (is_active) WHERE is_active;

-- -------------------------------------------------------- conversations ----
CREATE TABLE IF NOT EXISTS conversations (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id            UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    profile_id         UUID NOT NULL REFERENCES agent_profiles(id) ON DELETE CASCADE,
    project_id         UUID REFERENCES projects(id) ON DELETE SET NULL,
    hermes_session_id  TEXT,                    -- Hermes session identifier
    platform           TEXT,                    -- desktop / cli / telegram / ...
    title              TEXT,
    started_at         TIMESTAMPTZ,
    last_message_at    TIMESTAMPTZ,
    message_count      INT NOT NULL DEFAULT 0,
    memory_enabled     BOOLEAN NOT NULL DEFAULT true,   -- session opt-out switch
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_conversations_profile ON conversations (profile_id);
CREATE INDEX IF NOT EXISTS ix_conversations_session ON conversations (hermes_session_id);

-- ------------------------------------------------------------- messages ----
CREATE TABLE IF NOT EXISTS messages (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id   UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    hermes_message_id TEXT,
    turn_index        INT,
    role              TEXT NOT NULL CHECK (role IN ('user','assistant','system','tool')),
    content           TEXT,                     -- original text where permitted
    content_hash      TEXT NOT NULL,
    tool_call_id      TEXT,                     -- links tool result to its call
    source            TEXT NOT NULL DEFAULT 'chat',  -- chat | manual | import
    index_suppressed  BOOLEAN NOT NULL DEFAULT false, -- set by forget ops
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at        TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_messages_conversation ON messages (conversation_id, turn_index);
CREATE INDEX IF NOT EXISTS ix_messages_hash ON messages (content_hash);

-- ------------------------------------------------------ message chunks ----
CREATE TABLE IF NOT EXISTS message_chunks (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    message_id     UUID NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    chunk_index    INT NOT NULL,
    chunk_text     TEXT NOT NULL,
    token_estimate INT,
    start_offset   INT,
    end_offset     INT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (message_id, chunk_index)
);

-- ----------------------------------------------------------- embeddings ----
-- Vector space pinned to embedding_model_versions; 1024 dims (Qwen3-Embedding-0.6B).
CREATE TABLE IF NOT EXISTS embeddings (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    chunk_id           UUID NOT NULL REFERENCES message_chunks(id) ON DELETE CASCADE,
    model_version_id   UUID NOT NULL REFERENCES embedding_model_versions(id),
    vector             vector(1024) NOT NULL,
    content_hash       TEXT NOT NULL,           -- incremental indexing / dedup
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (chunk_id, model_version_id)
);
-- HNSW cosine index (pgvector 0.6 supports vector_cosine_ops).
CREATE INDEX IF NOT EXISTS ix_embeddings_hnsw
    ON embeddings USING hnsw (vector vector_cosine_ops);

-- Full-text search on chunks ('simple' config: no stemming, multilingual-safe).
ALTER TABLE message_chunks ADD COLUMN IF NOT EXISTS fts tsvector
    GENERATED ALWAYS AS (to_tsvector('simple', chunk_text)) STORED;
CREATE INDEX IF NOT EXISTS ix_chunks_fts ON message_chunks USING gin (fts);
-- Trigram index for exact/identifier-style keyword search.
CREATE INDEX IF NOT EXISTS ix_chunks_trgm ON message_chunks USING gin (chunk_text gin_trgm_ops);

-- -------------------------------------------------- long-term memories ----
CREATE TABLE IF NOT EXISTS long_term_memories (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                 UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    profile_id              UUID NOT NULL REFERENCES agent_profiles(id) ON DELETE CASCADE,
    project_id              UUID REFERENCES projects(id) ON DELETE SET NULL,
    category                TEXT NOT NULL,      -- user_identity | preferences | hardware | ...
    fact_text               TEXT NOT NULL,
    importance              REAL NOT NULL DEFAULT 0.5,
    confidence              REAL NOT NULL DEFAULT 0.8,
    source                  TEXT NOT NULL DEFAULT 'extraction',  -- extraction | manual | conversation
    source_message_id       UUID REFERENCES messages(id) ON DELETE SET NULL,
    source_conversation_id  UUID REFERENCES conversations(id) ON DELETE SET NULL,
    provenance              JSONB NOT NULL DEFAULT '{}',
    valid_from              TIMESTAMPTZ NOT NULL DEFAULT now(),
    valid_until             TIMESTAMPTZ,        -- NULL = no expiration
    superseded_by           UUID REFERENCES long_term_memories(id) ON DELETE SET NULL,
    is_current              BOOLEAN NOT NULL DEFAULT true,
    last_accessed_at        TIMESTAMPTZ,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at              TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_memories_profile ON long_term_memories (profile_id) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS ix_memories_category ON long_term_memories (category) WHERE deleted_at IS NULL;

CREATE TABLE IF NOT EXISTS memory_embeddings (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    memory_id         UUID NOT NULL REFERENCES long_term_memories(id) ON DELETE CASCADE,
    model_version_id  UUID NOT NULL REFERENCES embedding_model_versions(id),
    vector            vector(1024) NOT NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (memory_id, model_version_id)
);
CREATE INDEX IF NOT EXISTS ix_memory_embeddings_hnsw
    ON memory_embeddings USING hnsw (vector vector_cosine_ops);

ALTER TABLE long_term_memories ADD COLUMN IF NOT EXISTS fts tsvector
    GENERATED ALWAYS AS (to_tsvector('simple', fact_text)) STORED;
CREATE INDEX IF NOT EXISTS ix_memories_fts ON long_term_memories USING gin (fts);

-- ------------------------------------------------- memory revisions -------
-- Fact-change audit: superseded facts stay queryable as history, never
-- returned as current (is_current=false + superseded_by chain).
CREATE TABLE IF NOT EXISTS memory_revisions (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    memory_id         UUID NOT NULL REFERENCES long_term_memories(id) ON DELETE CASCADE,
    previous_fact_text TEXT,
    new_fact_text     TEXT,
    change_reason     TEXT,
    changed_by        TEXT NOT NULL DEFAULT 'system',
    changed_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_revisions_memory ON memory_revisions (memory_id);

-- ------------------------------------------------ conversation summaries --
CREATE TABLE IF NOT EXISTS conversation_summaries (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id   UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    profile_id        UUID NOT NULL REFERENCES agent_profiles(id) ON DELETE CASCADE,
    summary_text      TEXT NOT NULL,
    covers_from_turn  INT,
    covers_to_turn    INT,
    token_estimate    INT,
    incremental       BOOLEAN NOT NULL DEFAULT true,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_summaries_conversation ON conversation_summaries (conversation_id);

-- -------------------------------------------------- background jobs -------
CREATE TABLE IF NOT EXISTS background_jobs (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_type      TEXT NOT NULL,               -- index_chunk | extract_memories | summarize
    status        TEXT NOT NULL DEFAULT 'pending'
                  CHECK (status IN ('pending','running','done','failed')),
    payload       JSONB NOT NULL DEFAULT '{}',
    attempts      INT NOT NULL DEFAULT 0,
    max_attempts  INT NOT NULL DEFAULT 3,
    last_error    TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_jobs_status ON background_jobs (status, created_at);

-- ----------------------------------------------------- schema versions ----
CREATE TABLE IF NOT EXISTS schema_migrations (
    version      INT PRIMARY KEY,
    filename     TEXT NOT NULL,
    applied_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    checksum     TEXT
);