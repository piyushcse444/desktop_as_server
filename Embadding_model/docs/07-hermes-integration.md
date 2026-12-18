# 07 — Hermes integration

## Purpose

How the memory infrastructure plugs into Hermes Desktop using only supported
extension mechanisms — no patched Hermes source.

## Mechanisms used (in the spec's preferred order)

1. **Custom context engine** (`context.engine` config key) — the official
   plugin interface; `select_context()` runs on **every** outgoing request,
   which is what lets the 150K-latest-history policy be enforced
   programmatically (not via compression triggers, AGENTS.md, or model
   goodwill).
2. **Custom memory provider** (`memory.provider` config key) — official
   plugin interface; lifecycle: `initialize` → `system_prompt_block` /
   `prefetch` / `sync_turn` per turn → tools → `shutdown`.
3. Built-in memory (MEMORY.md/USER.md) stays enabled and complementary; the
   provider adds vector recall + tools without duplicating built-in content.

## Installed plugins

| Plugin | Installed at | Source |
|---|---|---|
| `hermes_memory_context` | `$HERMES_HOME/plugins/hermes_memory_context/__init__.py` | `src/hermes_integration/hermes_memory_context/` |
| `hermes_local_memory` | `$HERMES_HOME/plugins/hermes_local_memory/__init__.py` | `src/hermes_integration/hermes_local_memory/` |

For profile `embadding-model`:
`C:\Users\Piyush Kumar\AppData\Local\hermes\profiles\embadding-model\plugins\`.

## Hermes config keys (the ONLY native keys this project sets)

```yaml
# $HERMES_HOME/config.yaml
context:
  engine: hermes_memory_context
memory:
  provider: hermes_local_memory
```

Set via `hermes config set context.engine hermes_memory_context` and
`hermes config set memory.provider hermes_local_memory`. Backup taken first:
`config.yaml.bak-embadding-20261217-094517`. Everything else (policy,
budgets, retrieval, privacy) lives in `config/context-policy.yaml` — the
custom schema, hot-reloaded, NOT native Hermes keys.

## Verification performed

- `hermes memory status` → provider installed ✓ / available ✓ / **active**.
- Real chat (`hermes chat -q …`) → agent.log shows:
  `Memory provider 'hermes_local_memory' registered (4 tools)`,
  `local memory provider initialized (profile=embadding-model, url=http://127.0.0.1:8003, context=primary)`,
  `Memory provider 'hermes_local_memory' activated`,
  `hermes_memory_context: engine model=qwen context_length=250000 history_budget=150000`.
- errors.log clean; tool calling / streaming / sessions unaffected.

## Plugin runtime requirements (Windows side)

- The provider reaches the memory service at `http://127.0.0.1:8003` — this
  requires the SSH tunnel (`scripts\windows\start_ssh_tunnels.ps1`). Without
  it the provider degrades gracefully (prefetch returns empty; chat works).
- Token: `config/local-secrets/memory_service_token.txt` (or env
  `EMBADDING_MEMORY_TOKEN`).
- The context engine reads the policy from the authoritative Windows copy
  `D:\desktop_as_server\Embadding_model\config\context-policy.yaml`
  (mtime hot-reload — edits apply on the next request, no restart).

## Other profiles / future agents

The plugins are per-profile installs (copy the two plugin dirs into another
profile's `$HERMES_HOME/plugins/` and set the same two config keys). The
policy file isolates profiles automatically: every memory/conversation row
carries `profile_id`; retrieval always filters by it (verified, TEST 14).
Subagents/auxiliary calls are not injected with personal history unless they
run under the same profile.

## Rollback

```bash
hermes config set context.engine ""        # or restore the backup:
cp $HERMES_HOME/config.yaml.bak-embadding-20261217-094517 $HERMES_HOME/config.yaml
```
Removing the plugin directories also disables the integration cleanly;
Hermes falls back to built-in compression + built-in memory. No data loss —
the database is independent of Hermes.