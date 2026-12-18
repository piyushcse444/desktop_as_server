"""hermes_memory_context — Embadding custom context engine for Hermes.

Enforces the user's context-management policy (spec section 12): keep the
LATEST N tokens of conversation history (default 150,000) in every outgoing
request whenever model capacity permits, older history stays searchable via
the local memory service, and the whole policy is driven by an external
YAML file with mtime-based hot reload.

Registered via ``context.engine: hermes_memory_context`` in config.yaml.
Policy file (authoritative copy):
    D:\\desktop_as_server\\Embadding_model\\config\\context-policy.yaml
Override with env var EMBADDING_POLICY_PATH.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from agent.context_engine import ContextEngine

logger = logging.getLogger("hermes_memory_context")

ENGINE_NAME = "hermes_memory_context"
DEFAULT_POLICY_PATH = r"D:\desktop_as_server\Embadding_model\config\context-policy.yaml"
RECALL_MARKER = "[Recalled memories"
SUMMARY_MARKER = "[Rolling summary"

# Lightweight durable-fact extraction patterns (spec section 10: rules first,
# main LLM only when necessary).
_FACT_PATTERNS = [
    (re.compile(r"\bmy name is ([A-Z][\w'-]+(?: [A-Z][\w'-]+){0,3})"), "user_identity"),
    (re.compile(r"\b(?:i|we) (?:prefer|like|love|want|need) ([^.!?]{5,120})", re.I), "personal_preferences"),
    (re.compile(r"\b(?:i use|i run|i work with|my setup is|my machine (?:runs|has)) ([^.!?]{5,120})", re.I), "software_configuration"),
    (re.compile(r"\bmy (?:birthday|date of birth) (?:is )?([^.!?]{4,40})", re.I), "user_identity"),
    (re.compile(r"\b(?:i am|i'm) (?:a|an) ([^.!?]{3,60}) (?:developer|engineer|student|designer|researcher|teacher|doctor)", re.I), "education"),
    (re.compile(r"\b(?:remember (?:that|this)|don'?t forget (?:that|this))[:\s,]*([^.!?]{5,150})", re.I), "user_defined"),
    (re.compile(r"\bmy (?:gpu|cpu|ram|laptop|desktop|server|os|operating system) (?:is |are )?([^.!?]{3,80})", re.I), "hardware_configuration"),
]


def _estimate_tokens(text: str) -> int:
    """Conservative rough token estimate; refined by Hermes' estimator when
    importable (spec section 14: conservative estimation when exact counting
    is unavailable)."""
    if not text:
        return 0
    try:
        from agent.model_metadata import estimate_tokens_rough
        n = estimate_tokens_rough(text)
        if n and n > 0:
            return int(n)
    except Exception:
        pass
    return max(1, len(text) // 4)


def _message_text(msg: dict) -> str:
    content = msg.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):  # multimodal parts
        out = []
        for part in content:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                out.append(part["text"])
        return "\n".join(out)
    return ""


def _message_tokens(msg: dict) -> int:
    n = _estimate_tokens(_message_text(msg))
    # Tool-call payloads and per-message overhead.
    n += len(json.dumps(msg.get("tool_calls") or [])) // 4
    return n + 4


def _scaled_reserve(context_length: int, budgets: dict) -> int:
    """Output reserve scaled for small contexts (a 30K reserve would starve
    a 64K model; the spec's 64K->~36K example implies a scaled reserve)."""
    reserve_target = int(budgets.get("output_reserve_target", 30000))
    if context_length <= 0:
        return reserve_target
    return min(reserve_target, max(8000, int(context_length * 0.25)))


def compute_history_budget(context_length: int, policy: dict) -> int:
    """Replicates the spec section 14 targets:
    >=250K context -> up to preferred_recent_tokens (150K);
    smaller models -> context_length * smaller_model_fraction (0.57 gives
    ~36K@64K, ~73K@128K, ~109K@192K — the spec's example table).
    Always capped by usable capacity after reserves."""
    hist = policy.get("history", {}) or {}
    budgets = policy.get("budgets", {}) or {}
    preferred = int(hist.get("preferred_recent_tokens", 150000))
    fraction = float(hist.get("smaller_model_fraction", 0.57))
    reserve = _scaled_reserve(context_length, budgets)
    safety = int(budgets.get("safety_buffer_target", 4144))
    if context_length <= 0:
        return preferred
    usable = max(8000, context_length - reserve - safety)
    if context_length >= 250000:
        target = min(preferred, usable)
    else:
        target = min(preferred, int(context_length * fraction), usable)
    return max(4000, target)


def _load_yaml_policy(path: Path) -> dict:
    """Parse the policy YAML. Prefers pyyaml (Hermes ships it); falls back to
    the tiny indentation parser so the engine never dies on config."""
    text = path.read_text(encoding="utf-8")
    try:
        import yaml
        data = yaml.safe_load(text) or {}
        return data.get("context_policy", {}) or {}
    except Exception:
        pass
    # Fallback: minimal parser (ints/floats/bools/strings, nested mappings).
    root: dict = {}
    stack = [(-1, root)]
    for raw in text.splitlines():
        if not raw.strip() or raw.strip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip())
        key, _, val = raw.strip().partition(":")
        val = val.strip().strip('"').strip("'")
        while len(stack) > 1 and stack[-1][0] >= indent:
            stack.pop()
        node = stack[-1][1]
        if not val:
            child: dict = {}
            node[key.strip()] = child
            stack.append((indent, child))
        else:
            if val.lower() in ("true", "false"):
                node[key.strip()] = val.lower() == "true"
            else:
                try:
                    node[key.strip()] = int(val)
                except ValueError:
                    try:
                        node[key.strip()] = float(val)
                    except ValueError:
                        node[key.strip()] = val
    return root.get("context_policy", {}) or {}


class PolicyCache:
    """Mtime-based hot reload (spec section 13: editing the YAML changes
    runtime behavior without restarting Hermes)."""

    def __init__(self, path: Path):
        self.path = path
        self._mtime = 0.0
        self._policy: dict = {}
        self._loaded_at = 0.0

    def get(self) -> dict:
        try:
            mtime = self.path.stat().st_mtime
        except OSError:
            return self._policy or _load_yaml_policy(DEFAULT_POLICY_PATH) \
                if DEFAULT_POLICY_PATH.exists() else {}
        if mtime != self._mtime or not self._policy:
            try:
                self._policy = _load_yaml_policy(self.path)
                self._mtime = mtime
                self._loaded_at = time.time()
            except Exception as exc:
                logger.warning("policy reload failed (%s); keeping previous", exc)
        return self._policy


class MemoryContextEngine(ContextEngine):
    """Latest-history context policy engine (150K tokens by default)."""

    def __init__(self):
        self.last_prompt_tokens = 0
        self.last_completion_tokens = 0
        self.last_total_tokens = 0
        self.threshold_tokens = 0
        self.context_length = 0
        self.compression_count = 0
        self.threshold_percent = 0.75
        self.protect_first_n = 3
        self.protect_last_n = 6
        self.history_budget = 0
        self.last_selection: dict = {}
        self._session_id = ""
        self._hermes_home = ""
        self._platform = ""
        self._archive_watermark_hash = ""
        self._policy_cache = PolicyCache(
            Path(os.environ.get("EMBADDING_POLICY_PATH", DEFAULT_POLICY_PATH)))
        self._mem_url = os.environ.get(
            "EMBADDING_MEMORY_URL", "http://127.0.0.1:8003")
        self._mem_token = ""
        tok_file = Path(os.environ.get(
            "EMBADDING_MEMORY_TOKEN_FILE",
            r"D:\desktop_as_server\Embadding_model\config\local-secrets\memory_service_token.txt"))
        if tok_file.exists():
            try:
                self._mem_token = tok_file.read_text(encoding="utf-8").strip()
            except OSError:
                pass

    # ------------------------------------------------------------- identity --
    @property
    def name(self) -> str:
        return ENGINE_NAME

    # --------------------------------------------------------------- policy --
    @property
    def policy(self) -> dict:
        return self._policy_cache.get()

    # ------------------------------------------------------------- lifecycle --
    def on_session_start(self, session_id: str, **kwargs) -> None:
        self._session_id = session_id or ""
        self._hermes_home = kwargs.get("hermes_home", "") or ""
        self._platform = kwargs.get("platform", "") or ""
        self._archive_watermark_hash = ""

    def on_session_end(self, session_id: str, messages: list) -> None:
        pass

    def on_session_reset(self) -> None:
        super().on_session_reset()
        self._archive_watermark_hash = ""
        self.last_selection = {}

    def update_model(self, model: str, context_length: int, base_url: str = "",
                     api_key: str = "", provider: str = "", api_mode: str = "") -> None:
        super().update_model(model, context_length, base_url, api_key, provider, api_mode)
        self.history_budget = compute_history_budget(context_length, self.policy)
        logger.info("engine model=%s context_length=%s history_budget=%s",
                    model, context_length, self.history_budget)

    def update_from_response(self, usage: dict) -> None:
        self.last_prompt_tokens = int(usage.get("prompt_tokens")
                                      or usage.get("input_tokens") or 0)
        self.last_completion_tokens = int(usage.get("completion_tokens")
                                          or usage.get("output_tokens") or 0)
        self.last_total_tokens = int(usage.get("total_tokens") or 0
                                     or self.last_prompt_tokens + self.last_completion_tokens)
        if self.context_length:
            self.threshold_tokens = int(self.context_length * self.threshold_percent)

    # ----------------------------------------------------------- selection ---
    def select_context(self, request_messages, *, conversation_messages=None,
                       incoming_message=None, budget_tokens: int = 0):
        pol = self.policy
        if not pol.get("enabled", True):
            return None
        hist_cfg = pol.get("history", {}) or {}
        if not hist_cfg.get("enabled", True):
            return None
        budgets = pol.get("budgets", {}) or {}
        context_length = budget_tokens or self.context_length or 0
        reserve = _scaled_reserve(context_length, budgets)
        safety = int(budgets.get("safety_buffer_target", 4144))
        history_budget = (compute_history_budget(context_length, pol)
                          if context_length else self.history_budget)
        if history_budget <= 0:
            return None

        # Split: leading system block (never blindly truncated) vs the rest.
        split = 0
        for m in request_messages:
            if m.get("role") == "system":
                split += 1
            else:
                break
        system_msgs = request_messages[:split]
        rest = request_messages[split:]
        system_tokens = sum(_message_tokens(m) for m in system_msgs)

        total_rest = sum(_message_tokens(m) for m in rest)
        # Hysteresis: only re-cut when meaningfully over budget, so the
        # prompt-cache prefix stays stable across turns (spec section 16).
        if total_rest <= history_budget * 1.02:
            return None

        # Optional blocks (retrieved memories, rolling summaries) are dropped
        # first, then older history is trimmed (spec section 14 order).
        optional_idx = [i for i, m in enumerate(rest)
                        if _message_text(m).lstrip().startswith((RECALL_MARKER, SUMMARY_MARKER))]
        optional_tokens = sum(_message_tokens(rest[i]) for i in optional_idx)

        keep_from = _select_latest_window(rest, history_budget,
                                          preserve_latest=hist_cfg.get(
                                              "preserve_latest_user_request", True),
                                          preserve_tool_pairs=hist_cfg.get(
                                              "preserve_tool_pairs", True),
                                          min_messages=2)
        selected_rest = rest[keep_from:]
        # Drop optional blocks that fall outside the kept window automatically;
        # if the window still overflows, drop the optional blocks entirely.
        kept_tokens = sum(_message_tokens(m) for m in selected_rest)
        if context_length and system_tokens + kept_tokens + reserve + safety > context_length:
            selected_rest = [m for m in selected_rest
                             if not _message_text(m).lstrip().startswith((RECALL_MARKER, SUMMARY_MARKER))]
            kept_tokens = sum(_message_tokens(m) for m in selected_rest)

        selected = system_msgs + selected_rest
        if not selected:
            return None

        dropped = len(rest) - len(selected_rest)
        self.last_selection = {
            "at": time.time(),
            "history_budget": history_budget,
            "selected_tokens_est": kept_tokens,
            "system_tokens_est": system_tokens,
            "messages_selected": len(selected),
            "messages_dropped": dropped,
            "context_length": context_length,
            "fits_hard_limit": (not context_length or
                                system_tokens + kept_tokens + reserve + safety <= context_length),
        }
        if not self.last_selection["fits_hard_limit"]:
            logger.warning("context selection cannot fit hard limit (est %s + reserve %s + safety %s > %s); "
                           "host compression will take over",
                           system_tokens + kept_tokens, reserve, safety, context_length)
        if dropped:
            logger.info("selected latest %s tokens of history (budget %s); dropped %s older messages",
                        kept_tokens, history_budget, dropped)
        return selected

    # ------------------------------------------------------------ compression --
    def should_compress(self, prompt_tokens=None) -> bool:
        tokens = prompt_tokens if prompt_tokens is not None else self.last_prompt_tokens
        if not self.threshold_tokens:
            return False
        return tokens >= self.threshold_tokens

    def compress(self, messages, current_tokens=None, focus_topic=None,
                 force=False, memory_context=""):
        """LLM-free extractive compaction: keep the newest messages that fit
        the threshold, mark the archived portion (retrievable via memory
        service). The 150K-window policy normally makes this rare."""
        messages = list(messages)
        split = 0
        for m in messages:
            if m.get("role") == "system":
                split += 1
            else:
                break
        system_msgs = messages[:split]
        rest = messages[split:]
        threshold = self.threshold_tokens or int((self.context_length or 0) * 0.75) or 60000
        budget = max(4000, int(threshold * 0.9))
        total = sum(_message_tokens(m) for m in rest)
        if total <= budget:
            return messages
        keep_from = _select_latest_window(rest, budget, preserve_latest=True,
                                          preserve_tool_pairs=True, min_messages=2)
        kept = rest[keep_from:]
        dropped = rest[:keep_from]
        marker = {
            "role": "user",
            "content": (f"{SUMMARY_MARKER}] Earlier conversation archived to local memory "
                        f"({len(dropped)} messages, ~{total - sum(_message_tokens(m) for m in kept)} tokens). "
                        f"Retrieve with memory_recall or the memory service. "
                        f"Original messages are preserved in the session history."),
        }
        self.compression_count += 1
        return system_msgs + [marker] + kept

    # ------------------------------------------------------------- turn hook --
    def on_turn_complete(self, messages, usage=None, **kwargs) -> None:
        pol = self.policy
        mem_cfg = pol.get("memory", {}) or {}
        if not mem_cfg.get("archive_conversations", True):
            return
        if not self._session_id:
            return
        try:
            self._archive_turn(messages)
        except Exception:
            logger.debug("turn archive failed (non-fatal)", exc_info=True)

    def _profile_name(self) -> str:
        if self._hermes_home:
            return Path(self._hermes_home).name or "default"
        return os.environ.get("HERMES_PROFILE", "default")

    def _post(self, path: str, payload: dict, timeout: float = 10.0):
        req = urllib.request.Request(
            self._mem_url + path,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json",
                     **({"Authorization": f"Bearer {self._mem_token}"} if self._mem_token else {})})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())

    def _archive_turn(self, messages: list) -> None:
        """Incremental archive: only messages after the last archived hash."""
        if not messages:
            return
        # Locate the watermark.
        start = 0
        if self._archive_watermark_hash:
            for i, m in enumerate(messages):
                if hashlib.sha256(
                        (m.get("role", "") + "|" + _message_text(m)).encode()
                ).hexdigest() == self._archive_watermark_hash:
                    start = i + 1
                    break
        new_msgs = [m for m in messages[start:]
                    if m.get("role") in ("user", "assistant", "tool")
                    and _message_text(m).strip()]
        if not new_msgs:
            return
        payload_msgs = [{
            "role": m.get("role", "user"),
            "content": _message_text(m)[:20000],
            "turn_index": i,
        } for i, m in enumerate(new_msgs)]
        self._post("/conversation/archive", {
            "profile": self._profile_name(),
            "hermes_session_id": self._session_id,
            "platform": self._platform or None,
            "messages": payload_msgs,
        }, timeout=15)
        self._archive_watermark_hash = hashlib.sha256(
            (new_msgs[-1].get("role", "") + "|" + _message_text(new_msgs[-1])).encode()
        ).hexdigest()
        # Lightweight durable-fact extraction (user messages only).
        self._extract_facts(new_msgs)

    def _extract_facts(self, new_msgs: list) -> None:
        for m in new_msgs:
            if m.get("role") != "user":
                continue
            text = _message_text(m)
            if len(text) < 12 or len(text) > 2000:
                continue
            low = text.lower().strip()
            if low in {"hi", "hey", "hello", "ok", "thanks", "continue", "yes", "no"}:
                continue
            for pattern, category in _FACT_PATTERNS:
                match = pattern.search(text)
                if match:
                    fact = (match.group(0) if match.lastindex is None
                            else match.group(0))[:300]
                    try:
                        self._post("/memory/store", {
                            "profile": self._profile_name(),
                            "fact_text": fact,
                            "category": category,
                            "importance": 0.7,
                            "confidence": 0.6,
                            "source": "auto_extraction",
                            "provenance": {"session_id": self._session_id},
                        }, timeout=10)
                    except Exception:
                        logger.debug("fact store failed (non-fatal)", exc_info=True)
                    break  # one fact per turn max (lightweight rules only)

    # ---------------------------------------------------------------- status ---
    def get_status(self) -> dict:
        status = super().get_status()
        status.update({
            "engine": ENGINE_NAME,
            "history_budget": self.history_budget,
            "policy_file": str(self._policy_cache.path),
            "last_selection": self.last_selection,
            "session_id": self._session_id,
        })
        return status


# --------------------------------------------------------------- selection --
def _select_latest_window(messages: list, token_budget: int, *,
                          preserve_latest: bool = True,
                          preserve_tool_pairs: bool = True,
                          min_messages: int = 2) -> int:
    """Return the index to keep from (messages[idx:]).

    Walks backwards accumulating tokens until the budget is exhausted, then
    expands the cut backwards so tool-call/tool-result groups stay intact
    (spec section 12: keep complete tool-call and tool-result groups
    together) and the latest user request is never dropped."""
    if not messages:
        return 0
    used = 0
    cut = len(messages)
    for i in range(len(messages) - 1, -1, -1):
        t = _message_tokens(messages[i])
        if used + t > token_budget and cut < len(messages):
            cut = i + 1
            break
        used += t
        cut = i
    else:
        cut = 0
    # Always keep at least min_messages (and the latest user request).
    cut = max(0, min(cut, len(messages) - min_messages))
    if preserve_latest:
        for i in range(len(messages) - 1, -1, -1):
            if messages[i].get("role") == "user":
                cut = min(cut, i)
                break
    if preserve_tool_pairs and cut > 0:
        # If the cut lands in the middle of a tool group, pull it back to the
        # assistant message that issued the tool_calls.
        for i in range(cut, len(messages)):
            m = messages[i]
            if m.get("role") == "assistant" and m.get("tool_calls"):
                # find the last message of this group
                j = i + 1
                while j < len(messages) and messages[j].get("role") == "tool":
                    j += 1
                if cut > i:
                    cut = i  # keep the whole group
            if messages[i].get("role") == "tool" and cut > 0:
                # orphan tool result: pull back to its assistant message
                k = i - 1
                while k >= 0 and messages[k].get("role") == "tool":
                    k -= 1
                if k >= 0 and messages[k].get("role") == "assistant":
                    cut = min(cut, k)
    return cut


# ------------------------------------------------------------ registration --
def register_context_engine(engine=None):
    """Entry point used by Hermes' user-plugin loader."""
    return engine if engine is not None else MemoryContextEngine()