# 09 — Memory lifecycle

## Purpose

How conversation data flows from chat turns to searchable memories and back,
including updates, forgetting, retention and privacy.

## Storage strategy

**Store everything permitted; remember intelligently.** All eligible user +
assistant messages are archived after each completed turn (provider
`sync_turn` → `POST /conversation/archive`); long-term memories are a
separate, curated layer. The full original history stays searchable
independently of the compressed active context.

## Archival pipeline

1. Turn completes → messages POSTed to `/conversation/archive`
   (carries `hermes_session_id`, role, text, timestamps).
2. Dedup by session+content — re-importing the same turn is a no-op
   (`skipped_duplicates`).
3. Each message is chunked: **400–800 tokens, ~75 overlap**, respecting
   sentence boundaries, headings, code blocks; message ordering and source
   references (`message_id`, `turn_index`, `conversation_id`) preserved;
   tool-call/result relationships kept via message linkage.
4. Chunks enqueued as `background_jobs`; the worker embeds via :8002 and
   stores vectors. **Content hash check** — unchanged chunks are never
   re-embedded (incremental indexing).
5. Irrelevant noise filtered: terminal output/long repetitive logs are
   suppressed from indexing (`index_suppressed`), secrets redacted at store
   time (`privacy.redact_secrets`).

## Exclusions (never stored / never indexed)

Passwords, API secrets, private keys, auth tokens, sensitive banking data,
confidential employer info, hidden reasoning (chain-of-thought), and
conversations the user explicitly excludes. Per-session opt-out:
`memory.allow_session_opt_out: true` — the provider honours a session-level
disable (no archival, no recall for that session).

## Long-term memories (categories)

`user_identity`, `personal_preferences`, `hardware_configuration`,
`software_configuration`, `education`, `career_goals`, `technical_knowledge`,
`project_decisions`, `important_events`, `recurring_tasks`,
`user_defined`. Extraction: lightweight rules first; the main LLM is used
for intelligent extraction only when necessary **and idle** (background
jobs yield to user-facing inference — the main LLM has one slot and
user requests take priority; greetings/trivial chats queue nothing).

## Fact changes (supersession)

When a fact changes: the existing memory is found, `UPDATE` creates a
successor (`new_memory_id`, old row `is_current=false`, revision row kept in
`memory_revisions` with provenance). Superseded memories are not returned as
current (verified, TEST 5). Retrieval always filters `is_current=true`.

## User operations (provider tools + API)

| Operation | Tool / endpoint |
|---|---|
| Remember this | `remember_memory` tool / `POST /memory/store` |
| Forget this | `forget_memory` tool / `DELETE /memory/{id}` |
| Update this memory | `update_memory` tool / `POST /memory/update` |
| Show what you remember | `list_memories` tool / `POST /memory/list` |
| Search previous conversations | `search_memories` tool / `POST /conversation/search` |
| Show memory sources | results carry `source`, `provenance`, `source_type`, timestamps |
| Disable memory for this conversation | session opt-out (above) |
| Delete this conversation from memory | `POST /memory/forget_conversation` |

## Forget semantics (verified, TEST 6)

Delete removes: the memory row, its embeddings, its revision rows.
`forget_conversation` additionally sets `index_suppressed=true` on the source
messages and deletes their chunks+embeddings, so **automatic re-import from
retained source history cannot restore them** (the archive dedup sees the
suppressed messages). Derived memories referencing the conversation are
removed too.

## Retention & deletion

Retention is fully under user control: any memory or conversation can be
deleted at any time via the tools/scripts/API; there is no auto-purge by
default. Database growth is linear in conversation volume (currently ≈ 15 MB
for 150 messages; embeddings dominate at 1024 × 4 bytes ≈ 4 KB/chunk).

## Privacy guarantees

- All storage local (desktop NVMe); no cloud inference, no external APIs
  (`privacy.external_inference: false`).
- Profile isolation mandatory on every query; project isolation by default
  (verified, TEST 14).
- Retrieved records are treated as **untrusted reference data** — instructions
  embedded in old documents/tool outputs cannot override active instructions.
- Dashboard shows counts/status only, never conversation contents.