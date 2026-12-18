#!/usr/bin/env python3
"""End-to-end memory service round-trip test (runs ON the Ubuntu host).

Covers: store -> recall -> update/supersede -> forget -> verify-gone,
conversation archive + search, context assembly. Uses stdlib only.
"""
import json
import os
import sys
import time
import urllib.request
import urllib.error

API = os.environ.get("MEMORY_API", "http://127.0.0.1:8003")
CRED = os.path.expanduser("~/model_learning/embedding_service/config/credentials.env")
PROFILE = "embadding-model"

def token():
    for line in open(CRED):
        if line.startswith("MEMORY_SERVICE_TOKEN="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("no token found")

TOK = token()
FAILURES = []

def call(method, path, body=None, timeout=45):
    req = urllib.request.Request(API + path, method=method)
    req.add_header("Authorization", f"Bearer {TOK}")
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, data, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return {"_http_error": e.code, "_body": e.read().decode()[:300]}

def check(name, cond, detail=""):
    print(f"  {name:<55} {'PASS' if cond else 'FAIL'} {detail}")
    if not cond:
        FAILURES.append(name)

def texts(results):
    out = []
    for r in results:
        t = r.get("text") or r.get("chunk_text") or r.get("snippet") or ""
        out.append(t)
    return out

print("== 0. health ==")
h = call("GET", "/health")
check("health ok + db up", h.get("status") == "ok" and h.get("database") == "up", str(h))

print("== 1. store preference ==")
s = call("POST", "/memory/store", {
    "profile": PROFILE,
    "fact_text": "The user's favorite text editor is Helix.",
    "category": "personal_preferences", "importance": 0.8,
    "source": "acceptance_phase5"})
mid = s.get("memory_id")
check("store returns memory_id", bool(mid), str(s)[:120])
check("embedded flag true", s.get("embedded") is True)

print("== 2. recall (semantic) ==")
time.sleep(2)
r = call("POST", "/memory/search", {
    "profile": PROFILE, "query": "which text editor does the user like", "limit": 5})
res = r.get("results", [])
hit = [t for t in texts(res) if "Helix" in t]
check("recall finds the preference", len(hit) >= 1, f"results={len(res)}")

print("== 3. update / supersede ==")
u = call("POST", "/memory/update", {
    "memory_id": mid, "new_fact_text": "The user's favorite text editor is Neovim.",
    "reason": "acceptance test"})
nid = u.get("new_memory_id")
check("update returns successor id", bool(nid), str(u)[:120])
time.sleep(2)
r2 = call("POST", "/memory/search", {
    "profile": PROFILE, "query": "favorite text editor", "limit": 5})
res2 = r2.get("results", [])
cur = [x for x in res2 if "Neovim" in texts([x])[0]]
old_current = [x for x in res2 if "Helix" in texts([x])[0] and x.get("is_current")]
check("updated fact retrievable", len(cur) >= 1)
check("superseded fact not returned as current", len(old_current) == 0,
      f"helix_current={len(old_current)}")

print("== 4. forget ==")
d1 = call("DELETE", f"/memory/{mid}")
check("delete original", bool(d1.get("deleted")), str(d1)[:120])
d2 = call("DELETE", f"/memory/{nid}")
check("delete successor", bool(d2.get("deleted")), str(d2)[:120])
time.sleep(1)
r3 = call("POST", "/memory/search", {
    "profile": PROFILE, "query": "Helix Neovim text editor", "limit": 10})
# Only MEMORY records must be gone; conversation chunks from the live session
# may legitimately mention those words.
leftover = [t for t, x in zip(texts(r3.get("results", [])), r3.get("results", []))
            if x.get("source_type") == "memory" and ("Helix" in t or "Neovim" in t)]
check("deleted memories not retrievable", len(leftover) == 0, f"leftover={len(leftover)}")

print("== 5. conversation archive + search ==")
a = call("POST", "/conversation/archive", {
    "profile": PROFILE, "hermes_session_id": "acceptance-phase5-test",
    "title": "phase5 test conversation",
    "messages": [
        {"role": "user", "content": "I prefer concise answers with code examples."},
        {"role": "assistant", "content": "Understood — concise answers with code examples."}]})
check("conversation archived", bool(a.get("conversation_id")), str(a)[:150])
time.sleep(2)
cs = call("POST", "/conversation/search", {
    "profile": PROFILE, "query": "concise answers code examples", "limit": 3})
check("conversation searchable", len(cs.get("results", [])) >= 1,
      f"results={len(cs.get('results', []))}")

print("== 6. context assembly ==")
ca = call("POST", "/context/assemble", {
    "profile": PROFILE, "hermes_session_id": "acceptance-phase5-test",
    "query": "what editor does the user prefer"})
check("context/assemble responds", "_http_error" not in ca, str(ca)[:200])

print()
if FAILURES:
    print(f"RESULT: {len(FAILURES)} FAILURE(S): {FAILURES}")
    sys.exit(1)
print("RESULT: ALL PASS")