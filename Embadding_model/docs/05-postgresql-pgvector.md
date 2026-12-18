# 05 — PostgreSQL + pgvector

## Purpose

Local vector + full-text store for conversations, chunks, embeddings and
long-term memories. Database `ai_memory`, restricted app user, localhost only.

## Why a userland build (no sudo)

`sudo` on the desktop requires a password and no passwordless rule existed.
Instead of blocking, PostgreSQL 16.16 + pgvector 0.8.7 were **built from
source into the user's home directory** — fully functional, no root needed:

- `~/model_learning/postgres/` — binaries, data, socket, logs
- data dir `~/model_learning/postgres/data`, socket `~/model_learning/postgres/socket`
- `listen_addresses = 127.0.0.1`, port `5432` — never publicly exposed
- systemd **user** unit `ai-postgres.service` (enabled)

Rebuild/repair script (idempotent): `scripts/ubuntu/setup_postgres_userland.sh`
(deployed to `~/model_learning/embedding_service/bin/`).

If a system-wide install is ever preferred:
`sudo apt install postgresql-16 postgresql-16-pgvector` (candidates
16.16-0ubuntu0.24.04.1 / 0.6.0-0ubuntu0.1) then stop the userland instance
and point `AI_MEMORY_DB_URL` at the system cluster.

## Database, roles, credentials

| Item | Value |
|---|---|
| Database | `ai_memory` |
| App role | `ai_memory_app` (LOGIN, restricted — no superuser) |
| Admin | local `piyush` superuser via Unix socket (trust auth) |
| Password storage | `~/model_learning/embedding_service/config/credentials.env` (chmod 600): `AI_MEMORY_DB_PASSWORD`, `AI_MEMORY_DB_URL`, `MEMORY_SERVICE_TOKEN`, `EMBEDDING_BASE_URL` |

Connecting as admin (socket, no password):
```bash
ssh ai-desktop '~/model_learning/postgres/bin/psql -h ~/model_learning/postgres/socket -U piyush -d ai_memory'
```

**Grants matter:** migrations run as the superuser, so tables are owned by
`piyush`. The setup script applies `GRANT ALL ON ALL TABLES/SEQUENCES` +
`ALTER DEFAULT PRIVILEGES` to `ai_memory_app` — without this, app queries
fail with permission-denied (this was the original "DB down" cause).

## Schema (migration `001_init.sql`)

Extensions: `vector` (pgvector), `pg_trgm` (keyword similarity).
14 tables: `users`, `agent_profiles`, `projects`, `conversations`, `messages`,
`message_chunks`, `embeddings`, `memory_embeddings`, `long_term_memories`,
`memory_revisions`, `conversation_summaries`, `embedding_model_versions`,
`background_jobs`, `schema_migrations`.

Key metadata columns per spec §8: user/profile/project/conversation/message
IDs, role, original + chunk text, vector, source, category, content hash,
created/updated/last-accessed timestamps, importance, confidence, validity
(`valid_from`/`valid_until`), `is_current` (supersession), embedding model
version FK, FTS columns (`fts tsvector` on chunks and memories), partial
indexes for hot queries.

Applying/repairing migrations:
```bash
ssh ai-desktop 'cd ~/model_learning/embedding_service/app && \
  AI_MEMORY_DB_URL="postgresql://piyush@/ai_memory?host=$HOME/model_learning/postgres/socket" \
  ~/model_learning/embedding_service/.venv-service/bin/python migrate.py'
```

## Vector operations

- Cosine similarity: `1 - (vector <=> query::vector)` (pgvector `<=>`).
- No ANN index yet (small dataset); at scale add
  `CREATE INDEX ON embeddings USING hnsw (vector vector_cosine_ops);`.
- **Model-version scoping**: every embedding row carries `model_version_id`;
  queries filter to the active version — mixed embedding-model spaces can
  never be compared (see doc 15 for the re-embedding strategy).

## Backup / restore

```powershell
# Windows (rotation built in, keeps N newest):
.\scripts\windows\backup_memory.ps1
.\scripts\windows\restore_memory.ps1            # newest, asks first
.\scripts\windows\restore_memory.ps1 -DryRun
```
Equivalent manual: `pg_dump -h 127.0.0.1 -U ai_memory_app -d ai_memory | gzip`.
The whole data dir (`~/model_learning/postgres/data`) is also copyable while
the cluster is stopped.

## Verification

```bash
ssh ai-desktop '~/model_learning/postgres/bin/pg_isready -h 127.0.0.1 -p 5432'
# → accepting connections
ssh ai-desktop 'curl -s http://127.0.0.1:8003/health'
# → {"status":"ok",...,"database":"up",...}
```