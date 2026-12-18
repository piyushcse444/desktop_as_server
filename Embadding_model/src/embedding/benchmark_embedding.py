#!/usr/bin/env python3
"""benchmark_embedding.py — measure the embedding server across device configs.

Configs benchmarked (spec section 6):
  1. CPU only, 2 threads      (-ngl 0 --threads 2)
  2. CPU only, 4 threads      (-ngl 0 --threads 4)
  3. CPU only, 6 threads      (-ngl 0 --threads 6)
  4. CPU only, 8 threads      (-ngl 0 --threads 8)
  5. iGPU full offload        (--device Vulkan1 -ngl 99)
  6. iGPU partial offload     (--device Vulkan1 -ngl 14)

Inputs: 10 / 100 / 500 / 1000 / 2000 words + batch of 10 documents.
Records actual prompt_tokens from the server usage field.
Measures: cold start, median/p95 latency, tok/s, CPU util, iGPU util, RSS,
and main-LLM (:8001) probe latency before/after.

Output: JSON results + printed summary. Run on the Ubuntu desktop.
"""
import json
import os
import signal
import statistics
import subprocess
import sys
import time
import urllib.request

LLAMA = os.path.expanduser("~/model_learning/engines/llama.cpp/build/bin/llama-server")
MODEL = os.path.expanduser("~/model_learning/models/gguf/embedding/Qwen3-Embedding-0.6B-Q8_0.gguf")
PORT = 8002
BASE = f"http://127.0.0.1:{PORT}"
MAIN_LLM = "http://10.211.15.227:8001"  # main llama-server bind address
IGPU_CARD = "card2"                      # verified: card2 = iGPU (512MiB vram_total)
RESULTS_PATH = os.path.expanduser("~/model_learning/embedding_service/benchmark_results.json")

CONFIGS = [
    ("cpu_2t",   ["-ngl", "0", "--threads", "2"]),
    ("cpu_4t",   ["-ngl", "0", "--threads", "4"]),
    ("cpu_6t",   ["-ngl", "0", "--threads", "6"]),
    ("cpu_8t",   ["-ngl", "0", "--threads", "8"]),
    ("igpu_full", ["--device", "Vulkan1", "-ngl", "99", "--threads", "8"]),
    ("igpu_half", ["--device", "Vulkan1", "-ngl", "14", "--threads", "8"]),
]

REPS = {"w10": 7, "w100": 5, "w500": 4, "w1000": 3, "w2000": 3, "batch10": 2}


def words(n):
    vocab = ("memory retrieval pipeline embedding vector database conversation context "
             "summary policy budget token window history archive search index query "
             "instruction response latency throughput benchmark measurement server "
             "client network protocol request json schema validation migration model "
             "weights quantization inference generation sampling temperature decoding "
             "attention layer normalization pooling projection dimension cosine "
             "similarity relevance ranking fusion deduplication provenance revision "
             "provenance metadata timestamp category importance confidence expiration "
             "retention deletion privacy redaction isolation profile project session "
             "user assistant system tool call result stream cache prefix breakpoint "
             "compression compaction summarization objective constraint decision task "
             "error progress pending question correction command file path directory "
             "service health status startup shutdown restart recovery monitor dashboard").split()
    return " ".join(vocab[i % len(vocab)] for i in range(n))


INPUTS = {
    "w10": words(10),
    "w100": words(100),
    "w500": words(500),
    "w1000": words(1000),
    "w2000": words(2000),
    "batch10": [words(100) for _ in range(10)],
}


def http_json(url, payload=None, timeout=120):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data,
                                 headers={"Content-Type": "application/json"} if data else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def wait_healthy(proc, timeout=120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if proc.poll() is not None:
            raise RuntimeError(f"server exited early rc={proc.returncode}")
        try:
            http_json(f"{BASE}/health", timeout=3)
            return time.time() - t0
        except Exception:
            time.time()
            time.sleep(0.5)
    raise RuntimeError("server not healthy in time")


def start_server(flags):
    log = open(os.path.expanduser("~/model_learning/embedding_service/logs/benchmark_server.log"), "a")
    log.write(f"\n[start] {time.strftime('%F %T')} flags={flags}\n")
    log.flush()
    proc = subprocess.Popen([LLAMA, "-m", MODEL, "--alias", "bench",
                             "--embedding", "--pooling", "last",
                             "-c", "8192", "-ub", "8192", "-np", "1",
                             "--host", "127.0.0.1", "--port", str(PORT)] + flags,
                            stdout=log, stderr=subprocess.STDOUT)
    cold = wait_healthy(proc)
    return proc, cold


def stop_server(proc):
    if proc.poll() is None:
        proc.send_signal(signal.SIGTERM)
        for _ in range(20):
            if proc.poll() is not None:
                break
            time.sleep(0.5)
        if proc.poll() is None:
            proc.kill()
    time.sleep(1.0)  # let the port release


class Sampler:
    """Samples process CPU% and iGPU busy% in a background thread."""

    def __init__(self, pid):
        self.pid = pid
        self.cpu_samples = []
        self.gpu_samples = []
        self.rss_kb = []
        self._stop = False

    def _proc_stat(self):
        with open(f"/proc/{self.pid}/stat") as f:
            parts = f.read().split()
        utime, stime = int(parts[13]), int(parts[14])
        rss = int(parts[23])  # pages
        return utime + stime, rss

    def run(self, seconds):
        hz = os.sysconf("SC_CLK_TCK")
        prev_t, prev_time = None, time.time()
        end = time.time() + seconds
        while time.time() < end and not self._stop:
            try:
                t, rss = self._proc_stat()
                self.rss_kb.append(rss * os.sysconf("SC_PAGE_SIZE") // 1024)
                if prev_t is not None:
                    dt = time.time() - prev_time
                    cpu = (t - prev_t) / hz / dt * 100.0
                    self.cpu_samples.append(round(cpu, 1))
                prev_t, prev_time = t, time.time()
                try:
                    self.gpu_samples.append(int(open(
                        f"/sys/class/drm/{IGPU_CARD}/device/gpu_busy_percent").read()))
                except Exception:
                    pass
            except Exception:
                pass
            time.sleep(1.0)
        self._stop = True


def embed(text, timeout=120):
    payload = {"model": "bench", "input": text}
    t0 = time.perf_counter()
    d = http_json(f"{BASE}/v1/embeddings", payload, timeout=timeout)
    dt = time.perf_counter() - t0
    tok = d.get("usage", {}).get("prompt_tokens")
    return dt, tok, len(d["data"][0]["embedding"])


def main_llm_probe():
    """One small completion against the main LLM; returns latency or None."""
    payload = {"model": "qwen",
               "messages": [{"role": "user", "content": "Say OK."}],
               "max_tokens": 8}
    try:
        t0 = time.perf_counter()
        d = http_json(f"{MAIN_LLM}/v1/chat/completions", payload, timeout=180)
        return round(time.perf_counter() - t0, 2), d.get("usage", {})
    except Exception as e:
        return None, str(e)[:120]


def pct(values, p):
    if not values:
        return None
    s = sorted(values)
    k = max(0, min(len(s) - 1, int(round(p / 100.0 * (len(s) - 1)))))
    return s[k]


def benchmark_config(name, flags, probe_before):
    print(f"\n=== config {name} ({' '.join(flags)}) ===", flush=True)
    result = {"config": name, "flags": flags}
    proc = None
    try:
        proc, cold = start_server(flags)
        result["cold_start_seconds"] = round(cold, 2)
        print(f"cold start: {cold:.1f}s", flush=True)

        # warmup
        for _ in range(3):
            embed(INPUTS["w100"])

        sampler = Sampler(proc.pid)
        import threading
        th = threading.Thread(target=sampler.run, args=(90,), daemon=True)
        th.start()

        result["inputs"] = {}
        for key, text in INPUTS.items():
            lats, toks = [], []
            dim = None
            for _ in range(REPS[key]):
                dt, tok, dim = embed(text)
                lats.append(round(dt, 4))
                if tok:
                    toks.append(tok)
            med = statistics.median(lats)
            result["inputs"][key] = {
                "reps": len(lats),
                "latencies_s": lats,
                "median_s": round(med, 4),
                "p95_s": round(pct(lats, 95), 4),
                "min_s": round(min(lats), 4),
                "max_s": round(max(lats), 4),
                "prompt_tokens": toks[0] if toks else None,
                "tokens_per_second": round(toks[0] / med, 1) if toks and med else None,
                "embedding_dim": dim,
            }
            print(f"  {key}: median {med:.3f}s p95 {pct(lats,95):.3f}s "
                  f"tok={toks[0] if toks else '?'} "
                  f"tps={round(toks[0]/med,1) if toks and med else '?'}", flush=True)

        time.sleep(5)  # let sampler finish its window
        th.join(timeout=15)
        result["cpu_util_percent"] = {
            "avg": round(statistics.mean(sampler.cpu_samples), 1) if sampler.cpu_samples else None,
            "max": max(sampler.cpu_samples) if sampler.cpu_samples else None,
            "samples": sampler.cpu_samples,
        }
        result["igpu_busy_percent"] = {
            "avg": round(statistics.mean(sampler.gpu_samples), 1) if sampler.gpu_samples else None,
            "max": max(sampler.gpu_samples) if sampler.gpu_samples else None,
        }
        result["rss_mb_avg"] = round(statistics.mean(sampler.rss_kb) / 1024, 1) if sampler.rss_kb else None
    finally:
        if proc:
            stop_server(proc)
    result["main_llm_probe_after"] = main_llm_probe()
    result["main_llm_probe_before"] = probe_before
    return result


def main():
    print("main LLM probe (idle baseline):", flush=True)
    probe = main_llm_probe()
    print("  ", probe, flush=True)

    results = {"started": time.strftime("%F %T"), "main_llm_idle_probe": probe, "configs": []}
    for name, flags in CONFIGS:
        results["configs"].append(benchmark_config(name, flags, probe))
    results["finished"] = time.strftime("%F %T")

    with open(RESULTS_PATH, "w") as f:
        json.dump(results, f, indent=1)
    print(f"\nresults written to {RESULTS_PATH}", flush=True)

    print("\n================ SUMMARY ================")
    hdr = f"{'config':<10} {'cold_s':>7} {'w100_med':>9} {'w100_tps':>9} {'w2000_med':>10} {'w2000_tps':>9} {'cpu%':>6} {'igpu%':>6} {'rss_mb':>7}"
    print(hdr)
    for r in results["configs"]:
        i100 = r["inputs"]["w100"]
        i2000 = r["inputs"]["w2000"]
        print(f"{r['config']:<10} {r['cold_start_seconds']:>7} {i100['median_s']:>9} "
              f"{str(i100['tokens_per_second']):>9} {i2000['median_s']:>10} "
              f"{str(i2000['tokens_per_second']):>9} "
              f"{str(r['cpu_util_percent']['avg']):>6} {str(r['igpu_busy_percent']['avg']):>6} "
              f"{str(r['rss_mb_avg']):>7}")
    print("main LLM probe idle vs after-benchmark:", probe, results["configs"][-1]["main_llm_probe_after"])


if __name__ == "__main__":
    main()