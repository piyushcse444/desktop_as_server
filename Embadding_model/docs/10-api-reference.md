# 10 — API reference (memory service, :8003)

Base URL (from the desktop): `http://127.0.0.1:8003`. From Windows via
tunnel: `http://127.0.0.1:8003` (same port, forwarded).
Auth: `Authorization: Bearer <token>` on every endpoint except `/health`.
All bodies JSON. Errors: structured (`detail`), 401 auth, 404 not found,
422 validation.

## GET /health — liveness (no auth)

```json
{"status":"ok","version":"1.0.0","database":"up","embedding":"up"}
```
`status` is `degraded` when the DB or embedding backend is down (service
still functional; chat unaffected).

## GET /stats — counters

`database_size_bytes, conversations, messages, chunks, embeddings,
long_term_memories, summaries, pending_jobs, failed_jobs, embedding{...}`.
Nulls when the DB is down (fast-fail, ~6 ms).

## GET /context/policy — active policy

Returns the deployed policy + `policy_file` path. Hot-reloads on file mtime
change (no restart needed).

## GET /embedding/status — backend status

`reachable, base_url, models, dimensions, context_length, quantization,
active_model_version_id, database`.

## GET /debug/db — diagnostics

Masked DB URL + a live `SELECT 1, current_user, inet_server_addr()` result
or the real exception. Useful when `/health` says down.

## POST /memory/store

```json
{"profile":"embadding-model","fact_text":"The user's favorite editor is Helix.",
 "category":"personal_preferences","importance":0.8,"confidence":0.9,
 "source":"user","project":"general","provenance":{}}
```
→ `{"memory_id":"<uuid>","embedded":true,"category":"…"}`. Secrets redacted
at store time when `privacy.redact_secrets` is true.

## POST /memory/search

```json
{"profile":"embadding-model","query":"which text editor does the user like",
 "limit":5,"categories":null,"project":null,
 "exclude_hashes":["<content-hash>"],"source_filter":null}
```
Hybrid: pgvector cosine + PostgreSQL FTS + exact keyword (pg_trgm), RRF
fusion, recency/importance boosts, dedup. Results carry `text`, `score`,
`source_type` (`memory`|`chunk`), `memory_id`/`message_id`, `content_hash`,
timestamps, provenance. Failing legs degrade independently.

## POST /memory/update

```json
{"memory_id":"<uuid>","new_fact_text":"…Neovim…","reason":"user correction"}
```
→ `{"new_memory_id":"<uuid>","superseded_memory_id":"<uuid>"}` — old row
`is_current=false`, revision preserved.

## DELETE /memory/{id}

Soft-delete + remove embeddings/revisions →
`{"deleted":true,"embeddings_removed":1,"revisions_removed":1}`.

## POST /memory/list

```json
{"profile":"embadding-model","category":null,"project":"general","limit":20}
```
→ current (non-deleted) memories for the profile, newest first.

## POST /memory/forget_conversation

```json
{"profile":"embadding-model","hermes_session_id":"<id>","delete_source_messages":false}
```
Suppresses source messages (blocks re-import), deletes chunks+embeddings and
derived memories. `delete_source_messages:true` also removes the messages.

## POST /conversation/archive

```json
{"profile":"embadding-model","hermes_session_id":"<id>","project":"general",
 "title":"…","messages":[{"role":"user","content":"…"},{"role":"assistant","content":"…"}]}
```
→ `{"conversation_id":"<uuid>","archived":2,"skipped_duplicates":0,
"job_ids_enqueued":[…]}`. Chunking + embedding happen via background jobs.

## POST /conversation/search

Same shape as `/memory/search` but over message chunks (with
`conversation_id`, `role`, `turn_index` in results).

## POST /context/assemble

```json
{"profile":"embadding-model","hermes_session_id":"<id>","query":"…"}
```
→ `{summary, results[], policy{hybrid_search,max_tokens,max_results},
retrieved_tokens}` — the retrieval block the engine injects (budget-capped).

## PowerShell examples

```powershell
$tok = Get-Content D:\desktop_as_server\Embadding_model\config\local-secrets\memory_service_token.txt
Invoke-RestMethod http://127.0.0.1:8003/stats -Headers @{Authorization="Bearer $tok"}
Invoke-RestMethod -Method Post http://127.0.0.1:8003/memory/search `
  -Headers @{Authorization="Bearer $tok"} -ContentType application/json `
  -Body '{"profile":"embadding-model","query":"battery health","limit":3}'
```

## Ubuntu terminal examples

```bash
TOK=$(grep '^MEMORY_SERVICE_TOKEN=***' ~/model_learning/embedding_service/config/credentials.env | cut -d= -f2)
curl -s -H "Authorization: Bearer $TOK" http://127.0.0.1:8003/stats
```

Full executable examples: `tests/integration/test_memory_roundtrip.py` and
`tests/integration/test_acceptance_real.py` (both run green on this system).