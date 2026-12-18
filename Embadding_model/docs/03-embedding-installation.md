# 03 — Embedding installation

## Purpose

Dedicated local embedding inference server (port 8002) serving
**Qwen3-Embedding-0.6B GGUF Q8_0** through the existing llama.cpp Vulkan
installation — without touching the main LLM server.

## Model provenance (verified)

| Property | Value |
|---|---|
| Repository | `Qwen/Qwen3-Embedding-0.6B-GGUF` (official Qwen org) |
| File | `Qwen3-Embedding-0.6B-Q8_0.gguf` |
| Size | 639,150,592 bytes |
| SHA256 | `06507c7b42688469c4e7298b0a1e16deff06caf291cf0a5b278c308249c3e439` |
| Architecture | qwen3, 595,776,512 params, n_embd 1024, trained ctx 32768 |
| Pooling | `last` (pooling_type 3) — confirmed in GGUF metadata |
| License | Apache-2.0 |
| Query format | instruction-aware: `Instruct: <task>\nQuery: <query>` on the query side (the service handles this) |

## Installation steps (as executed)

1. **Download** (desktop, via the existing HF tooling):
   ```bash
   ssh ai-desktop
   mkdir -p ~/model_learning/models/gguf/embedding
   ~/model_learning/.venv/bin/hf download Qwen/Qwen3-Embedding-0.6B-GGUF \
       Qwen3-Embedding-0.6B-Q8_0.gguf \
       --local-dir ~/model_learning/models/gguf/embedding
   sha256sum ~/model_learning/models/gguf/embedding/Qwen3-Embedding-0.6B-Q8_0.gguf
   # expect 06507c7b42688469c4e7298b0a1e16deff06caf291cf0a5b278c308249c3e439
   ```

2. **Deploy management scripts + env** (from the Windows project dir):
   ```bash
   cd D:\desktop_as_server\Embadding_model
   # scripts/ubuntu/{embedding.env,start_embedding.sh,stop_embedding.sh,
   #   restart_embedding.sh,status_embedding.sh,ai-embedding.service}
   scp scripts/ubuntu/embedding.env ai-desktop:~/model_learning/embedding_service/config/
   scp scripts/ubuntu/*.sh          ai-desktop:~/model_learning/embedding_service/bin/
   scp scripts/ubuntu/ai-embedding.service ai-desktop:~/.config/systemd/user/
   ssh ai-desktop 'sed -i "s/\r$//" ~/model_learning/embedding_service/bin/*.sh \
     ~/model_learning/embedding_service/config/embedding.env ~/.config/systemd/user/ai-embedding.service'
   ```

3. **Enable + start** (systemd **user** service):
   ```bash
   ssh ai-desktop 'systemctl --user daemon-reload && \
     systemctl --user enable --now ai-embedding.service'
   ```

## Final runtime configuration

`config/embedding.env` (deployed):

| Setting | Value | Why |
|---|---|---|
| `NG_LAYERS` | `0` | CPU-only — measured fastest (see doc 04/11) |
| `DEVICE` | `` (empty) | no `--device` flag when empty |
| `THREADS` | `2` | fastest at low latency; ≈35 % of one core |
| alias | `qwen-embedding` | API model id |
| port / host | `8002` / `127.0.0.1` | localhost-only; SSH-forwarded |
| context | `8192`, `-ub 8192` | ≥ longest chunk (800) with margin |
| pooling | `last` | confirmed appropriate for this model |
| parallel slots | `-np 1` | single-slot workload |

iGPU fallback switch (if ever needed): `DEVICE="Vulkan1"`, `NG_LAYERS="99"`.

## Verification

```bash
# health + model metadata
curl -s http://127.0.0.1:8002/health
curl -s http://127.0.0.1:8002/v1/models        # expect meta.n_embd=1024, Q8_0

# functional embedding
curl -s http://127.0.0.1:8002/v1/embeddings -H 'Content-Type: application/json' \
  -d '{"model":"qwen-embedding","input":"hello"}' | head -c 200
```

From Windows (after `scripts\windows\start_ssh_tunnels.ps1`):
```powershell
.\scripts\windows\test_embedding.ps1    # dims/norm/similarity — ALL PASS
```

Full functional suite on the desktop: `test_embedding.py` (16 checks:
EN/HI/Hinglish/code/doc similarity pairs, dimensions, normalization) — 16/16.

## Service management

```bash
systemctl --user {start|stop|restart|status} ai-embedding
# logs: ~/model_learning/embedding_service/logs/embedding.service.log
```
Never use broad `pkill llama-server` — the main LLM (:8001) also runs
llama-server; the systemd unit and the project scripts target only this one.