# 17 — Maintenance

## Routine health checks

```powershell
# Windows — one-shot overview:
.\scripts\windows\service_status.ps1
```
```bash
# Ubuntu — services + endpoints:
ssh ai-desktop 'systemctl --user is-active ai-postgres ai-embedding ai-memory-service'
ssh ai-desktop 'curl -s http://127.0.0.1:8002/health && curl -s http://127.0.0.1:8003/health'
```
Expected: `active` ×3, `{"status":"ok"}` ×2.

## Daily/weekly (optional cron on desktop)

- `pg_isready` watchdog (systemd already restarts on failure).
- Truncate `logs/memory-service.log` when > 50 MB (or configure logrotate
  with `copytruncate`).
- Weekly backup: scheduled task running `backup_memory.ps1` (doc 13).

## Updates

| Component | Update path |
|---|---|
| memory service code | edit `src/memory_service/` → redeploy (doc 06) → `systemctl --user restart ai-memory-service` |
| plugins | edit `src/hermes_integration/*` → copy to `$HERMES_HOME/plugins/<name>/` → next Hermes session picks them up |
| policy | edit `config/context-policy.yaml` (hot-reload; doc 08) |
| embedding model | doc 15 |
| main LLM | doc 14 |
| llama.cpp | rebuild in `~/model_learning/engines/llama.cpp` (shared with main LLM — restart both servers deliberately) |
| PostgreSQL/pgvector | minor: `pg_upgrade`-free (rebuild userland dir from a newer source tarball, restore from backup); major: same |

## After any change — verify

```powershell
.\scripts\windows\test_embedding.ps1
.\scripts\windows\test_memory.ps1
.\scripts\windows\test_context_policy.ps1
```
All three should print `ALL PASS`.

## Disk growth

Embeddings dominate: ~4 KB/chunk (1024 × fp32... stored as vector(1024) ≈
4 KB) + chunk text. At typical chat volume expect a few hundred MB/year.
`pg_database_size` via `/stats` or the dashboard shows the current size.
Old conversation pruning is user-driven (forget operations), not automatic.

## Service restart limits

All three user units: `Restart=on-failure`, burst 5 per 300 s — a crash-loop
backs off instead of spinning. Check `systemctl --user status <unit>` and
`journalctl --user -u <unit> -n 50` if a unit stays failed.

## Reboot behaviour

Services are `systemctl --user enable`d. They auto-start when the user
session starts; to start them **without any login** after reboot, run once:
```bash
sudo loginctl enable-linger piyush
```
(the only optional privileged command in the whole project).