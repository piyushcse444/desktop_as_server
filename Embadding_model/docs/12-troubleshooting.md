# 12 — Troubleshooting

## First-line diagnostics

```powershell
# Windows
.\scripts\windows\service_status.ps1      # everything at a glance
.\scripts\windows\show_memory_stats.ps1   # memory service + policy
```
```bash
# Ubuntu
ssh ai-desktop 'systemctl --user status ai-postgres ai-embedding ai-memory-service --no-pager'
ssh ai-desktop 'curl -s http://127.0.0.1:8002/health; curl -s http://127.0.0.1:8003/health; curl -s http://127.0.0.1:8003/debug/db'
ssh ai-desktop 'tail -30 ~/model_learning/embedding_service/logs/memory-service.log'
```

## Common errors and fixes (all encountered during this project)

| Symptom | Cause | Fix |
|---|---|---|
| `/health` → `database: down`, but psql works | migrations ran as superuser; app role lacks grants | re-run `setup_postgres_userland.sh` (applies GRANT + default privileges), restart service |
| `password authentication failed for user "ai_memory_app"` | URL password ≠ role password | compare `AI_MEMORY_DB_PASSWORD` vs the URL in `credentials.env`; reset role password or regenerate URL |
| `syntax error at or near "["` | SQL built from a tuple (unpacking bug) | check f-string SQL construction; fixed in `forget_conversation` |
| `invalid input syntax for type uuid: "<query>"` | parameter order mismatch (placeholder appears twice) | match parameter list to placeholder order in the SQL text |
| searches return 0 results although rows exist | a retrieval leg raised and (before the fix) poisoned the 15 s fast-fail cache | SQL bugs no longer cache; check `[search] leg failed:` lines in the service log |
| `ssh: Could not resolve hostname ai-desktop.local` | mDNS flaky | use the `ai-desktop` alias (`~/.ssh/config` → 10.211.15.227) |
| `Host key verification failed` | stale known_hosts entry | `ssh-keygen -R 10.211.15.227`, re-add with `accept-new`, verify fingerprint `SHA256:uqXQ0939jv18Xv384170d0j05v20729556104826219` |
| Windows scripts: 401 on /stats | stale token file or wrong `$Script:ProjectRoot` | re-copy the token to `config/local-secrets/memory_service_token.txt`; `_common.ps1` resolves the project root two levels up |
| PowerShell parse errors on `—` | PS 5.1 reads UTF-8-without-BOM as ANSI; em-dash becomes a smart quote | keep .ps1 files ASCII (project scripts are) |
| `ModuleNotFoundError: ruamel` running tests | wrong Hermes Python env picked | `test_context_policy.ps1` now probes candidates until imports succeed |
| memory service restart loop | port 8003 held by a leftover process, or bad config | `ss -tlnp \| grep 8003`; `journalctl --user -u ai-memory-service` |
| embedding server won't start | port 8002 busy / bad env | `~/model_learning/embedding_service/logs/embedding.service.log`; check `embedding.env` |
| chat works but no recall | tunnel down, or service degraded | `start_ssh_tunnels.ps1`; `/health` |
| PostgreSQL gone after reboot | user services need linger | `sudo loginctl enable-linger piyush` (once), then services auto-start |

## Log locations

| Log | Path |
|---|---|
| embedding server | `~/model_learning/embedding_service/logs/embedding.service.log` |
| memory service | `~/model_learning/embedding_service/logs/memory-service.log` |
| PostgreSQL | `~/model_learning/postgres/logs/postgres.log` |
| Hermes agent | `%LOCALAPPDATA%\hermes\profiles\embadding-model\logs\agent.log` |
| Hermes errors | `…\logs\errors.log` |

## Escalation checklist

1. Reproduce with `GET /debug/db` + the service log tail.
2. Verify each dependency independently: `pg_isready`, `curl :8002/health`,
   `curl :8003/health`, `curl :8001/health` (main LLM).
3. Restart only this project's services (`restart_services.ps1` or
   `systemctl --user restart ai-postgres ai-embedding ai-memory-service`).
4. Never `pkill llama-server` broadly — it would also kill the main LLM.
5. If config was changed: the backup of the Hermes config is
   `config.yaml.bak-embadding-20261217-094517`.