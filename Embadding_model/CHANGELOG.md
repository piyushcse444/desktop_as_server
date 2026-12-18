# CHANGELOG.md

All notable changes to this project.

## [1.0.0] - 2026-12-17 — COMPLETE (acceptance 17/17 PASS)

### 2026-12-17
- Phase 0/1: Project scaffolding created; discovery report written.
- Verified embedding model repo (Qwen/Qwen3-Embedding-0.6B-GGUF, Q8_0,
  SHA256 06507c7b...e439); downloaded + verified on Ubuntu.
- Discovered Hermes integration points (context engine plugin + memory
  provider plugin + context.engine / memory.provider config keys).
- Phase 2: Embedding server deployed (:8002, systemd user unit, CPU-2T
  after benchmarking); test_embedding.py 16/16 PASS.
- Phase 3: GPU/CPU benchmark — FINAL CPU 2 threads (iGPU 3.2-15.6x slower);
  benchmarks/benchmark-summary.md + raw JSON.
- Phase 4: PostgreSQL 16.16 + pgvector 0.8.7 built from source WITHOUT sudo
  (userland, localhost-only, ai-postgres systemd unit); ai_memory DB,
  14-table migration, grants fixed, ai_memory_app role.
- Phase 5: Memory service (:8003) end-to-end — archiving, chunking,
  incremental embedding, hybrid retrieval (vector+FTS+keyword, RRF),
  supersession/revisions, background jobs, bearer auth; round-trip 12/12.
- Phase 6/7: Hermes plugins deployed + activated (hermes_memory_context
  engine enforcing the 150K-latest-history policy; hermes_local_memory
  provider with 4 tools + prefetch + fact extraction). config.yaml backed
  up; live-verified via real chats.
- Phase 8: 12 PowerShell management scripts (scripts/windows/) — all
  syntax- and runtime-validated.
- Phase 9: AI-System-Monitor "Memory & embedding" card (backup taken first;
  collector probes :8002/:8003/:5432; context-policy metrics from agent.log).
- Phase 10: Acceptance tests 17/17 PASS — reports/acceptance-tests.md.
- Phase 11: docs/01..18 + 3 config examples.
- Phase 12: reports/final-delivery-report.md.
- Bugfixes found during testing: memory_fts_search parameter order;
  db.py fast-fail cache poisoning on SQL bugs; hybrid_search per-leg
  isolation; memory_fts_search project filter; forget_conversation tuple
  unpacking; /context/policy mtime hot-reload; superuser-grant migration.
- Resolved: ai-embedding systemd unit orphan issue — killed orphan process,
  reset-failed, restarted cleanly. All three services now active and managed.
