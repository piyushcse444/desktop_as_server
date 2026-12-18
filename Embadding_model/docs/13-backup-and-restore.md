# 13 — Backup and restore

## What to back up

| Data | Location | Method |
|---|---|---|
| Database (all memories, conversations, embeddings) | desktop `ai_memory` | `backup_memory.ps1` (pg_dump, gzipped, rotated) |
| Service token + DB credentials | desktop `…/config/credentials.env` (chmod 600) | copy manually (small, sensitive) |
| Policy (authoritative) | Windows `config/context-policy.yaml` | it lives in the project dir — version it |
| Hermes integration config | `$HERMES_HOME/config.yaml` | backup exists: `config.yaml.bak-embadding-20261217-094517` |
| Source + scripts + docs | Windows `D:\desktop_as_server\Embadding_model` | version-control / copy the whole dir |
| Model weights | desktop `~/model_learning/models/gguf/embedding/` | re-downloadable (SHA256 pinned) — not backed up by default |

## Backup procedure

```powershell
cd D:\desktop_as_server\Embadding_model
.\scripts\windows\backup_memory.ps1            # dumps + keeps 7 newest
.\scripts\windows\backup_memory.ps1 -Keep 14   # different retention
```
Output: `backups\ai_memory_<timestamp>.sql.gz`. The script dumps via SSH
(`pg_dump -h 127.0.0.1 -U ai_memory_app`), downloads, rotates, and never
touches the main LLM or ComfyUI.

Manual equivalent:
```bash
ssh ai-desktop 'PGPASSWORD=*** ~/model_learning/embedding_service/config/credentials.env|grep AI_MEMORY_DB_PASSWORD|cut -d= -f2) \
  ~/model_learning/postgres/bin/pg_dump -h 127.0.0.1 -U ai_memory_app -d ai_memory | gzip > ~/ai_memory_backup.sql.gz'
scp ai-desktop:~/ai_memory_backup.sql.gz backups/
```

Whole-cluster copy (while stopped) is also valid:
`tar czf pgdata.tar.gz -C ~/model_learning postgres/data` — restores
byte-identical state including roles.

## Restore procedure

```powershell
.\scripts\windows\restore_memory.ps1              # newest backup, asks first
.\scripts\windows\restore_memory.ps1 -DryRun      # preview
.\scripts\windows\restore_memory.ps1 -BackupFile backups\ai_memory_20261217-0945.sql.gz
```
The script: uploads the dump → `DROP SCHEMA public CASCADE; CREATE SCHEMA
public` → replays the dump → verifies via `/stats`. **Replace semantics** —
the current database contents are overwritten (that's what the confirmation
is for).

Manual restore:
```bash
scp backups/ai_memory_<ts>.sql.gz ai-desktop:~/
ssh ai-desktop 'gunzip -c ~/ai_memory_<ts>.sql.gz | \
  ~/model_learning/postgres/bin/psql -h 127.0.0.1 -U ai_memory_app -d ai_memory'
```

## Restore after total machine loss (desktop rebuild)

1. Rebuild: run `setup_postgres_userland.sh` (PG + pgvector + DB + role +
   migrations) and `setup_memory_service.sh` (venv + credentials + units);
   re-download the model (SHA256 above).
2. Restore the newest `backups\ai_memory_*.sql.gz` with `restore_memory.ps1`.
3. Re-copy `credentials.env` values (token + DB password) if you want the
   same ids, or let the setup scripts regenerate and re-sync the Windows
   token file.
4. Re-deploy plugins + set the two Hermes config keys (doc 07).
5. Verify: `service_status.ps1`, round-trip test, one real chat.

## Scheduled backups (optional)

Task Scheduler (Windows) running
`powershell -File D:\desktop_as_server\Embadding_model\scripts\windows\backup_memory.ps1`
daily is sufficient; rotation keeps the disk bounded.