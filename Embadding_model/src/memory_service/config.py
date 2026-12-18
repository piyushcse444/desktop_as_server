"""Configuration loading for the memory service.

Secrets live in ~/model_learning/embedding_service/config/credentials.env
(chmod 600, never in docs). Policy defaults come from the deployed copy of
context-policy.yaml (the Windows-side D:\desktop_as_server\Embadding_model\
config\context-policy.yaml is the authoritative copy; sync via
scripts/windows/sync_policy.ps1).
"""
import os
import re
from pathlib import Path

SVC_DIR = Path(os.path.expanduser("~/model_learning/embedding_service"))
CRED_FILE = SVC_DIR / "config" / "credentials.env"
POLICY_FILE = SVC_DIR / "config" / "context-policy.yaml"
LOG_DIR = SVC_DIR / "logs"


def load_credentials() -> dict:
    creds = {}
    if CRED_FILE.exists():
        for line in CRED_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            creds[k.strip()] = v.strip().strip('"').strip("'")
    # Environment overrides win (useful for tests).
    for k in ("MEMORY_SERVICE_TOKEN", "AI_MEMORY_DB_URL", "EMBEDDING_BASE_URL"):
        if os.environ.get(k):
            creds[k] = os.environ[k]
    return creds


def load_policy() -> dict:
    """Minimal YAML subset parser (stdlib only) for the policy file.

    Returns the parsed 'context_policy' mapping. Falls back to built-in
    defaults if the file is missing — the service must never die on config.
    """
    defaults = {
        "history": {"preferred_recent_tokens": 150000, "smaller_model_fraction": 0.57},
        "retrieval": {"max_tokens": 15000, "max_results": 20},
        "memory": {"chunk_min_tokens": 400, "chunk_max_tokens": 800,
                   "chunk_overlap_tokens": 75},
        "privacy": {"redact_secrets": True},
    }
    if not POLICY_FILE.exists():
        return defaults
    try:
        import yaml  # optional; pyyaml installed in the service venv
        with open(POLICY_FILE, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        pol = data.get("context_policy", {})
        for section, vals in defaults.items():
            merged = dict(vals)
            merged.update(pol.get(section) or {})
            pol[section] = merged
        return pol
    except Exception:
        return _parse_simple(POLICY_FILE)


def _parse_simple(path: Path) -> dict:
    """Tiny indentation-based fallback parser (ints/floats/bools/strings only)."""
    result, stack = {}, [(-1, {})]
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.strip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip())
        key, _, val = raw.strip().partition(":")
        val = val.strip().strip('"').strip("'")
        node = stack[-1][1]
        while stack and stack[-1][0] >= indent:
            stack.pop()
        node = stack[-1][1]
        if val == "":
            child = {}
            node[key] = child
            stack.append((indent, child))
        else:
            if val.lower() in ("true", "false"):
                node[key] = val.lower() == "true"
            else:
                try:
                    node[key] = int(val)
                except ValueError:
                    try:
                        node[key] = float(val)
                    except ValueError:
                        node[key] = val
    return result.get("context_policy", {}) or {}


CREDS = load_credentials()
POLICY = load_policy()
_policy_mtime = None
try:
    _policy_mtime = POLICY_FILE.stat().st_mtime
except OSError:
    pass


def reload_policy_if_changed():
    """Hot-reload the deployed policy when its mtime changes (spec: changing
    the policy file changes runtime behavior; documented reload procedure)."""
    global POLICY, _policy_mtime
    try:
        m = POLICY_FILE.stat().st_mtime
    except OSError:
        return
    if _policy_mtime is not None and m != _policy_mtime:
        POLICY = load_policy()
        _policy_mtime = m
    elif _policy_mtime is None:
        _policy_mtime = m

DB_URL = CREDS.get("AI_MEMORY_DB_URL",
                   "postgresql://ai_memory_app:CHANGE_ME@127.0.0.1:5432/ai_memory")
SERVICE_TOKEN = CREDS.get("MEMORY_SERVICE_TOKEN", "")
EMBEDDING_BASE_URL = CREDS.get("EMBEDDING_BASE_URL",
                               os.environ.get("EMBEDDING_BASE_URL", "http://127.0.0.1:8002/v1"))
EMBEDDING_ALIAS = "qwen-embedding"
EMBEDDING_DIM = 1024

# Secret redaction patterns (spec section 9).
REDACT_PATTERNS = [
    re.compile(r"(?i)\b(?:api[_-]?key|token|secret|password|passwd|credential)\b\s*[:=]\s*\S+"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{16,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\b(?:sk|pk|rk|ghp|gho|xox[baprs])-[A-Za-z0-9]{12,}\b"),
    re.compile(r"\b(?:\d[ -]?){13,19}\b"),  # long digit runs (cards/accounts)
]


def redact(text: str) -> str:
    if not text:
        return text
    out = text
    for pat in REDACT_PATTERNS:
        out = pat.sub(lambda m: m.group(0).split(":")[0].split("=")[0].strip() + ": [REDACTED]"
                      if ("=" in m.group(0) or ":" in m.group(0)) else "[REDACTED]", out)
    return out