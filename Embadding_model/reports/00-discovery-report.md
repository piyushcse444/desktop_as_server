# Discovery Report — Embadding Model Project

Date: 2026-12-17 · Author: embadding-model agent · Status: COMPLETE

This report records everything verified (by direct inspection, not assumption)
before implementation began. All later phases build on these facts.

---

## 1. Hermes Desktop / backend (Windows laptop)

| Item | Value | Verified by |
|---|---|---|
| Hermes Agent version | v1.0.4 (2026.9.24), stable, commit 3158e0779add | `hermes --version` |
| Install method | git, source at `C:\Users\Piyush Kumar\AppData\Local\hermes\hermes-agent` | `hermes --version` |
| Python (Hermes) | 3.14.9 | `hermes --version` |
| Active profile | `embadding-model` | `$HERMES_HOME` |
| HERMES_HOME | `C:\Users\Piyush Kumar\AppData\Local\hermes\profiles\embadding-model` | env |
| Config file | `$HERMES_HOME\config.yaml` (`_config_version: 59`) | read |
| Other profiles | add-subtitle, dasboard_ubuntu_windows_memory_usage, find_person | dir listing |
| User plugins installed | google, hermes-mobile-app-connector, qqbot, weixin (in `plugins.enabled`) | config |
| Built-in memory | ENABLED (MEMORY.md / USER.md store; memory_char_limit 2200, user_char_limit 1375, nudge_interval 10) | config |
| External memory provider | NONE (`memory.provider` unset) | config |
| Context engine | BUILT-IN `compressor` (`context.engine` unset) | config + source |
| Compression settings | enabled: true, threshold 0.50, target_ratio 0.20, protect_last_n 20, protect_first_n 3, max_attempts 3 | config |
| Model config | provider `custom:ai-desktop.local:8001`, base_url `http://ai-desktop.local:8001/v1`, api_mode `chat_completions`, `model.context_length: 250000`, default model alias `qwen` | config |
| Streaming | disabled (`streaming.enabled: false`) | config |
| Reasoning | `reasoning_effort: "high"` | config |
| Session persistence | `$HERMES_HOME/state.db` (SQLite + FTS5) + `sessions/` | dir + docs |
| Config precedence | `.env` secrets > config.yaml settings; profiles isolate config/skills/memory/sessions | docs + source |

### 1.1 Extension interfaces (verified in installed source)

**Context engines** (`agent/context_engine.py`, `plugins/context_engine/__init__.py`,
`agent/agent_init.py::_select_context_engine`):

- Selection: config key `context.engine` → bundled `plugins/context_engine/<name>/`
  → user dir `$HERMES_HOME/plugins/<name>/` (detected by heuristic: `__init__.py`
  contains `register_context_engine` or `ContextEngine`) → built-in compressor.
  User engines need NO `plugins.enabled` entry.
- `ContextEngine` ABC lifecycle: `on_session_start()` → per-response
  `update_from_response(usage)` → per-turn `should_compress()` / `compress()` →
  `on_session_end()` at real session boundaries.
- **`select_context(request_messages, *, conversation_messages, incoming_message,
  budget_tokens)` runs on EVERY provider request** (conversation_loop.py:1367,
  fail-open), independent of compression — this is the programmatic enforcement
  point for the latest-history policy. Returned list is request-only; the
  persisted session DB is untouched.
- `on_turn_complete(messages, usage)` — observes finished turns (indexing hook).
- `prune_tool_results_only()` — deterministic tool-result trimming.
- Token state fields the host reads: `last_prompt_tokens`, `context_length`,
  `threshold_tokens`, `threshold_percent`, `protect_first_n`, `protect_last_n`.
- `update_model(model, context_length, ...)` — called on model switch; engines
  recompute thresholds there (model-independent design point).
- `clone_for_agent()` — per-agent instance copying.

**Memory providers** (`agent/memory_provider.py`, `plugins/memory/__init__.py`):

- Selection: config key `memory.provider` (one external provider at a time);
  built-in memory always stays active alongside.
- User providers live in `$HERMES_HOME/plugins/<name>/` (bundled wins name
  collisions, so the provider name must be unique).
- `MemoryProvider` lifecycle: `initialize(session_id, hermes_home, platform,
  agent_context, ...)` → `system_prompt_block()` (static) / `prefetch(query,
  session_id)` (recall before each turn) / `sync_turn(user_content,
  assistant_content, session_id, messages, turn_author)` (persist completed
  turn, non-blocking) → `get_tool_schemas()` + `handle_tool_call()` →
  `shutdown()`.
- Optional hooks: `on_turn_start`, `on_session_end`, `on_session_switch`,
  `on_pre_compress`, `on_delegation`, `on_memory_write` (mirrors built-in
  memory writes), `get_config_schema`/`save_config` (setup wizard),
  `backup_paths`, profile lifecycle hooks.
- Everything handed to a provider passes Hermes' secret-scrub first.

**Plugin hooks** (registered via `ctx.register_hook`): `pre_api_request`,
`pre_llm_call`, `post_llm_call`, `post_tool_call`, `pre_tool_call`,
`on_tool_start`, `on_session_start`, `on_session_open`, `on_session_end`,
`post_compaction`, `pre_auxiliary_call`, `post_auxiliary_call`,
`pre_command`, `pre_gateway_dispatch`, `transform_*` family.

**Token counting**: no exact tokenizer in the request path;
`agent.model_metadata.estimate_tokens_rough()` /
`estimate_request_tokens_rough(messages, system_prompt, tools)` (character
heuristic incl. tool schemas) are the host's own estimates — reusable by our
plugins for budget math.

**Gateway hooks directory**: `$HERMES_HOME/hooks/<name>/` with `HOOK.yaml` +
`handler.py` is trusted by placement (not gated by plugins.enabled). Currently empty.

## 2. Ubuntu desktop (ai-desktop)

| Item | Value | Verified by |
|---|---|---|
| Hostname / user | ai-desktop / piyush | ssh |
| OS / kernel | Ubuntu 24.04 userland, Linux 7.0.0-44-generic | uname |
| CPU | AMD Ryzen 7 9700X, 8C/16T | spec + lspci |
| RAM | 30 GiB total, ~27 GiB available | free -h |
| Disk | `/` = /dev/nvme0n1p6, 229G total, **110G free** (root partition is not the full 1TB disk) | df |
| dGPU | RX 7900 XTX (NAVI31, PCI 0000:03:00.0) = Vulkan **GPU0** | vulkaninfo |
| iGPU | Ryzen integrated (device 0x13c0, PCI 0000:12:00.0) = Vulkan **GPU1**, heaps: **5.24 GiB deviceLocal + 10.49 GiB host/shared** | vulkaninfo |
| Vulkan | Mesa RADV 25.2.8, Vulkan 1.4.318 API; llvmpipe = GPU2 | vulkaninfo, dpkg |
| llama.cpp | b13358 (commit 08c00f2be, 1.1.1-dev) built with Vulkan at `~/model_learning/engines/llama.cpp` | git + --version |
| Main LLM | `run_llama.sh`: llama-server Qwen4-35B-A3B-abliterated-UD-IQ4_XS (2-part GGUF IQ4_XS) + mmproj-BF16, `--alias qwen --device Vulkan0 -ngl auto -c 250000 -np 1 --spec-type draft-mtp --jinja --host ai-desktop.local --port 8001` | run_llama.sh + ps |
| Main LLM runtime | Manual terminal session (pts/2), **no systemd service**; RSS ~22 GB | ps |
| Main LLM API | http://ai-desktop.local:8001/v1 (binds 10.211.15.227:8001) | ss + config |
| PostgreSQL | **NOT installed** (no psql, service inactive) | which/systemctl |
| pgvector | apt candidate `postgresql-16-pgvector` 0.6.0-1ubuntu0.1 | apt-cache |
| sudo | password required (no NOPASSWD) — **blocker for apt install** | sudo -n |
| Python | system 3.12.3; venv `~/model_learning/.venv` (3.12.3) with huggingface_hub 2.7.0 + `hf` CLI | venv check |
| Ports in use | 8001 (LLM), 8081, 80 (http), 22 (ssh), 631 (cups), 53 | ss |
| Ports free | **8002, 8003, 5432, 5050** | ss |
| Other software | Strata terminal installer (unrelated); ComfyUI expected on 8188 (not currently running) | dir scan |

### 2.1 Effective main-LLM context capacity

- llama.cpp slot config: `-c 250000 -np 1` → **250,000 tokens per slot**.
- Hermes config declares `context_length: 250000` — consistent.
- Usable capacity for history must additionally reserve: output generation,
  tool schemas (~50+ tools ≈ 20-30K tokens by Hermes' own estimate), chat
  template/system prompt overhead, and multimodal (mmproj) costs.
- → The context engine must compute `history_budget = context_length −
  (tools + system + output_reserve + safety)` and cap at 150K per policy.

## 3. AI-System-Monitor dashboard (Windows)

| Item | Value |
|---|---|
| Location | `C:\Users\Piyush Kumar\AI-System-Monitor\` (desktop shortcut .lnk resolved) |
| Runtime | stdlib `http.server` ThreadingHTTPServer, `pythonw.exe` from its own `.venv`, PID observed on 127.0.0.1:5050 |
| Files | app.py (490 lines), collector_linux.py (SSH collector), static/, assets/, requirements.txt, start.bat, install-shortcut.ps1 |
| Data sources | SSH collector → Ubuntu (GPU/RAM/disk via sysfs), HTTP probes → llama.cpp :8001, ComfyUI :8188 |
| Design | fault-tolerant per-source; 3s poll; 400-sample history; localhost-only bind |
| Edit plan | Backup dir first; ADD a memory/embedding section (new probe targets: :8002 embedding, :8003 memory service, PostgreSQL stats over SSH). Preserve all existing behavior. |

## 4. Embedding model verification

| Item | Value |
|---|---|
| Repository | `Qwen/Qwen3-Embedding-0.6B-GGUF` — **official Qwen org** on Hugging Face |
| File | `Qwen3-Embedding-0.6B-Q8_0.gguf` |
| Size | 639,150,592 bytes (639 MB) |
| SHA256 | `06507c7b42688469c4e7298b0a1e16deff06caf291cf0a5b278c308249c3e439` (HF-stated; verify after download) |
| Architecture | qwen3 (28 layers), context_length 32768, embedding_length **1024** |
| Pooling | `pooling_type = 3` → **last-token pooling** (`--pooling last`) |
| License | Apache-2.0 |
| Instruction format | instruction-aware; query side: `Instruct: <task description>\nQuery: <query>` (docs recommend English instructions) |
| MRL | supports custom output dims 32–1024 (we use full 1024) |
| llama.cpp server recipe | `llama-server -m model.gguf --embedding --pooling last -ub 8192` (from official model card) |
| Download target | `~/model_learning/models/gguf/embedding/` (started 2026-12-17, hf CLI from project venv) |

## 5. SSH access (Windows → Ubuntu)

- Key: `~/.ssh/id_ed25519_ai_desktop` (ed25519), user `piyush@ai-desktop.local`.
- Works non-interactively (BatchMode). No `~/.ssh/config` exists — one may be
  added for convenience (additive only).
- Known intermittent mDNS resolution failure of `ai-desktop.local` observed
  once; IP fallback 10.211.15.227 available.

## 6. Decisions locked in by discovery

1. **Integration mechanism**: custom **context engine plugin** (enforces the
   latest-history policy via `select_context()` on every request +
   `compress()` with rolling summaries) + custom **memory provider plugin**
   (archive via `sync_turn`, recall via `prefetch`, tools for
   remember/forget/search/show). Both registered through verified config keys
   (`context.engine`, `memory.provider`), no core-source edits.
2. **Embedding device**: `--device Vulkan1` (iGPU) for the embedding server —
   GPU0 stays reserved for the main LLM. To be confirmed by benchmark.
3. **Memory service**: FastAPI (or stdlib) on Ubuntu 127.0.0.1:8003; Windows
   reaches it via SSH tunnel. PostgreSQL 16 + pgvector 0.6.0 (apt) on
   127.0.0.1:5432, DB `ai_memory`, restricted app user.
4. **Vector space**: 1024-dim, cosine distance; `embedding_model_versions`
   table + re-embedding migration path for future model changes.
5. **No coupling to the main LLM**: everything keys off `context.engine` /
   provider-agnostic OpenAI-compatible calls; `update_model()` re-derives
   budgets when the model changes.

## 7. Open items / blockers

| # | Item | Blocking? |
|---|---|---|
| 1 | sudo password for `apt install postgresql-16 postgresql-16-pgvector` | YES — Phase 4 (asked user) |
| 2 | Download completion + SHA256 verification | No (running) |
| 3 | Gateway restart needed to activate new plugins (coordinate with user) | Later phase |