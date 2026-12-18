"""Embedding server client (llama.cpp :8002). Fail-open: returns None when
the embedding server is unreachable so callers can fall back to keyword
search (spec section 11)."""
import json
import time
import urllib.error
import urllib.request

import config

_last_failure = 0.0
_failure_cooldown = 20.0  # seconds between retries after a failure


def embed(texts, timeout=30.0):
    """Embed one text or list of texts. Returns list of vectors, or None."""
    global _last_failure
    if time.time() - _last_failure < _failure_cooldown and _last_failure:
        return None
    payload = {"model": config.EMBEDDING_ALIAS,
               "input": texts if isinstance(texts, list) else texts}
    req = urllib.request.Request(
        config.EMBEDDING_BASE_URL + "/embeddings",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read())
        return [item["embedding"] for item in d["data"]]
    except Exception:
        _last_failure = time.time()
        return None


def server_status():
    """Health + model metadata for /embedding/status and the dashboard."""
    try:
        with urllib.request.urlopen(config.EMBEDDING_BASE_URL + "/models", timeout=5) as r:
            models = json.loads(r.read())
        entries = models.get("data") or models.get("models", [])
        info = {}
        for e in entries:
            if isinstance(e, dict) and e.get("meta"):
                info = e["meta"]
                break
        return {
            "reachable": True,
            "base_url": config.EMBEDDING_BASE_URL,
            "models": [e.get("name") or e.get("id") for e in entries],
            "dimensions": info.get("n_embd"),
            "context_length": info.get("n_ctx"),
            "quantization": info.get("ftype"),
        }
    except Exception as e:
        return {"reachable": False, "base_url": config.EMBEDDING_BASE_URL,
                "error": str(e)[:200]}