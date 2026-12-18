"""Synthetic context-engine tests (no live LLM): policy budgets, latest-window
selection, tool-pair integrity, system-prompt preservation, hard-limit fit."""
import importlib.util
import os
import sys

HERMES_SRC = os.path.expandvars(r"%LOCALAPPDATA%\hermes\hermes-agent")
sys.path.insert(0, HERMES_SRC)
os.environ.setdefault("HERMES_HOME", os.path.expandvars(
    r"%LOCALAPPDATA%\hermes\profiles\embadding-model"))

PLUGIN = r"D:\desktop_as_server\Embadding_model\src\hermes_integration\hermes_memory_context\__init__.py"
spec = importlib.util.spec_from_file_location("hmc", PLUGIN)
hmc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hmc)

engine = hmc.MemoryContextEngine()

# --- budget computation (spec section 14 table) -----------------------------
cases = [(64000, 36000), (128000, 75000), (192000, 112000),
         (250000, 150000), (256000, 150000), (512000, 150000), (1000000, 150000)]
policy = {"history": {"preferred_recent_tokens": 150000, "smaller_model_fraction": 0.57},
          "budgets": {"output_reserve_target": 30000, "safety_buffer_target": 4144}}
print("== history budget targets ==")
ok = True
for ctx, expected in cases:
    got = hmc.compute_history_budget(ctx, policy)
    # expected within tolerance (spec examples are approximate)
    tol = expected * 0.08
    status = "PASS" if abs(got - expected) <= tol else "FAIL"
    if status == "FAIL":
        ok = False
    print(f"  {ctx:>8} ctx -> budget {got:>7} (spec ~{expected}) {status}")

# --- synthetic conversation builder -----------------------------------------
def make_msgs(n_user_msgs, words_per=500, with_tools=False):
    msgs = [{"role": "system", "content": "You are Hermes. " + "system rules. " * 50}]
    for i in range(n_user_msgs):
        msgs.append({"role": "user",
                     "content": f"MSG{i:04d} " + f"word{i % 97} " * words_per})
        if with_tools and i % 5 == 2:
            msgs.append({"role": "assistant", "content": "",
                         "tool_calls": [{"id": f"call_{i}", "type": "function",
                                         "function": {"name": "js", "arguments": "{}"}}]})
            msgs.append({"role": "tool", "tool_call_id": f"call_{i}",
                         "content": "tool result " * 50})
        else:
            msgs.append({"role": "assistant",
                         "content": f"ANS{i:04d} " + f"reply{i % 89} " * words_per})
    return msgs

def tokens(msgs):
    return sum(hmc._message_tokens(m) for m in msgs)

# --- Test 7: 200K-token synthetic conversation, 250K context ----------------
print("\n== selection tests (250K context) ==")
msgs = make_msgs(120, words_per=500, with_tools=True)
total = tokens(msgs)
engine.update_model("qwen", 250000)
print(f"  synthetic conversation: {len(msgs)} msgs, ~{total} tokens; "
      f"history_budget={engine.history_budget}")
selected = engine.select_context(msgs, budget_tokens=250000)
assert selected is not None, "selection should trigger (conversation over budget)"
sel_tokens = tokens(selected)
sys_msgs = [m for m in selected if m.get("role") == "system"]
assert len(sys_msgs) == 1 and sys_msgs[0]["content"] == msgs[0]["content"], "system prompt preserved"
# latest user request intact: last non-system message must match the original tail
tail_orig = [m for m in msgs if m.get("role") != "system"][-3:]
tail_sel = [m for m in selected if m.get("role") != "system"][-3:]
assert [m["content"][:40] for m in tail_orig] == [m["content"][:40] for m in tail_sel], "latest messages intact"
# chronological order preserved (identity match; select_context returns the
# same dict objects it was given)
index_of = {id(m): i for i, m in enumerate(msgs)}
order = [index_of[id(sm)] for sm in selected if sm.get("role") != "system"]
assert order == sorted(order), "chronological order preserved"
print(f"  selected {len(selected)} msgs ~{sel_tokens} tokens (budget {engine.history_budget}) "
      f"-> {'PASS' if sel_tokens <= engine.history_budget * 1.05 else 'FAIL'}")
ok = ok and sel_tokens <= engine.history_budget * 1.05

# --- Test 11: tool-call/tool-result groups intact ---------------------------
tool_groups = 0
for m in selected:
    if m.get("role") == "assistant" and m.get("tool_calls"):
        ids = {tc["id"] for tc in m["tool_calls"]}
        idx = selected.index(m)
        results = set()
        for nxt in selected[idx + 1:]:
            if nxt.get("role") == "tool":
                results.add(nxt.get("tool_call_id"))
            else:
                break
        assert ids <= results, f"tool group split: {ids} vs {results}"
        tool_groups += 1
print(f"  tool groups fully intact: {tool_groups} groups {'PASS' if tool_groups > 0 else 'FAIL'}")
ok = ok and tool_groups > 0

# --- hard-limit fit (Test 10 preview: 64K context) --------------------------
print("\n== hard-limit fit ==")
engine.update_model("small-model", 64000)
print(f"  64K ctx -> history_budget={engine.history_budget}")
selected = engine.select_context(msgs, budget_tokens=64000)
sel_tokens = tokens(selected)
sys_tokens = hmc._message_tokens(selected[0])
reserve_64k = hmc._scaled_reserve(64000, {"output_reserve_target": 30000})
total_req = sel_tokens + sys_tokens + reserve_64k + 4144
print(f"  selected ~{sel_tokens} toks + system {sys_tokens} + reserve {reserve_64k} + safety 4144 = {total_req} vs 64000 "
      f"-> {'PASS' if total_req <= 64000 else 'FAIL'}")
ok = ok and total_req <= 64000

# --- hysteresis: small conversation -> None (no cache break) ----------------
small = make_msgs(4, words_per=200)
engine.update_model("qwen", 250000)
assert engine.select_context(small, budget_tokens=250000) is None, "small convo must pass through"
print("\n== hysteresis ==")
print("  small conversation -> None (request untouched) PASS")

# --- provider smoke test (service reachable through tunnel) -----------------
print("\n== memory provider smoke ==")
pspec = importlib.util.spec_from_file_location(
    "hlm", r"D:\desktop_as_server\Embadding_model\src\hermes_integration\hermes_local_memory\__init__.py")
hlm = importlib.util.module_from_spec(pspec)
pspec.loader.exec_module(hlm)
prov = hlm.LocalMemoryProvider()
print(f"  is_available (token file): {prov.is_available()}")
prov.initialize("test-session-001", hermes_home=os.environ["HERMES_HOME"],
                platform="test", agent_context="primary")
out = prov.prefetch("what gpu does the user have", session_id="test-session-001")
print(f"  prefetch (DB down -> expect graceful empty): {out!r:.60}... len={len(out)}")
print(f"  trivial prompt skipped: {prov.prefetch('hi')!r}")

print("\nRESULT:", "ALL PASS" if ok else "SOME FAILURES")