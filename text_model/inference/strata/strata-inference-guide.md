# Strata inference server — command and parameter guide

A practical reference for standard Qwen4-35B-A3B inference on Ubuntu with an AMD GPU.

## 1. Environment

| Component | Configuration |
|---|---|
| OS | Ubuntu 24.04 |
| CPU | AMD Ryzen 7 9700X |
| GPU | AMD Radeon RX 7900 XTX, 24 GB VRAM |
| GPU architecture | RDNA 3 / gfx1100 |
| RAM | 32 GB installed (about 30 GiB usable) |
| Strata CLI | 0.2.32 |
| Reported build | 0.1.82 |
| Bundled Python | 3.12.15 |
| Backend | AMD HIP (bundled runtime in released engine) |
| Working directory | `~/model_learning/engines/strata` |
| Suggested Strata API port | 8081 (llama.cpp uses 8080) |

Installation of the CLI and the planning command have succeeded. The GPU engine and actual Qwen4 inference have not been tested on this PC yet.

The official Linux package for RX 7900-series cards includes an AMD HIP runtime. A separate full system ROCm installation is not needed for the normal packaged setup. Strata uses its own engine-selection logic; the Vulkan device name from llama.cpp is not a HIP device identifier.

## 2. What Strata does

The CLI selects a compatible inference engine and model pack, manages downloads and launch settings, and starts an HTTP service. Depending on the model, the engine may keep selected weights in VRAM and other components in system memory or on SSD.

```text
Laptop (API client / IDE)
        |
        | SSH local port forwarding
        v
Ubuntu: Strata (127.0.0.1:8081)
        |
        +-- HIP computation on RX 7900 XTX
        +-- Model data and attention cache
        +-- Disk-backed model files
```

Strata's model catalog and configuration format are distinct from llama.cpp's. GGUF file compatibility alone does not prove that a particular engine can run that model.

## 3. Installation and version checks

For reference, the standard Linux terminal installer is:

```bash
mkdir -p ~/model_learning/engines/strata
cd ~/model_learning/engines/strata

curl -fsSL --connect-timeout 15 --max-time 120 \
  https://github.com/Niko1221/Strata/releases/latest/download/install.sh \
  -o install.sh
less install.sh
# Review the script, then exit less with q.
sh install.sh
```

Since your CLI is installed, there is no need to repeat installation.

```bash
strata --version
strata --help
strata launch --help
```

If the executable cannot be found, check `~/.local/bin/strata` and your PATH.

## 4. Preview and start a standard model

Do not run the default launch blindly. On your machine it proposed the 76 GB Qwen3.8-Flash-Next model, not Qwen4-35B.

The following example explicitly selects the **standard Unsloth Qwen4-35B-A3B UD-IQ4_XS** catalog variant. A plan is read-only and reports required downloads; check its output before approving a large transfer.

```bash
strata launch \
  --family qwen4-35b-a3b \
  --model UD-IQ4_XS \
  --context 8192 \
  --parallel 1 \
  --vision off \
  --drafting off \
  --tune skip \
  --access local \
  --port 8081 \
  --plan
```

Confirm the exact model in the plan, the storage destination and download size. The engine and other compatible model components may still need downloading. Do not start a download when your data allowance is insufficient.

When a suitable standard model is available and you accept the plan, remove the final `--plan` from the command (also remove the preceding line-continuation backslash). Strata presents its setup prompts. Adding `--no-tui` uses the documented background-server workflow rather than a terminal monitor; adding `--yes` skips confirmations, so avoid it until you have reviewed the plan.

Stop other GPU-heavy inference processes before launch to avoid VRAM contention. Do not stop a service while it has an active request unless you intend to interrupt it.

## 5. Launch parameter reference

| Argument | Purpose |
|---|---|
| `strata launch` | Selects and starts a supported model and its engine. |
| `--family qwen4-35b-a3b` | Identifies the Qwen4 35B family, avoiding the default Flash-Next selection. |
| `--model UD-IQ4_XS` | Chooses the standard quantization from that family. |
| `--context 8192` | Sets an initial context length of 8,192 tokens. |
| `--parallel 1` | Requests a single inference slot to limit concurrent memory use. |
| `--vision off` | Starts with text inference alone, useful for a first controlled benchmark. |
| `--drafting off` | Disables speculative drafting for the baseline test. |
| `--tune skip` | Bypasses hardware calibration initially. |
| `--access local` | Limits the service to the host machine. |
| `--port 8081` | Uses a separate local HTTP port. |
| `--plan` | Reports the intended setup, including downloads, then exits without launching. |

### Additional options for standard model configurations

| Argument | Purpose |
|---|---|
| `--context SIZE` | Sets a larger context such as 32k or 64k; higher lengths generally need more memory. |
| `--kv FORMAT` | Selects cache representation, e.g. int8, q4_0 or fp16, where supported. |
| `--vision gpu` | Requests GPU image processing on a supported multimodal model and backend. |
| `--vision cpu` | Requests host-side image processing where available. |
| `--drafting auto` | Uses the supported speculative decoding policy for the selected standard model. |
| `--tune quick` / `--tune thorough` | Measures settings on the local hardware. These can take considerably longer than skipping tuning. |
| `--no-tui` | Starts the service without interactive monitor screens. |
| `--save-preset NAME` | Stores the selected launch settings for reuse. |
| `--list-presets` | Shows stored launch choices. |
| `--status` | Inspects the state of a managed launch. |
| `--stop` | Stops a managed service. |

Check your installed CLI's help if a flag differs across versions. The number of usable slots, vision settings and cache formats may also depend on the selected engine.

## 6. Core inference concepts

- **Quantization:** Encodes trained weights with fewer bits. Smaller files commonly use less memory, but different quantizations can have different accuracy.
- **MoE:** Mixture-of-experts models choose subsets of their expert networks during token processing. Total stored weights and active weights are different quantities.
- **Context:** Input, conversation history and generated output share a finite token budget. Longer context can increase memory usage and latency.
- **KV cache:** Stores attention-related intermediate data to avoid continually recomputing the entire history. Compression can reduce memory at a potential fidelity cost.
- **Drafting/MTP:** Predicts several candidate tokens and checks them using the main model. Speed benefits depend on acceptance rate, workload and backend support.
- **Tuning:** Measures alternative computation settings on the current hardware. An advantage on another GPU is not a guarantee of an advantage on yours.
- **Vision:** Compatible language-model and image-reader components are both required for multimodal input; model file size alone excludes runtime image buffers.

## 7. File management and data usage

```bash
strata models list
df -h
du -h --max-depth=1 ~/.local/share/strata 2>/dev/null
```

Strata tracks known model-library locations and may use additional prepared packs or run configurations. It does not search every arbitrary directory on your SSD. The plan shows what the standard catalog setup needs, including helper components. Existing model files need not be deleted just because another engine is installed.

The present guide uses the standard catalog build. It does not establish compatibility with other modified model files or configure them. Keep your existing working llama.cpp installation intact.

## 8. Check server status and API

```bash
strata launch --status
curl http://127.0.0.1:8081/health
curl http://127.0.0.1:8081/v1/models
```

Use the model ID returned by the model-list endpoint in a standard chat request:

```bash
curl http://127.0.0.1:8081/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{
    "model": "MODEL_ID",
    "messages": [
      {"role":"user","content":"Explain the difference between a Java interface and an abstract class in three sentences."}
    ],
    "max_tokens": 512
  }'
```

Replace MODEL_ID with the returned identifier. If you configured a server API key, send an Authorization bearer header with that key. Do not expose keys in shared logs or files. Check API feature support before integrating clients.

## 9. Access from the Windows laptop

Keep the server bound to localhost and use your existing SSH connection. On Windows PowerShell:

```powershell
ssh -N -L 8081:127.0.0.1:8081 piyush@ai-desktop
```

Keep the tunnel open. In a separate laptop PowerShell session:

```powershell
curl.exe http://127.0.0.1:8081/health
curl.exe http://127.0.0.1:8081/v1/models
```

For an OpenAI-compatible coding client:

| Setting | Value |
|---|---|
| API base URL | `http://127.0.0.1:8081/v1` |
| Model | Identifier returned by the model-list endpoint |
| API key | The configured key, if authentication is enabled |
| Access method | SSH local forwarding |

Do not expose an unauthenticated model service to the internet. For coding agents, restrict tool permissions and review file edits and commands.

## 10. Monitoring and troubleshooting

Run from a second SSH session:

```bash
free -h
ss -ltnp | grep ':8081'
watch -n 1 cat /sys/bus/pci/devices/0000:03:00.0/gpu_busy_percent
```

Check VRAM allocation:

```bash
watch -n 1 'awk "{printf \"VRAM used: %.2f GiB\\n\", \$1/1073741824}" /sys/bus/pci/devices/0000:03:00.0/mem_info_vram_used'
```

| Symptom | What to check |
|---|---|
| Wrong model in plan | Confirm both the family and model parameters. |
| Download is larger than expected | Review model, engine and optional components. Do not confirm if the transfer exceeds your data allowance. |
| CLI works, GPU engine fails | Check the engine installation output and official AMD package requirements. |
| Out of VRAM | Stop competing processes; use a shorter context, one slot and compatible standard quantization. |
| Images not accepted | Check standard-model vision capability and whether its compatible image reader is enabled. |
| Cannot connect to API | Check launch status, port, SSH tunnel and authentication. |
| Port occupied | Check the process listening on that port and choose another local port if needed. |
| Slow inference | Examine timing logs; compare like-for-like configurations. |

## 11. Stop service and compare engines

```bash
strata launch --status
strata launch --stop
```

Compare llama.cpp and Strata on the same standard model weights and quantization, using the same prompts, context, number of requests, image settings and decoding conditions. Record prompt tokens/sec, generation tokens/sec, time to first token, peak dedicated VRAM, host RAM and whether answers pass the same coding tests. Report enabled drafting and cache precision alongside speed numbers. Do not treat tests with different model weights as a pure engine comparison.

## References

- [Strata repository](https://github.com/Niko1221/Strata)
- [Installation](https://github.com/Niko1221/Strata/blob/main/docs/INSTALL.md)
- [AMD HIP setup](https://github.com/Niko1221/Strata/blob/main/docs/AMD_HIP.md)
- [Terminal launch reference](https://github.com/Niko1221/Strata/blob/main/docs/TERMINAL_LAUNCH.md)
- [Qwen4-35B architecture guide](https://github.com/Niko1221/Strata/blob/main/docs/QWEN4_35B.md)
- [Technical and API reference](https://github.com/Niko1221/Strata/blob/main/docs/DETAILS.md)

**Scope and limitations:** Tailored to the reported Strata version and RX 7900 XTX setup. The standard Qwen4 launch is a proposed baseline, not a successful run or measured performance result. Review the plan and installed help before downloading or launching; upstream documentation can change.
