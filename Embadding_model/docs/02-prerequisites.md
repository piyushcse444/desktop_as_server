# 02 — Prerequisites

## Hardware (as deployed)

| Machine | Role | Specs |
|---|---|---|
| Ubuntu desktop (`ai-desktop`) | services host | Ryzen 7 9700X (8C/16T), 32 GB DDR5, 1 TB NVMe (≈109 GB free on `/`), RX 7900 XTX 24 GB (main LLM), Ryzen iGPU |
| Windows laptop | Hermes + management | Windows 11, SSH to desktop, Hermes Desktop |

Disk budget for this project: model 639 MB + PostgreSQL ≈ 200 MB installed +
database (currently ≈ 15 MB, grows with history) + service venv ≈ 300 MB.

## Software versions (verified installed)

| Software | Version | Location | Notes |
|---|---|---|---|
| Hermes Agent | v1.0.4 (2026.9.24), commit 3158e0779add | `C:\Users\Piyush Kumar\AppData\Local\hermes\hermes-agent` | git install; profile `embadding-model` |
| Python (Hermes) | 3.14.9 | bundled venv | runs the plugin tests |
| llama.cpp | b13358 (v1.1.1-dev, commit 08c00f2be), Vulkan | `~/model_learning/engines/llama.cpp/build/bin/llama-server` | shared with main LLM |
| PostgreSQL | 16.16 (source build) | `~/model_learning/postgres/` | userland, localhost only |
| pgvector | 0.8.7 (source build) | same installation | `vector` type + `<=>` operator |
| Python (services) | 3.12.3 venv | `~/model_learning/embedding_service/.venv-service` | fastapi, uvicorn, psycopg3, psycopg-pool, pyyaml, pydantic |
| SSH | Windows OpenSSH | `~/.ssh/config` host alias `ai-desktop` → 10.211.15.227, key `~/.ssh/id_ed25519_ai_desktop` | mDNS name is flaky; use the alias |

## Accounts and access

- Ubuntu user `piyush` with SSH key auth from the laptop (works headless).
- **sudo is NOT required** for any part of this system (PostgreSQL is a user
  build; services are systemd user units). Optional: `sudo loginctl enable-linger
  piyush` once, so user services auto-start after reboot without logging in.
- Database role `ai_memory_app` (restricted; created by the setup script).

## Network

| Port | Service | Bind | Exposure |
|---|---|---|---|
| 8001 | main LLM (pre-existing) | desktop | LAN (unchanged) |
| 8002 | embedding server | 127.0.0.1 on desktop | SSH-forwarded to laptop |
| 8003 | memory service | 127.0.0.1 on desktop | SSH-forwarded to laptop |
| 5432 | PostgreSQL | 127.0.0.1 on desktop | not exposed |
| 5050 | AI-System-Monitor | 127.0.0.1 on laptop | local only |
| 8188 | ComfyUI (pre-existing) | desktop | untouched |

## What you need before installing

1. A working SSH key login to the Ubuntu desktop (verify: `ssh ai-desktop echo ok`).
2. ≈ 2 GB free disk on the desktop.
3. Python 3.10+ on the desktop (3.12 present) and `gcc`/`make` if you want the
   userland PostgreSQL build (already done on this machine).
4. Hermes Desktop running on the laptop (any recent version with plugin
   support for context engines and memory providers).
5. ≈ 640 MB for the embedding GGUF (downloaded once, SHA256-verified).

## Verification checklist

```bash
ssh ai-desktop 'echo ok'                                  # SSH
ssh ai-desktop 'nvidia-smi 2>/dev/null; vulkaninfo --summary 2>/dev/null | head'  # GPUs (optional)
ssh ai-desktop 'python3 --version'                       # ≥ 3.10
ssh ai-desktop 'gcc --version && make --version | head -1'  # only for PG build
```