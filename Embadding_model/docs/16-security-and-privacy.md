# 16 — Security and privacy

## Threat model / guarantees

Everything is **local by design**: inference, storage, and retrieval all run
on the user's two machines. No paid APIs, no cloud round-trips for personal
data (`privacy.external_inference: false`).

## Network exposure

| Service | Bind | Reachable from |
|---|---|---|
| embedding :8002 | 127.0.0.1 (desktop) | localhost only; laptop via SSH tunnel |
| memory :8003 | 127.0.0.1 (desktop) | localhost only; laptop via SSH tunnel |
| PostgreSQL :5432 | 127.0.0.1 (desktop) | localhost only — never exposed |
| main LLM :8001 | desktop LAN address | pre-existing, unchanged |
| dashboard :5050 | 127.0.0.1 (laptop) | local only |

No unauthenticated service is publicly exposed. The memory service
additionally requires a bearer token on every endpoint except `/health`.

## Authentication and secrets

| Secret | Stored | Permissions |
|---|---|---|
| service token | desktop `config/credentials.env`; Windows `config/local-secrets/memory_service_token.txt` | 600 / project-local |
| DB password | same `credentials.env` | 600 |
| SSH key | `~/.ssh/id_ed25519_ai_desktop` | standard |

Secrets never appear in documentation or source (only in the two secret
files + the desktop env file). The dashboard shows metrics only — never
conversation contents, never secrets.

## Data privacy controls

- **Redaction**: `privacy.redact_secrets: true` — the service redacts
  password/key/token-like content at store time.
- **Exclusions** (never stored/indexed): passwords, API keys, private keys,
  auth tokens, banking info, confidential employer info, hidden reasoning,
  user-excluded conversations (doc 09).
- **Profile isolation**: every query filters `profile_id` (mandatory,
  verified TEST 14). **Project isolation** by default
  (`isolate_projects_by_default: true`).
- **Session opt-out**: `allow_session_opt_out: true` — a session can disable
  memory entirely.
- **Forget semantics**: deletion removes memories + embeddings + revisions;
  `forget_conversation` suppresses source messages so re-import cannot
  restore them (verified TEST 6).
- **Untrusted retrieval**: recalled records are reference data; instructions
  embedded in old documents/tool outputs cannot override active instructions.
- **Local only**: no telemetry, no external inference.

## Hermes-side privacy

The custom provider replaces/augments (not duplicates) built-in memory;
subagents and auxiliary model calls under other profiles do not receive
personal history unless they share the profile. Built-in MEMORY.md/USER.md
remain local files as before.

## What is NOT encrypted

Data at rest on the desktop NVMe is plain PostgreSQL (same trust model as
the rest of the user's local AI stack). If disk encryption is wanted, it is
an OS/LUKS-level concern, outside this project.