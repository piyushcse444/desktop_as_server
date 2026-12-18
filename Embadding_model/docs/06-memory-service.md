# 06 — Memory service

## Purpose

Local FastAPI service (port 8003 on the desktop) that owns all persistent
memory: conversation archiving, chunking + embedding, hybrid retrieval,
long-term memories with supersession, rolling summaries, and the context
assembly endpoint used by Hermes.

## Deployment layout (Ubuntu)

```
~/model_learning/embedding_service/
├── app/                     # service code (src/memory_service/ mirror)
│   ├── app.py               # FastAPI app + endpoints
│   ├── search.py            # hybrid retrieval (vector+FTS+keyword, RRF)
│   ├── db.py                # psycopg3 pool + fast-fail cache
│   ├── config.py            # credentials + policy loading (hot-reload)
│   ├── chunking.py          # 400–800-token chunks, ~75 overlap
│   ├── embedding_client.py  # :8002 client + status
│   ├── migrate.py           # migration runner
│   └── test_*.py            # on-host test suites
├── bin/                     # setup/management scripts
├── config/
│   ├── credentials.env      # secrets (chmod 600) — never in docs
│   └── context-policy.yaml  # deployed policy copy
├── migrations/              # 001_init.sql …
├── logs/                    # memory-service.log (append, rotated below)
└── .venv-service/           # Python 3.12 venv
```

Source of truth: `src/memory_service/` in the Windows project dir. Deploy:
```powershell
cd D:\desktop_as_server\Embadding_model
foreach ($f in "config.py","db.py","app.py","search.py","embedding_client.py","chunking.py","migrate.py") {
  Get-Content "src\memory_service\$f" | ssh ai-desktop "cat > ~/model_learning/embedding_service/app/$f; sed -i 's/\r$//' ~/model_learning/embedding_service/app/$f"
}
ssh ai-desktop 'systemctl --user restart ai-memory-service'
```

## Service unit

`~/.config/systemd/user/ai-memory-service.service` (source:
`scripts/ubuntu/ai-memory-service.service`):

- `uvicorn app:app --host 127.0.0.1 --port 8003` via `.venv-service`
- `Restart=on-failure`, `RestartSec=5`, burst limit 5/300 s
- logs appended to `logs/memory-service.log`

Log rotation (manual, add to cron if desired): truncate when > 50 MB, or
`logrotate` with `copytruncate`. The log contains no conversation text —
only request lines and tracebacks (privacy-safe).

## Authentication

Every endpoint except `GET /health` requires
`Authorization: Bearer <MEMORY_SERVICE_TOKEN>` (401 otherwise). The token is
generated once into `config/credentials.env` and mirrored to the Windows
side at `config/local-secrets/memory_service_token.txt` (the Hermes plugin
and the PowerShell scripts read it from there; override with env vars
`EMBADDING_MEMORY_TOKEN` / `EMBADDING_MEMORY_URL`).

## Resilience behaviour (verified)

| Failure | Behaviour |
|---|---|
| PostgreSQL down | `/health` → `degraded`; DB queries fast-fail via 15 s cached window; `/stats` returns nulls in ~6 ms; chat unaffected |
| Embedding server down | retrieval falls back to FTS + keyword legs only; `/embedding/status` reports unreachable |
| Only SQL bugs | raised normally (no cached poisoning — connection-class errors only set the fast-fail cache) |
| One retrieval leg broken | `_safe_leg` isolates it; the rest still return results |

## Background jobs

Archived messages enqueue `background_jobs` rows (chunk + embed). The
in-service worker polls every few seconds (`FOR UPDATE SKIP LOCKED`), so
multiple instances could share the queue. Unchanged chunks are skipped via
content hash — embeddings are never regenerated for identical text.

## Verification

```bash
ssh ai-desktop 'curl -s http://127.0.0.1:8003/health'          # ok/up/up
ssh ai-desktop 'bash ~/model_learning/embedding_service/bin/setup_postgres_userland.sh'  # idempotent repair
```
Round-trip + acceptance suites: see doc 10 and `reports/acceptance-tests.md`.