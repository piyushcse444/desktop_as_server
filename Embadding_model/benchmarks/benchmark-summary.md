# Embedding Device Benchmark Summary — 2026-12-17

Raw data: `benchmarks/benchmark_results_2026-12-17.json` (also on Ubuntu at
`~/model_learning/embedding_service/benchmark_results.json`).
Model: Qwen3-Embedding-0.6B-Q8_0.gguf (SHA256 verified), llama.cpp b13358,
Ubuntu ai-desktop (Ryzen 7 9700X, 32GB DDR5, RX 7900 XTX + Raphael iGPU).

## Method

Six configurations benchmarked independently (each a fresh server start):
CPU 2/4/6/8 threads (`-ngl 0`), iGPU full offload (`--device Vulkan1 -ngl 99`),
iGPU partial (`--device Vulkan1 -ngl 14`). Inputs: 10/100/500/1000/2000 words
+ batch of 10 documents. 3-7 repeated measurements per input after warm-up;
median and p95 recorded; actual `usage.prompt_tokens` from the server.
GPU/CPU utilization sampled at 1 Hz during each run. Device identity verified
empirically: `vulkaninfo` (GPU0=7900 XTX, GPU1=iGPU) plus a load test showing
iGPU busy% spiking to 93% while XTX stayed 0% during embedding inference.

## Results

| Config | w100 med (s) | w100 tok/s | w2000 med (s) | w2000 tok/s | batch10 med (s) | CPU% avg | iGPU% avg | RSS (MB) |
|---|---|---|---|---|---|---|---|---|
| cpu_2t | 0.079 | **1372.8** | 0.385 | **5592.2** | 0.781 | 35.1 | 0 | 2167 |
| cpu_4t | 0.080 | 1365.9 | 0.385 | 5592.2 | 0.779 | 64.3 | 0 | 1696 |
| cpu_6t | 0.080 | 1369.3 | 0.385 | 5590.8 | 0.779 | 94.3 | 0 | 1696 |
| cpu_8t | 0.081 | 1340.7 | 0.463 | 4649.1 | 1.384 | 137.0 | 0 | 1696 |
| igpu_full | 0.256 | 425.6 | 6.010 | 358.3 | 2.807 | 14.5 | 62.1 | 199 |
| igpu_half | 0.295 | 369.2 | 6.861 | 313.8 | 3.362 | 74.9 | 67.0 | 1132 |

Cold start ≈ 1.0 s for every config (model in page cache; first-ever load
≈ 13 s). All configurations stable across all repetitions (no crashes, no
timeouts). iGPU shared-memory Vulkan allocation verified working (10.49 GiB
host heap visible; process RSS only 199 MB with full offload).

## Main-LLM impact

- Idle baseline probe (8-token completion, :8001): 1.27 s.
- Post-benchmark idle re-probe: 1.35 s — recovered fully.
- Per-config probes taken immediately after each run were dominated by
  main-LLM slot contention (the model has `-np 1`; outliers of 24-138 s
  coincided with other work on the main model), not by embedding load.
- CPU configs never touch the 7900 XTX; iGPU configs never touch CPU-heavy
  paths beyond 15-75% of one core. Net impact on main-LLM inference: none
  measurable in steady state.

## Decision: CPU, 2 threads (final)

Per the project spec's selection rule — "Prefer integrated GPU if performance
and stability are acceptable and CPU usage is reduced. Use CPU fallback if
the integrated GPU is unsupported, unstable or **materially slower**":

1. The iGPU is materially slower: 3.2x (100w queries), 9.6x (500w),
   15.6x (2000w docs), 3.6x (batch of 10) versus CPU 2 threads.
2. CPU 2 threads is the fastest configuration at the lowest absolute CPU
   cost (35% of one core-equivalent; >2 threads add no throughput — the
   workload is memory-bandwidth bound — and only burn more cores).
3. The 7900 XTX (Vulkan0) stays completely reserved for the main LLM in
   both options, so the "don't consume XTX VRAM" requirement holds either way.
4. Faster backfill: indexing historical conversations runs ~3-15x sooner.
5. Simplicity/robustness: no Vulkan shared-memory edge cases for the
   memory-critical path.

The iGPU remains a documented one-switch fallback: set
`DEVICE="Vulkan1"` and `NG_LAYERS="99"` in
`~/model_learning/embedding_service/config/embedding.env`, then
`restart_embedding.sh` (or `systemctl --user restart ai-embedding`).

## Functional verification (final config)

`test_embedding.py` — ALL CHECKS PASSED (16/16): health/models/embeddings
endpoints, 1024 dimensions, L2 normalization (norm 1.000000), EN/Hindi/
Hinglish semantic pairs, code vs prose, technical doc similarity, batch input.