# 11 — Benchmarks

## Purpose

Measured evidence for the embedding device selection and the system's
performance envelope. No claims without measurements.

## Methodology

- Tool: `scripts/ubuntu/benchmark_embedding.py` (on desktop), raw output
  `benchmarks/benchmark_results_2026-12-17.json` (scp'd to Windows),
  analysis `benchmarks/benchmark-summary.md`.
- Configs: CPU 2/4/6/8 threads; iGPU full offload (`-ngl 99 --device
  Vulkan1`); iGPU partial (`-ngl 14`).
- Workloads: 10/100/500/1000/2000-word inputs + batch of 10 documents
  (actual token counts recorded in the JSON).
- Warm-up requests, repeated measurements, medians reported.
- CPU %, iGPU %, RSS sampled during runs; main-LLM latency probed before
  and after every config (interference check).

## Results (medians)

| Config | w100 s / tok/s | w2000 s / tok/s | batch10 s / tok/s | CPU% | iGPU% | RSS MB |
|---|---|---|---|---|---|---|
| cpu_2t | 0.073 / **1372.8** | 0.358 / **5591.6** | 0.784 / **1395.9** | 34.9 | 0.0 | 834 |
| cpu_4t | 0.086 / 1163.6 | 0.410 / 4874.1 | 1.030 / 1062.2 | 69.3 | 0.0 | 834 |
| cpu_6t | 0.096 / 1046.3 | 0.466 / 4289.0 | 1.176 / 930.8 | 103.9 | 0.0 | 834 |
| cpu_8t | 0.108 / 931.9 | 0.557 / 3589.5 | 1.288 / 849.9 | 138.7 | 0.0 | 834 |
| igpu_full | 0.285 / 353.9 | 1.195 / 1673.1 | 3.938 / 277.9 | 72.0 | 35.2 | 1199 |
| igpu_partial | 0.195 / 516.8 | 0.841 / 2376.7 | 2.542 / 430.6 | 69.3 | 35.5 | 1146 |

Main LLM: idle 1.27–1.35 s; during benchmark 1.62–1.78 s (transient);
after: 1.27/1.28 s — no lasting impact, XTX VRAM untouched.

## Decision

CPU-2T (see doc 04). Throughput needed by this system is tiny (retrieval
embeds one query + a few chunks per turn); latency and low core usage matter
more than peak tok/s.

## Service performance envelope (measured, current system)

| Operation | Typical latency |
|---|---|
| Embedding request (100 words) | ~73 ms (median, CPU-2T) |
| `/v1/models` probe | ~12 ms |
| `/memory/store` (embed + insert) | < 1 s |
| `/memory/search` (hybrid, DB warm) | < 1 s |
| `/stats`, `/health` | < 100 ms (DB up) / ~6 ms (DB-down fast-fail) |
| Context assembly (`/context/assemble`) | < 1 s |

## Re-running

```bash
ssh ai-desktop 'cd ~/model_learning/embedding_service && \
  .venv-service/bin/python ~/model_learning/engines/llama.cpp/../../embedding_service/bin/benchmark_embedding.py'
```
(or copy `tests/performance/benchmark_embedding.py` to the desktop and run
it with the service venv). Compare against
`benchmarks/benchmark_results_2026-12-17.json`.