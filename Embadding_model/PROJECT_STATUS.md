# PROJECT_STATUS.md

Last updated: 2026-12-17 — ALL 13 PHASES COMPLETE (acceptance 17/17 PASS)

## Current phase: COMPLETE — see reports/final-delivery-report.md

## Phase status

| Phase | Description | Status |
|---|---|---|
| 0 | Discovery (Hermes internals, Ubuntu infra, discovery report) | DONE (reports/00-discovery-report.md) |
| 1 | Project scaffolding (this directory) | DONE |
| 2 | Embedding model install — Qwen3-Embedding-0.6B Q8_0, SHA256 verified, :8002, systemd user service | DONE |
| 3 | GPU benchmark — FINAL: CPU 2 threads (iGPU 3.2-15.6x slower); see benchmarks/benchmark-summary.md | DONE |
| 4 | PostgreSQL 16.16 + pgvector 0.8.7 — userland build (no sudo), ai_memory DB, migrations, grants | DONE |
| 5 | Memory service — deployed, DB up, round-trip 12/12 PASS | DONE |
| 6 | Context engine — plugin deployed + active; synthetic suite ALL PASS | DONE |
| 7 | Hermes integration — context.engine + memory.provider set; live-verified | DONE |
| 8 | Windows management scripts — 12 scripts, all runtime-validated | DONE |
| 9 | AI-System-Monitor — "Memory & embedding" card live (collector + UI + engine metrics) | DONE |
| 10 | Acceptance tests — 17/17 PASS (reports/acceptance-tests.md) | DONE |
| 11 | Documentation (18 files + config examples) | DONE (docs/01..18 + 3 config examples) |
| 12 | Final delivery report | DONE (reports/final-delivery-report.md) |

## Key discovered facts (do not re-discover)

- Hermes Agent v1.0.4 (2026.9.24), git install at
  C:\Users\Piyush Kumar\AppData\Local\hermes\hermes-agent, Python 3.14.9.
- Active profile: embadding-model. HERMES_HOME =
  C:\Users\Piyush Kumar\AppData\Local\hermes\profiles\embadding-model
- Profile config: $HERMES_HOME/config.yaml (_config_version 59).
  model.provider "custom:ai-desktop.local:8001", base_url
  http://ai-desktop.local:8001/v1, model.context_length 250000, api_mode
  chat_completions. compression.enabled true, threshold 0.50, target_ratio
  0.20, protect_last_n 20, protect_first_n 3. Built-in memory enabled
  (MEMORY.md/USER.md), no external memory.provider, no context.engine set.
- Integration points (verified in installed source):
  - Context engine plugin: user dir $HERMES_HOME/plugins/<name>/ with
    ContextEngine subclass; selected by `context.engine` config key; NO
    plugins.enabled entry needed. `select_context()` runs on EVERY provider
    request (fail-open) — the enforcement point for the history policy.
    `on_turn_complete()` observes finished turns.
  - Memory provider plugin: user dir $HERMES_HOME/plugins/<name>/ subclassing
    MemoryProvider; selected by `memory.provider`. Lifecycle: initialize ->
    system_prompt_block / prefetch / sync_turn per turn -> tools -> shutdown.
  - Token estimation: agent.model_metadata.estimate_request_tokens_rough().
  - Sessions persist in $HERMES_HOME/state.db (SQLite + FTS5).
- Ubuntu (ai-desktop, user piyush, SSH key ~/.ssh/id_ed25519_ai_desktop):
  - llama.cpp b13358 (commit 08c00f2be) Vulkan build at
    ~/model_learning/engines/llama.cpp (build/bin/llama-server).
  - Main LLM: run_llama.sh -> llama-server Qwen4-35B-A3B-abliterated-UD-IQ4_XS
    --device Vulkan0 -ngl auto -c 250000 -np 1 --spec-type draft-mtp --jinja
    --host ai-desktop.local --port 8001. Manual terminal session (no systemd).
  - Vulkan devices: GPU0 = RX 7900 XTX (discrete, PCI 03:00.0),
    GPU1 = Ryzen iGPU (RADV, PCI 12:00.0; heaps: 5.24 GiB deviceLocal +
    10.49 GiB host/shared), GPU2 = llvmpipe.
  - PostgreSQL: NOT installed. apt candidates: postgresql-16 16.16,
    postgresql-16-pgvector 0.6.0. sudo requires a password (no NOPASSWD).
  - ~/model_learning/.venv has Python 3.12.3 + huggingface_hub 2.7.0 (hf CLI).
  - Ports free: 8002, 8003, 5432. In use: 8001 (LLM), 8081, 80, 22.
  - Disk: / has 110G free (229G partition; root is NOT the full 1TB).
  - iGPU shared-memory Vulkan allocation: verified 10.49 GiB host heap.
- Embedding model verified: Qwen/Qwen3-Embedding-0.6B-GGUF (official Qwen org),
  file Qwen3-Embedding-0.6B-Q8_0.gguf, 639,150,592 bytes,
  SHA256 06507c7b42688469c4e7298b0a1e16deff06caf291cf0a5b278c308249c3e439,
  arch qwen3, ctx 32768, emb dim 1024, pooling last (pooling_type 3),
  Apache-2.0, instruction-aware (Instruct: <task>\nQuery: <query> on query side).
- AI-System-Monitor: C:\Users\Piyush Kumar\AI-System-Monitor (Windows,
  stdlib http.server on 127.0.0.1:5050, PID varies; SSH collector to Ubuntu,
  probes llama 8001 + ComfyUI 8188). app.py 490 lines + collector_linux.py +
  static/. Backup before editing.

## Blockers

- None. All three services active and managed by systemd. Optional nicety:
  `sudo loginctl enable-linger piyush` for reboot auto-start without login.

## Completed since discovery

- reports/00-discovery-report.md written.
- Model downloaded + SHA256 verified (06507c7b...e439).
- test_embedding.py: 16/16 PASS (EN/HI/Hinglish/code/docs, dims, normalization).
- Benchmark 6 configs; decision CPU-2T documented (benchmarks/benchmark-summary.md).
- Management scripts + systemd user units deployed; ai-embedding active.
- Memory service v1.0.0 deployed (app/, migrations/, policy, credentials.env
  chmod 600); /health /stats /embedding/status verified; auth 401 verified.
- ~/.ssh/config created (host alias `ai-desktop` -> 10.211.15.227, key auth).
- PostgreSQL 16.16 + pgvector 0.8.7 built from source (userland), ai_memory
  DB + 14-table migration applied, grants fixed, ai-postgres systemd unit.
- Memory service end-to-end: store/recall/update-supersede/forget,
  conversation archive + async indexing jobs, hybrid retrieval (vector +
  FTS + keyword, RRF), profile/project isolation — round-trip 12/12 PASS.
- Hermes plugins deployed ($HERMES_HOME/plugins/): hermes_memory_context
  (150K latest-history engine, policy hot-reload, hysteresis, turn archival)
  + hermes_local_memory (4 tools, prefetch, durable-fact extraction).
  config.yaml: context.engine + memory.provider set (backup
  config.yaml.bak-embadding-20261217-094517). Live-verified via real chats.
- 12 PowerShell management scripts (scripts/windows/) — all syntax- and
  runtime-validated (status/stats/tests/backup/restore/tunnels).
- AI-System-Monitor: backup at AI-System-Monitor-backup-20261217; new
  "Memory & embedding" card (embedding/memory/postgres status + counts +
  context-engine metrics parsed from agent.log). Verified live on :5050.
- Acceptance tests 17/17 PASS — reports/acceptance-tests.md.
- Live session data flowing: 150+ messages archived, 160+ embeddings.

## Next action

1. ~~Phase 11~~ DONE — docs/01..18 + config examples written.
2. ~~Phase 12~~ DONE — reports/final-delivery-report.md.
3. Optional user-side: `sudo loginctl enable-linger piyush` for reboot
   auto-start of the three user services.
4. Optional: scheduled backups (Task Scheduler → backup_memory.ps1),
   historical conversation import (gated tests now pass).
