#!/usr/bin/env python3
"""test_embedding.py — functional verification of the embedding service.

Verifies (spec section 7):
  - GET /health, GET /v1/models, POST /v1/embeddings
  - vector dimensions + L2 normalization
  - semantic similarity: related vs unrelated pairs
  - English, Hindi, Hinglish, source code, technical documentation
Exit code 0 = all checks passed.
"""
import json
import math
import sys
import urllib.request

BASE = "http://127.0.0.1:8002"


def http_json(url, payload=None, timeout=60):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data,
                                 headers={"Content-Type": "application/json"} if data else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def embed(text):
    d = http_json(f"{BASE}/v1/embeddings", {"model": "qwen-embedding", "input": text})
    return d["data"][0]["embedding"], d.get("usage", {})


def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    return dot / (na * nb)


FAILURES = []


def check(name, ok, detail=""):
    status = "PASS" if ok else "FAIL"
    print(f"[{status}] {name}" + (f" — {detail}" if detail else ""))
    if not ok:
        FAILURES.append(name)


def main():
    # 1. endpoints
    try:
        http_json(f"{BASE}/health", timeout=5)
        check("GET /health", True)
    except Exception as e:
        check("GET /health", False, str(e))
        sys.exit(1)

    models = http_json(f"{BASE}/v1/models")
    names = [m.get("name") or m.get("id") for m in models.get("models", models.get("data", []))]
    check("GET /v1/models lists qwen-embedding", "qwen-embedding" in names, str(names))

    # 2. dimensions + normalization
    vec, usage = embed("Hello world, this is a dimension check.")
    check("embedding dimension == 1024", len(vec) == 1024, f"got {len(vec)}")
    norm = math.sqrt(sum(x * x for x in vec))
    check("L2 normalization (norm ~ 1.0)", abs(norm - 1.0) < 0.01, f"norm={norm:.6f}")
    check("usage.prompt_tokens reported", usage.get("prompt_tokens", 0) > 0, str(usage))

    # 3. semantic similarity — English
    pairs_en = [
        (("The cat is sitting on the mat.", "A feline rests upon a rug."), True),
        (("The cat is sitting on the mat.", "Quarterly revenue grew 12% year over year."), False),
        (("How do I reset my password?", "What is the procedure to change my account password?"), True),
        (("How do I reset my password?", "The soup contains tomatoes and basil."), False),
    ]
    for i, ((a, b), expect_sim) in enumerate(pairs_en):
        va, _ = embed(a)
        vb, _ = embed(b)
        sim = cosine(va, vb)
        ok = sim > 0.5 if expect_sim else sim < 0.4
        check(f"EN semantic pair {i+1} ({'similar' if expect_sim else 'unrelated'})", ok, f"cosine={sim:.3f}")

    # 4. Hindi
    pairs_hi = [
        (("मैं आज बाजार जाने वाला हूँ।", "मैं आज दुकान पर जाऊँगा।"), True),
        (("मैं आज बाजार जाने वाला हूँ।", "कम्प्यूटर की यादृच्छिक स्मृति अत्यंत महत्वपूर्ण है।"), False),
    ]
    for i, ((a, b), expect_sim) in enumerate(pairs_hi):
        va, _ = embed(a)
        vb, _ = embed(b)
        sim = cosine(va, vb)
        ok = sim > 0.5 if expect_sim else sim < 0.4
        check(f"HI semantic pair {i+1} ({'similar' if expect_sim else 'unrelated'})", ok, f"cosine={sim:.3f}")

    # 5. Hinglish
    pairs_hx = [
        (("Mera laptop boot nahi ho raha hai.", "My laptop is not starting up."), True),
        (("Mera laptop boot nahi ho raha hai.", "Aaj mausam bahut achcha hai."), False),
    ]
    for i, ((a, b), expect_sim) in enumerate(pairs_hx):
        va, _ = embed(a)
        vb, _ = embed(b)
        sim = cosine(va, vb)
        ok = sim > 0.5 if expect_sim else sim < 0.4
        check(f"Hinglish semantic pair {i+1} ({'similar' if expect_sim else 'unrelated'})", ok, f"cosine={sim:.3f}")

    # 6. source code vs prose
    code = "def fibonacci(n):\n    if n <= 1:\n        return n\n    return fibonacci(n-1) + fibonacci(n-2)\n"
    code_related = "A recursive Python function that computes the Fibonacci sequence."
    code_unrelated = "The recipe calls for two cups of flour and a pinch of salt."
    vc, _ = embed(code)
    vr, _ = embed(code_related)
    vu, _ = embed(code_unrelated)
    sim_r, sim_u = cosine(vc, vr), cosine(vc, vu)
    check("code ~ code-description", sim_r > sim_u, f"cos={sim_r:.3f} vs {sim_u:.3f}")

    # 7. technical documentation
    doc = ("The deployment pipeline builds the Docker image, runs unit tests, "
           "pushes to the registry, and rolls out to the Kubernetes cluster "
           "with a blue-green strategy and automatic rollback on health-check failure.")
    doc_related = "CI/CD process for containerized services with automated rollback."
    doc_unrelated = "Grandma knitted a scarf for the winter holidays."
    vd, _ = embed(doc)
    vdr, _ = embed(doc_related)
    vdu, _ = embed(doc_unrelated)
    sim_dr, sim_du = cosine(vd, vdr), cosine(vd, vdu)
    check("doc ~ doc-summary", sim_dr > sim_du, f"cos={sim_dr:.3f} vs {sim_du:.3f}")

    # 8. batch input
    d = http_json(f"{BASE}/v1/embeddings",
                  {"model": "qwen-embedding", "input": ["first doc", "second doc", "third doc"]})
    check("batch input returns 3 vectors", len(d["data"]) == 3, f"got {len(d['data'])}")

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURE(S): {FAILURES}")
        sys.exit(1)
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()