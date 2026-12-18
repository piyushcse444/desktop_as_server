"""Memory service — FastAPI app (Ubuntu localhost :8003).

Endpoints (spec section 18):
  GET  /health                  GET /stats
  POST /memory/store            POST /memory/search
  POST /memory/update           DELETE /memory/{id}
  POST /memory/forget_conversation
  POST /conversation/archive    POST /conversation/search
  POST /context/assemble        GET  /context/policy
  GET  /embedding/status
"""
import hashlib
import json
import os
import re
import secrets
import threading
import time
import traceback
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import chunking
import config
import db
import embedding_client
import search

SERVICE_VERSION = "1.0.0"


# --------------------------------------------------------------------- auth --
def check_auth(request: Request):
    token = config.SERVICE_TOKEN
    if not token:
        return  # no token configured (fresh setup) — localhost-only service
    header = request.headers.get("authorization", "")
    if header.startswith("Bearer ") and secrets.compare_digest(header[7:], token):
        return
    raise HTTPException(status_code=401, detail="missing or bad bearer token")


# ------------------------------------------------------------- bootstrapping --
def ensure_identity(profile: str, project_key: str = "general",
                    hermes_home: str = None, display_name: str = "piyush"):
    """Get-or-create user/profile/project rows. Returns (user_id, profile_id, project_id)."""
    rows = db.query("SELECT id FROM users WHERE display_name = %s", [display_name])
    if rows:
        user_id = rows[0][0]
    else:
        rows = db.query(
            "INSERT INTO users (display_name) VALUES (%s) RETURNING id", [display_name])
        user_id = rows[0][0]
    rows = db.query(
        "SELECT id FROM agent_profiles WHERE user_id = %s AND profile_name = %s",
        [user_id, profile])
    if rows:
        profile_id = rows[0][0]
        if hermes_home:
            db.execute("UPDATE agent_profiles SET hermes_home = %s WHERE id = %s",
                       [hermes_home, profile_id])
    else:
        rows = db.query(
            """INSERT INTO agent_profiles (user_id, profile_name, hermes_home)
               VALUES (%s, %s, %s) RETURNING id""", [user_id, profile, hermes_home])
        profile_id = rows[0][0]
    rows = db.query(
        "SELECT id FROM projects WHERE user_id = %s AND project_key = %s",
        [user_id, project_key])
    if rows:
        project_id = rows[0][0]
    else:
        rows = db.query(
            """INSERT INTO projects (user_id, project_key, display_name)
               VALUES (%s, %s, %s) RETURNING id""", [user_id, project_key, project_key])
        project_id = rows[0][0]
    return user_id, profile_id, project_id


def active_model_version_id():
    rows = db.query("SELECT id FROM embedding_model_versions WHERE is_active LIMIT 1")
    return rows[0][0] if rows else None


def ensure_model_version_registered():
    """Register the running embedding model (idempotent) and mark it active."""
    status = embedding_client.server_status()
    if not status.get("reachable"):
        return None
    name = config.EMBEDDING_ALIAS
    rows = db.query(
        "SELECT id FROM embedding_model_versions WHERE model_name = %s AND dimensions = %s",
        [name, config.EMBEDDING_DIM])
    if rows:
        db.execute("UPDATE embedding_model_versions SET is_active = true WHERE id = %s",
                   [rows[0][0]])
        return rows[0][0]
    rows = db.query(
        """INSERT INTO embedding_model_versions
           (model_name, model_file, gguf_sha256, dimensions, pooling, quantization,
            context_length, is_active)
           VALUES (%s, %s, %s, %s, 'last', %s, %s, true) RETURNING id""",
        [name, status.get("models", [name])[0], None,
         status.get("dimensions") or config.EMBEDDING_DIM,
         status.get("quantization"), status.get("context_length")])
    return rows[0][0]


# ------------------------------------------------------------------- models --
class StoreMemory(BaseModel):
    profile: str
    fact_text: str = Field(min_length=1)
    category: str = "user_defined"
    importance: float = 0.7
    confidence: float = 0.9
    source: str = "manual"
    project: str = "general"
    provenance: dict = Field(default_factory=dict)


class SearchRequest(BaseModel):
    query: str = Field(min_length=1)
    profile: str
    project: str | None = None
    categories: list[str] | None = None
    limit: int = 20
    max_tokens: int | None = None
    exclude_hashes: list[str] | None = None
    source_filter: str | None = None  # 'memory' | 'chunk' | None


class UpdateMemory(BaseModel):
    memory_id: str
    new_fact_text: str
    reason: str = "user update"


class ArchiveMessage(BaseModel):
    role: str
    content: str = ""
    turn_index: int | None = None
    tool_call_id: str | None = None
    hermes_message_id: str | None = None
    created_at: str | None = None


class ArchiveRequest(BaseModel):
    profile: str
    hermes_session_id: str
    platform: str | None = None
    project: str = "general"
    hermes_home: str | None = None
    messages: list[ArchiveMessage]
    title: str | None = None


class ContextAssemble(BaseModel):
    profile: str
    hermes_session_id: str
    query: str = ""
    project: str = "general"
    max_results: int | None = None
    exclude_hashes: list[str] | None = None


class ForgetConversation(BaseModel):
    conversation_id: str | None = None
    hermes_session_id: str | None = None
    profile: str
    delete_source_messages: bool = False


# --------------------------------------------------------------------- app ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    stop = threading.Event()
    worker = threading.Thread(target=_job_worker, args=(stop,), daemon=True,
                              name="memory-service-worker")
    worker.start()
    yield
    stop.set()


app = FastAPI(title="Embadding memory service", version=SERVICE_VERSION,
              lifespan=lifespan)


@app.get("/debug/db")
def debug_db():
    """Surfaces the real DB connection error (masked) for diagnostics."""
    import config as _cfg
    url = _cfg.DB_URL or ""
    masked = re.sub(r"://([^:]+):([^@]+)@", lambda m: f"://{m.group(1)}:***@", url)
    out = {"db_url_masked": masked, "env_override": bool(os.environ.get("AI_MEMORY_DB_URL"))}
    try:
        rows = db.query("SELECT 1, current_user, inet_server_addr()::text")
        out["query_result"] = rows[0] if rows else None
    except Exception as exc:
        out["error"] = f"{type(exc).__name__}: {exc}"[:400]
    return out


@app.get("/health")
def health():
    db_ok = True
    try:
        db.query("SELECT 1")
    except Exception:
        db_ok = False
    emb = embedding_client.server_status()
    return {"status": "ok" if db_ok else "degraded", "version": SERVICE_VERSION,
            "database": "up" if db_ok else "down",
            "embedding": "up" if emb.get("reachable") else "down"}


@app.get("/stats")
def stats(request: Request):
    check_auth(request)
    out = {"service_version": SERVICE_VERSION}
    try:
        rows = db.query("SELECT pg_database_size(current_database())")
        out["database_size_bytes"] = int(rows[0][0])
    except Exception:
        out["database_size_bytes"] = None
    for key, sql in {
        "conversations": "SELECT count(*) FROM conversations",
        "messages": "SELECT count(*) FROM messages WHERE deleted_at IS NULL",
        "chunks": "SELECT count(*) FROM message_chunks",
        "embeddings": "SELECT count(*) FROM embeddings",
        "long_term_memories": "SELECT count(*) FROM long_term_memories WHERE deleted_at IS NULL",
        "summaries": "SELECT count(*) FROM conversation_summaries",
        "pending_jobs": "SELECT count(*) FROM background_jobs WHERE status IN ('pending','running')",
        "failed_jobs": "SELECT count(*) FROM background_jobs WHERE status = 'failed'",
    }.items():
        try:
            out[key] = int(db.query(sql)[0][0])
        except Exception:
            out[key] = None
    out["embedding"] = embedding_client.server_status()
    return out


@app.post("/memory/store")
def memory_store(body: StoreMemory, request: Request):
    check_auth(request)
    user_id, profile_id, project_id = ensure_identity(body.profile, body.project)
    text = config.redact(body.fact_text) if config.POLICY.get("privacy", {}).get(
        "redact_secrets", True) else body.fact_text
    mv = ensure_model_version_registered() or active_model_version_id()
    rows = db.query(
        """INSERT INTO long_term_memories
           (user_id, profile_id, project_id, category, fact_text, importance,
            confidence, source, provenance)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id, created_at""",
        [user_id, profile_id, project_id, body.category, text,
         body.importance, body.confidence, body.source, json.dumps(body.provenance)])
    mem_id = str(rows[0][0])
    if mv:
        vecs = embedding_client.embed(text)
        if vecs:
            db.execute(
                """INSERT INTO memory_embeddings (memory_id, model_version_id, vector)
                   VALUES (%s,%s,%s::vector) ON CONFLICT DO NOTHING""",
                [mem_id, mv, "[" + ",".join(f"{x:.6f}" for x in vecs[0]) + "]"])
    return {"memory_id": mem_id, "embedded": bool(mv), "category": body.category}


@app.post("/memory/search")
def memory_search(body: SearchRequest, request: Request):
    check_auth(request)
    _, profile_id, project_id = ensure_identity(body.profile, body.project or "general")
    pol = config.POLICY
    results = search.hybrid_search(
        body.query, profile_id,
        project_id=project_id if pol.get("privacy", {}).get(
            "isolate_projects_by_default", True) else None,
        categories=body.categories,
        max_results=body.limit,
        recency_boost=float(pol.get("retrieval", {}).get("recency_boost", 0.15)),
        importance_boost=float(pol.get("retrieval", {}).get("importance_boost", 0.25)),
        exclude_hashes=body.exclude_hashes)
    if body.source_filter:
        results = [r for r in results if r.get("source_type") == body.source_filter]
    return {"results": results, "count": len(results)}


@app.post("/memory/update")
def memory_update(body: UpdateMemory, request: Request):
    check_auth(request)
    rows = db.query(
        "SELECT id, fact_text, profile_id FROM long_term_memories WHERE id = %s::uuid AND deleted_at IS NULL",
        [body.memory_id])
    if not rows:
        raise HTTPException(404, "memory not found")
    old = rows[0]
    new_text = config.redact(body.new_fact_text)
    rows = db.query(
        """INSERT INTO long_term_memories
           (user_id, profile_id, project_id, category, fact_text, importance,
            confidence, source, provenance)
           SELECT user_id, profile_id, project_id, category, %s, importance,
                  confidence, source, provenance || jsonb_build_object('supersedes', %s::text)
           FROM long_term_memories WHERE id = %s::uuid RETURNING id""",
        [new_text, body.memory_id, body.memory_id])
    new_id = str(rows[0][0])
    db.execute("UPDATE long_term_memories SET superseded_by = %s::uuid, is_current = false, updated_at = now() WHERE id = %s::uuid",
               [new_id, body.memory_id])
    db.execute(
        """INSERT INTO memory_revisions (memory_id, previous_fact_text, new_fact_text, change_reason)
           VALUES (%s::uuid, %s, %s, %s)""",
        [body.memory_id, old[1], new_text, body.reason])
    mv = active_model_version_id()
    if mv:
        vecs = embedding_client.embed(new_text)
        if vecs:
            db.execute(
                """INSERT INTO memory_embeddings (memory_id, model_version_id, vector)
                   VALUES (%s,%s,%s::vector) ON CONFLICT DO NOTHING""",
                [new_id, mv, "[" + ",".join(f"{x:.6f}" for x in vecs[0]) + "]"])
    return {"new_memory_id": new_id, "superseded_memory_id": body.memory_id}


@app.delete("/memory/{memory_id}")
def memory_delete(memory_id: str, request: Request):
    check_auth(request)
    n = db.execute(
        "DELETE FROM memory_embeddings WHERE memory_id = %s::uuid", [memory_id])
    n2 = db.execute(
        "DELETE FROM memory_revisions WHERE memory_id = %s::uuid", [memory_id])
    n3 = db.execute(
        "DELETE FROM long_term_memories WHERE id = %s::uuid", [memory_id])
    if not n3:
        raise HTTPException(404, "memory not found")
    return {"deleted": True, "embeddings_removed": n, "revisions_removed": n2}


@app.post("/memory/forget_conversation")
def forget_conversation(body: ForgetConversation, request: Request):
    """Forget a whole conversation: remove chunks + embeddings, suppress the
    source messages so re-import cannot restore them, optionally delete the
    messages themselves. Derived memories referencing the conversation are
    removed too."""
    check_auth(request)
    conv_sql, conv_params = ("id = %s::uuid", [body.conversation_id])
    if not body.conversation_id:
        conv_sql, conv_params = ("hermes_session_id = %s", [body.hermes_session_id])
    rows = db.query(f"SELECT id FROM conversations WHERE {conv_sql}", conv_params)
    if not rows:
        raise HTTPException(404, "conversation not found")
    conv_id = str(rows[0][0])
    db.execute(
        """UPDATE messages SET index_suppressed = true
           WHERE conversation_id = %s::uuid""", [conv_id])
    db.execute(
        """DELETE FROM embeddings WHERE chunk_id IN
           (SELECT id FROM message_chunks WHERE message_id IN
            (SELECT id FROM messages WHERE conversation_id = %s::uuid))""",
        [conv_id])
    db.execute(
        """DELETE FROM message_chunks WHERE message_id IN
           (SELECT id FROM messages WHERE conversation_id = %s::uuid)""", [conv_id])
    db.execute(
        """DELETE FROM long_term_memories
           WHERE source_conversation_id = %s::uuid""", [conv_id])
    deleted_messages = 0
    if body.delete_source_messages:
        deleted_messages = db.execute(
            "DELETE FROM messages WHERE conversation_id = %s::uuid", [conv_id])
    return {"conversation_id": conv_id, "forgotten": True,
            "source_messages_deleted": deleted_messages}


class ListMemories(BaseModel):
    profile: str
    category: str | None = None
    project: str = "general"
    limit: int = 20
    include_superseded: bool = False


@app.post("/memory/list")
def memory_list(body: ListMemories, request: Request):
    check_auth(request)
    _, profile_id, _ = ensure_identity(body.profile, body.project)
    clauses = ["lm.profile_id = %s", "lm.deleted_at IS NULL"]
    params: list = [str(profile_id)]
    if not body.include_superseded:
        clauses.append("lm.is_current = true")
    if body.category:
        clauses.append("lm.category = %s")
        params.append(body.category)
    sql = f"""
        SELECT lm.id, lm.category, lm.fact_text, lm.importance, lm.confidence,
               lm.source, lm.created_at
        FROM long_term_memories lm
        WHERE {" AND ".join(clauses)}
        ORDER BY lm.created_at DESC
        LIMIT %s
    """
    rows = db.query(sql, params + [max(1, min(body.limit, 100))])
    return {"memories": [{
        "memory_id": str(r[0]), "category": r[1], "fact_text": r[2],
        "importance": float(r[3]), "confidence": float(r[4]),
        "source": r[5], "created_at": r[6].isoformat() if r[6] else None,
    } for r in rows]}


@app.post("/conversation/archive")
def conversation_archive(body: ArchiveRequest, request: Request):
    """Archive one turn's messages. Deduplicates by content hash; enqueues
    incremental indexing jobs for new chunks."""
    check_auth(request)
    user_id, profile_id, project_id = ensure_identity(
        body.profile, body.project, body.hermes_home)
    redact = config.POLICY.get("privacy", {}).get("redact_secrets", True)

    rows = db.query(
        """SELECT id FROM conversations
           WHERE hermes_session_id = %s AND profile_id = %s""",
        [body.hermes_session_id, profile_id])
    if rows:
        conv_id = rows[0][0]
        db.execute(
            """UPDATE conversations SET last_message_at = now(), message_count = message_count + %s,
               updated_at = now(), title = COALESCE(title, %s) WHERE id = %s""",
            [len(body.messages), body.title, conv_id])
    else:
        rows = db.query(
            """INSERT INTO conversations (user_id, profile_id, project_id,
                hermes_session_id, platform, title, started_at, last_message_at, message_count)
               VALUES (%s,%s,%s,%s,%s,%s, now(), now(), %s) RETURNING id""",
            [user_id, profile_id, project_id, body.hermes_session_id,
             body.platform, body.title, len(body.messages)])
        conv_id = rows[0][0]

    archived, skipped, new_message_ids = 0, 0, []
    for i, msg in enumerate(body.messages):
        turn = msg.turn_index if msg.turn_index is not None else i
        text = config.redact(msg.content) if (redact and msg.content) else msg.content
        h = hashlib.sha256((msg.role + "|" + (text or "")).encode()).hexdigest()
        existing = db.query(
            "SELECT id FROM messages WHERE conversation_id = %s AND content_hash = %s",
            [conv_id, h])
        if existing:
            skipped += 1
            continue
        rows = db.query(
            """INSERT INTO messages (conversation_id, hermes_message_id, turn_index,
                role, content, content_hash, tool_call_id, created_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s, COALESCE(%s::timestamptz, now()))
               RETURNING id""",
            [conv_id, msg.hermes_message_id, turn, msg.role, text, h,
             msg.tool_call_id, msg.created_at])
        message_id = str(rows[0][0])
        new_message_ids.append(message_id)
        archived += 1
        db.execute(
            """INSERT INTO background_jobs (job_type, payload)
               VALUES ('index_chunk', %s)""", [json.dumps({"message_id": message_id})])
    return {"conversation_id": str(conv_id), "archived": archived,
            "skipped_duplicates": skipped, "job_ids_enqueued": len(new_message_ids)}


@app.post("/conversation/search")
def conversation_search(body: SearchRequest, request: Request):
    check_auth(request)
    body.source_filter = "chunk"
    return memory_search(body, request)


@app.post("/context/assemble")
def context_assemble(body: ContextAssemble, request: Request):
    """Build retrieval context for one request: latest rolling summary +
    hybrid memory retrieval, with source references and token estimates."""
    check_auth(request)
    _, profile_id, project_id = ensure_identity(body.profile, body.project)
    pol = config.POLICY.get("retrieval", {})
    max_results = body.max_results or int(pol.get("max_results", 20))

    out = {"summary": None, "results": [], "policy": {
        "hybrid_search": pol.get("hybrid_search", True),
        "max_tokens": pol.get("max_tokens", 15000),
        "max_results": max_results}}

    rows = db.query(
        """SELECT id FROM conversations
           WHERE hermes_session_id = %s AND profile_id = %s""",
        [body.hermes_session_id, profile_id])
    if rows:
        conv_id = rows[0][0]
        srows = db.query(
            """SELECT summary_text, token_estimate, covers_from_turn, covers_to_turn, updated_at
               FROM conversation_summaries WHERE conversation_id = %s
               ORDER BY updated_at DESC LIMIT 1""", [conv_id])
        if srows:
            out["summary"] = {"text": srows[0][0],
                              "token_estimate": srows[0][1],
                              "covers_from_turn": srows[0][2],
                              "covers_to_turn": srows[0][3]}

    if body.query:
        results = search.hybrid_search(
            body.query, profile_id, project_id=project_id,
            max_results=max_results,
            recency_boost=float(pol.get("recency_boost", 0.15)),
            importance_boost=float(pol.get("importance_boost", 0.25)),
            exclude_hashes=body.exclude_hashes)
        # Token-budget trim (do not fill budget with irrelevant results).
        budget = int(pol.get("max_tokens", 15000))
        kept, used = [], 0
        for r in results:
            t = chunking.estimate_tokens(r["text"])
            if used + t > budget and kept:
                break
            kept.append(r)
            used += t
        out["results"] = kept
        out["retrieved_tokens"] = used
    return out


@app.get("/context/policy")
def context_policy(request: Request):
    check_auth(request)
    config.reload_policy_if_changed()
    return {"policy": config.POLICY, "policy_file": str(config.POLICY_FILE),
            "note": "Deployed copy; authoritative copy lives in the Windows "
                    "project directory (config/context-policy.yaml). "
                    "Hot-reloaded on mtime change."}


@app.get("/embedding/status")
def embedding_status(request: Request):
    check_auth(request)
    st = embedding_client.server_status()
    try:
        mv = active_model_version_id()
        st["active_model_version_id"] = str(mv) if mv else None
    except Exception:
        st["active_model_version_id"] = None
        st["database"] = "down"
    return st


# ------------------------------------------------------------ job worker ----
def _job_worker(stop: threading.Event):
    while not stop.is_set():
        try:
            rows = db.query(
                """UPDATE background_jobs SET status = 'running', updated_at = now()
                   WHERE id = (SELECT id FROM background_jobs
                               WHERE status = 'pending'
                               ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED)
                   RETURNING id, job_type, payload, attempts, max_attempts""")
            if not rows:
                stop.wait(2.0)
                continue
            job_id, job_type, payload, attempts, max_attempts = rows[0]
            try:
                _run_job(job_type, payload)
                db.execute("UPDATE background_jobs SET status='done', updated_at=now() WHERE id=%s",
                           [job_id])
            except Exception as e:
                attempts = int(attempts) + 1
                status = "failed" if attempts >= int(max_attempts) else "pending"
                db.execute(
                    "UPDATE background_jobs SET status=%s, attempts=%s, last_error=%s, updated_at=now() WHERE id=%s",
                    [status, attempts, str(e)[:500], job_id])
        except Exception:
            time.sleep(5)


def _run_job(job_type: str, payload: dict):
    if job_type == "index_chunk":
        _index_message(payload["message_id"])
    else:
        raise ValueError(f"unknown job type {job_type}")


def _index_message(message_id: str):
    """Incremental indexing: chunk the message, skip content already embedded."""
    mrows = db.query(
        "SELECT content FROM messages WHERE id = %s::uuid AND deleted_at IS NULL",
        [message_id])
    if not mrows or not mrows[0][0]:
        return
    content = mrows[0][0]
    mem_pol = config.POLICY.get("memory", {})
    chunks = chunking.chunk_message(
        content,
        min_tokens=int(mem_pol.get("chunk_min_tokens", 400)),
        max_tokens=int(mem_pol.get("chunk_max_tokens", 800)),
        overlap_tokens=int(mem_pol.get("chunk_overlap_tokens", 75)))
    mv = active_model_version_id()
    if not mv or not chunks:
        return
    for idx, (text, start, end, tok_est) in enumerate(chunks):
        crows = db.query(
            """INSERT INTO message_chunks (message_id, chunk_index, chunk_text,
                token_estimate, start_offset, end_offset)
               VALUES (%s::uuid,%s,%s,%s,%s,%s)
               ON CONFLICT (message_id, chunk_index) DO UPDATE
               SET chunk_text = EXCLUDED.chunk_text,
                   token_estimate = EXCLUDED.token_estimate
               RETURNING id""",
            [message_id, idx, text, tok_est, start, end])
        chunk_id = crows[0][0]
        # Incremental skip: reuse the existing embedding when the chunk
        # content is unchanged (content_hash match).
        existing = db.query(
            "SELECT content_hash FROM embeddings WHERE chunk_id = %s AND model_version_id = %s",
            [chunk_id, mv])
        new_hash = hashlib.sha256(text.encode()).hexdigest()
        if existing and existing[0][0] == new_hash:
            continue
        vecs = embedding_client.embed(text)
        if vecs:
            db.execute(
                """INSERT INTO embeddings (chunk_id, model_version_id, vector, content_hash)
                   VALUES (%s,%s,%s::vector,%s)
                   ON CONFLICT (chunk_id, model_version_id)
                   DO UPDATE SET vector = EXCLUDED.vector, content_hash = EXCLUDED.content_hash""",
                [chunk_id, mv,
                 "[" + ",".join(f"{x:.6f}" for x in vecs[0]) + "]", new_hash])