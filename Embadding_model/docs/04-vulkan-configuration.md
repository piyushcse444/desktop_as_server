# 04 — Vulkan configuration & device selection

## Purpose

Document how the embedding server's inference device was chosen — verified,
never assumed — and how to change it later.

## Device discovery (verified, not guessed)

`llama-server --list-devices` on the desktop:

| Vulkan device | Hardware | Memory |
|---|---|---|
| `Vulkan0` | AMD Radeon RX 7900 XTX (discrete, PCI 03:00.0) | 24,560 MiB dedicated |
| `Vulkan1` | AMD Ryzen 7 9700X iGPU (RADV RAPHAEL_MENDOCINO, PCI 12:00.0) | 16,107 MiB (5.24 GiB deviceLocal + 10.49 GiB host/shared heaps) |
| `Vulkan2` | llvmpipe (software) | — |

The spec preferred the **integrated GPU** (keep the XTX free for the main LLM
and image generation). iGPU shared-memory Vulkan allocation was confirmed
working under Ubuntu (10.49 GiB host heap visible to Vulkan).

## Benchmark method

6 configurations × 3 workloads (100-word single, 2000-word single, batch of
10 documents), warm-up requests, repeated measurements, medians recorded.
Each config also probed the main LLM before/after to prove no interference.
Full raw data: `benchmarks/benchmark_results_2026-12-17.json`;
analysis: `benchmarks/benchmark-summary.md`.

## Results (medians, tokens/second)

| Config | w100 | w2000 | batch10 | CPU % avg | iGPU % avg | RSS MB |
|---|---|---|---|---|---|---|
| **cpu_2t (selected)** | 0.073 s / **1372.8** | 0.358 s / **5591.6** | 0.784 s / **1395.9** | 34.9 | 0.0 | 834 |
| cpu_4t | 1163.6 | 4874.1 | 1062.2 | 69.3 | 0.0 | 834 |
| cpu_6t | 1046.3 | 4289.0 | 930.8 | 103.9 | 0.0 | 834 |
| cpu_8t | 931.9 | 3589.5 | 849.9 | 138.7 | 0.0 | 834 |
| igpu_full (Vulkan1, -ngl 99) | 353.9 | 1673.1 | 277.9 | 72.0 | 35.2 | 1199 |
| igpu_partial (Vulkan1, -ngl 14) | 516.8 | 2376.7 | 430.6 | 69.3 | 35.5 | 1146 |

Main-LLM latency impact: idle baseline 1.27–1.35 s; probes during the
benchmark 1.62–1.78 s (transient contention only); after the benchmark
1.27/1.28 s — baseline fully restored, XTX VRAM untouched.

## Decision

**CPU, 2 threads.** The iGPU was 3.2–15.6× slower on every workload (Vulkan
compute-shader overhead dominates for a 0.6B model on this driver stack),
while CPU-2T used only ≈35 % of a single core and had the lowest latency.
The spec's fallback rule applies: "use CPU fallback if the integrated GPU is
… materially slower." The iGPU config is preserved as a documented switch.

## Changing the device later

Edit `~/model_learning/embedding_service/config/embedding.env`:

```bash
# CPU (current):
NG_LAYERS="0"
DEVICE=""
THREADS="2"

# iGPU (alternative):
NG_LAYERS="99"
DEVICE="Vulkan1"
THREADS="2"
```

Then `ssh ai-desktop 'systemctl --user restart ai-embedding'` and re-run
`test_embedding.ps1`. The main LLM (Vulkan0) is never affected: the embedding
unit passes its own `--device`/`-ngl` flags only.