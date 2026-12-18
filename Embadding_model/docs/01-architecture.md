# 01 — Architecture

## Purpose

Local, private, production-quality embedding + long-term memory + context
management for the Hermes AI assistant. Everything runs on the user's own
hardware: no cloud inference, no paid APIs, no personal data leaving the LAN.

## System overview

```
┌────────────────────────── WINDOWS LAPTOP ──────────────────────────┐
│  Hermes Desktop (agent)                                            │
│   ├─ context.engine: hermes_memory_context   ← plugin             │
│   │    · enforces "latest 150K tokens" policy every request       │
│   │    · policy hot-reload (config/context-policy.yaml, mtime)    │
│   ├─ memory.provider: hermes_local_memory    ← plugin             │
│   │    · prefetch recall · turn archival · 4 memory tools         │
│   └─ built-in MEMORY.md/USER.md memory (unchanged, complementary) │
│                                                                    │
│  AI-System-Monitor (127.0.0.1:5050)                               │
│   └─ "Memory & embedding" card (status/counts/policy metrics)     │
│                                                                    │
│  scripts\windows\*.ps1  (start/stop/status/tests/backup/restore)  │
│  config\ (authoritative policy + secret templates)                │
└──────────────┬─────────────────────────────────────────────────────┘
               │ SSH (key auth, host alias `ai-desktop`)
               │ ssh -L 8002:127.0.0.1:8002 -L 8003:127.0.0.1:8003
┌──────────────▼────────────── UBUNTU DESKTOP (ai-desktop) ──────────┐
│  llama-server :8001  main LLM (Qwen4-35B-A3B IQ4_XS, Vulkan0)     │
│                    (untouched by this project)                     │
│                                                                    │
│  ai-embedding.service :8002                                       │
│   └─ llama-server + Qwen3-Embedding-0.6B-GGUF Q8_0 (CPU 2 threads)│
│      alias `qwen-embedding`, 1024-dim, ctx 8192                   │
│                                                                    │
│  ai-postgres.service :5432 (localhost only)                       │
│   └─ PostgreSQL 16.16 + pgvector 0.8.7, database `ai_memory`      │
│      user `ai_memory_app` (restricted)                            │
│                                                                    │
│  ai-memory-service.service :8003                                  │
│   └─ FastAPI memory service: store/search/update/forget,          │
│      conversation archive, hybrid retrieval, rolling summaries    │
└────────────────────────────────────────────────────────────────────┘
```

## Data flow

1. **Chat request** → Hermes builds messages → `hermes_memory_context`
   engine runs `select_context()` on EVERY request: keeps system prompt +
   latest ≤150K tokens of history (policy-driven), injects retrieved memories
   + rolling summaries, enforces the hard context limit with generation
   reserve, then sends to the main LLM (:8001).
2. **Turn completes** → memory provider archives the turn to the memory
   service (:8003) → chunking (400–800 tokens, ~75 overlap, sentence/heading/
   code-block aware) → embedding (:8002) → stored in PostgreSQL with content
   hash (unchanged chunks are never re-embedded).
3. **Recall** → provider prefetch runs hybrid search (pgvector cosine +
   PostgreSQL FTS + exact keyword, RRF fusion, recency/importance boosts,
   dedup, active-history exclusion) and injects top results as untrusted
   reference data.
4. **Durable facts** → lightweight rules + optional main-LLM extraction when
   idle; updates supersede old memories (revisions preserved).

## Components and locations

| Component | Runtime location | Source of truth |
|---|---|---|
| Context engine plugin | `$HERMES_HOME/plugins/hermes_memory_context/` | `src/hermes_integration/hermes_memory_context/` |
| Memory provider plugin | `$HERMES_HOME/plugins/hermes_local_memory/` | `src/hermes_integration/hermes_local_memory/` |
| Memory service | `~/model_learning/embedding_service/app/` | `src/memory_service/` |
| DB migration | `~/model_learning/embedding_service/migrations/` | `database/migrations/` |
| Embedding server | `~/model_learning/engines/llama.cpp` + `~/model_learning/models/gguf/embedding/` | scripts/ubuntu/ |
| PostgreSQL | `~/model_learning/postgres/` (userland build) | scripts/ubuntu/setup_postgres_userland.sh |
| Policy (authoritative) | — | `config/context-policy.yaml` (Windows) |
| Policy (deployed copy) | `~/model_learning/embedding_service/config/` | synced from Windows |

## Design principles

- **Model-independent**: nothing references the main LLM by name; context
  capacity is detected at runtime; the embedding DB is keyed to
  `embedding_model_versions` only (see doc 14/15).
- **Fail-open**: memory service down → chat works normally (no retrieval);
  embedding down → keyword-only retrieval; DB down → cached fast-fail,
  service stays responsive.
- **Private by default**: all services bind 127.0.0.1 on Ubuntu; Windows
  reaches them via SSH forwarding; secrets live in `config/credentials.env`
  (chmod 600) and `config/local-secrets/`, never in docs/source.
- **No privileged install required**: PostgreSQL is a user-owned source build
  (doc 05); all services are systemd *user* units.