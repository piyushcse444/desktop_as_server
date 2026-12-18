# 14 — Changing the main LLM

## Purpose

Swap the main model (e.g. a different Qwen version, a different family, a
bigger/smaller context) **without rebuilding the embedding database** and
with minimal configuration change. Verified by design (TEST 16: no foreign
key or table references the main LLM; vectors are keyed only to
`embedding_model_versions`).

## What the memory system depends on

| Dependency | Coupling |
|---|---|
| Embedding DB schema | none to the main LLM |
| Context engine | detects the new model's usable context at runtime (Hermes `model.context_length` + server config) |
| Budget maths | derives history budget from the detected context (doc 08 table) |
| Memory provider | no main-LLM coupling except optional idle-time fact extraction (it just calls whatever the provider endpoint is) |

## Procedure

1. **Start the new model** on the desktop (your existing workflow, e.g.
   edit `run_llama.sh` and restart it). Keep it on :8001 with the same API
   shape (OpenAI-compatible). Do not touch :8002/:8003/:5432.
2. **Update Hermes** to point at it:
   ```bash
   hermes config set model.context_length <new_usable_context>
   # and whatever your provider config uses for model id/base_url
   ```
   (These are your existing keys; the project does not own them.)
3. **Nothing else to rebuild.** The engine picks up the new context length
   on the next session start and recomputes budgets:
   - ≥250K context → history budget stays 150,000.
   - Smaller context → budget shrinks per the formula in doc 08
     (e.g. 64K → ≈36K). No migration, no re-embedding.
4. **Verify**:
   ```bash
   hermes chat -q "Reply with exactly one word: READY"
   grep hermes_memory_context "$LOCALAPPDATA/hermes/profiles/embadding-model/logs/agent.log" | tail -1
   # expect: engine model=<new> context_length=<new> history_budget=<computed>
   ```
   Plus `service_status.ps1` and one memory recall test.

## If you change the EMBEDDING model too

That's a different operation — see doc 15 (it requires re-embedding, but
the schema supports both model versions side by side during transition).

## Rollback

Point Hermes back at the old model/endpoint. Memory data is unaffected in
either direction.