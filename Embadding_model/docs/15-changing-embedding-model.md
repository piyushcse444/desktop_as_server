# 15 — Changing the embedding model

## Purpose

Replace the embedding model (e.g. Qwen3-Embedding-0.6B → a larger or newer
one) with **no downtime for chat** and no mixed vector spaces.

## Why model versions exist

Every embedding row carries `model_version_id` → `embedding_model_versions`
(name, quantization, `is_active`). All vector queries filter to the ACTIVE
version, so two models' vectors can coexist without ever being compared.
This is the re-embedding/migration strategy the spec requires.

## Procedure (zero-downtime)

1. **Download the new GGUF** to
   `~/model_learning/models/gguf/embedding/` (verify SHA256 if published).
2. **Register + activate the new version** — easiest via a second server or
   by swapping the model file and restarting, then letting the service's
   `ensure_model_version_registered()` record it. Concretely:
   ```bash
   # edit embedding.env MODEL_PATH / alias, then:
   ssh ai-desktop 'systemctl --user restart ai-embedding'
   ```
   The memory service registers the running model automatically on first
   store/search (`embedding_model_versions`), marking it active.
3. **Re-embed in the background** (old version stays queryable until you
   flip): for each old embedding row, embed the source text with the new
   model and insert with the new `model_version_id`. Chunk text is stored,
   so this is a pure batch job:
   ```sql
   -- inventory what needs re-embedding
   SELECT count(*) FROM message_chunks mc
   LEFT JOIN embeddings e ON e.chunk_id = mc.id
     AND e.model_version_id = (SELECT id FROM embedding_model_versions WHERE is_active);
   ```
   (A helper script can iterate `background_jobs`-style; volumes here are
   small — thousands of chunks at most.)
4. **Flip `is_active`** to the new version once re-embedding completes:
   ```sql
   UPDATE embedding_model_versions SET is_active = false WHERE model_name = '<old>';
   UPDATE embedding_model_versions SET is_active = true  WHERE model_name = '<new>';
   ```
5. **Verify** retrieval quality with the round-trip + acceptance suites,
   then (optionally) delete the old version's embeddings:
   ```sql
   DELETE FROM embeddings     WHERE model_version_id = <old>;
   DELETE FROM memory_embeddings WHERE model_version_id = <old>;
   ```

## Dimension changes

If the new model has a different dimension (e.g. 1024 → 1536), the `vector`
columns must match. Options:
- new column + backfill + rename (safest), or
- recreate tables from `001_init.sql` with the new dimension and re-import
  from a pre-switch `backup_memory.ps1` dump.

## Verification

```powershell
.\scripts\windows\test_embedding.ps1        # dims/norm/similarity
ssh ai-desktop '.../test_memory_roundtrip.py'   # recall still works
```

## What never needs rebuilding

- The main LLM (doc 14) — unrelated axis.
- Conversations/messages/memories text — only the vector columns change.