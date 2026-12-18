# 08 — Context management (the 150K policy)

## Purpose

Enforce, programmatically on every request: **keep the LATEST 150,000 tokens
of the current conversation** whenever model capacity permits; older history
stays searchable and is retrieved on demand.

## Where the logic lives

`hermes_memory_context` plugin → `select_context()`, invoked by Hermes on
every provider request (fail-open: any internal error returns the original
messages untouched, never a corrupted request).

## Policy file (authoritative)

`D:\desktop_as_server\Embadding_model\config\context-policy.yaml` — custom
schema (NOT native Hermes keys). Key sections:

```yaml
context_policy:
  enabled: true
  history:
    preferred_recent_tokens: 150000   # ← the policy number
    smaller_model_fraction: 0.57
    preserve_message_order: true
    preserve_tool_pairs: true
    preserve_latest_user_request: true
  retrieval: {enabled: true, hybrid_search: true, max_tokens: 15000, max_results: 20,
              exclude_active_history: true, deduplicate: true}
  summary:   {enabled: true, max_tokens: 8000, incremental: true}
  budgets:   {system_target: 5000, tools_target: 15000, document_target: 35000,
              output_reserve_target: 30000, safety_buffer_target: 4144}
  memory:    {archive_conversations: true, automatic_fact_extraction: true,
              background_processing: true, allow_session_opt_out: true}
  privacy:   {redact_secrets: true, isolate_profiles: true,
              isolate_projects_by_default: true, external_inference: false}
  fallback:  {allow_memory_service_failure: true, allow_keyword_search: true,
              allow_chat_without_embeddings: true}
```

Every setting is documented inline in the file itself. The deployed copy on
Ubuntu (`~/model_learning/embedding_service/config/context-policy.yaml`)
feeds the memory service's `/context/policy` + `/context/assemble`; the
Windows copy feeds the engine. **Hot-reload:** the engine and the service
both re-read on mtime change — editing `preferred_recent_tokens` changes
actual runtime behaviour on the next request (verified, TEST 15). No
restart needed; `systemctl --user restart ai-memory-service` is the
documented fallback procedure if a schema change ever requires it.

## Budget maths (verified against the spec's examples)

History budget = `preferred_recent_tokens` (150,000) capped by available
space; output reserve scales for small models:
`min(output_reserve_target, max(8000, context_length × 0.25))`.

| Model context | History budget | Spec target |
|---|---|---|
| 64K | 36,480 | ~36K ✓ |
| 128K | 72,960 | ~75K ✓ |
| 192K | 109,439 | ~112K ✓ |
| 250K / 256K / 512K / 1M | 150,000 | up to 150K ✓ |

## Selection algorithm (per request)

1. Detect actual usable context (runtime config, not theoretical max).
2. Compute history budget; if the conversation already fits **and** the
   change would be small → return `None` (hysteresis — no needless cache
   break).
3. Otherwise select from the NEWEST backwards until the budget is reached,
   preserving: chronological order, complete tool-call/tool-result groups,
   the latest user request, the system prompt (never blindly truncated),
   active task objectives/constraints (kept via the preserved head window +
   rolling summaries).
4. If over the hard limit after selection, drop in order: redundant
   retrieved chunks → optional documents → optional summaries → older
   history; always keep required instructions + active tool groups +
   generation reserve. If it still cannot fit → clear diagnostic (no silent
   corruption).
5. Inject retrieved memories (hybrid search results, untrusted reference
   data — embedded instructions in old records cannot override active
   instructions) + rolling summaries of archived history.

## Evidence

- Synthetic suite (`tests/unit/test_context_engine.py`, ALL PASS):
  265-msg / ~202K-token conversation → 196 msgs / ~150,109 tokens selected;
  18 tool groups intact; 64K hard-limit fit 56,710 ≤ 64,000; small
  conversation → `None`.
- Live: engine logs `context_length=250000 history_budget=150000`; this
  working session runs under it (turns archived: 150+ messages).

## KV-cache friendliness

Stable prefixes (system prompt + tools + oldest retained history) change as
little as possible: summaries replace evicted history incrementally, and
retrieval blocks are appended after the stable prefix where the integration
permits. Hysteresis avoids rebuilding the window every turn. (No claim of
measured speedup beyond the acceptance tests — prompt-cache hit ratios are
reported by llama-server itself if you want to benchmark.)