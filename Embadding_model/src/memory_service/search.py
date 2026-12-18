"""Hybrid retrieval: vector + full-text + exact keyword, RRF fusion,
recency/importance boosts, deduplication (spec section 11).

All queries are parameterized; profile isolation is mandatory (every query
filters by profile_id unless the caller explicitly passes all_profiles=True,
which only the stats/admin paths use).
"""
import hashlib
import sys

import db
import embedding_client

RRF_K = 60  # standard reciprocal-rank-fusion constant


def _safe_leg(fn, *args, **kwargs):
    """Run one retrieval leg; a failing leg degrades to [] instead of
    killing the whole hybrid search (spec: graceful fallback)."""
    try:
        return fn(*args, **kwargs)
    except Exception as exc:
        sys.stderr.write(f"[search] leg failed: {type(exc).__name__}: {exc}\n")
        return []


def _vec_literal(vec):
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


def _dedup(results):
    """Drop near-duplicate results by content hash of the normalized text."""
    seen, out = set(), []
    for r in results:
        key = hashlib.sha256(" ".join(r["text"].split()).lower().encode()).hexdigest()[:16]
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


def _chunk_filters(profile_id, project_id=None, categories=None,
                   since=None, exclude_hashes=None):
    clauses, params = [], []
    clauses.append("c.profile_id = %s")
    params.append(str(profile_id))
    if project_id:
        clauses.append("(c.project_id = %s OR c.project_id IS NULL)")
        params.append(str(project_id))
    if since:
        clauses.append("m.created_at >= %s")
        params.append(since)
    if exclude_hashes:
        clauses.append("m.content_hash != ALL(%s::text[])")
        params.append(list(exclude_hashes))
    return " AND ".join(clauses), params


def vector_chunk_search(vec, profile_id, limit=20, project_id=None,
                        exclude_hashes=None, model_version_id=None):
    mv = model_version_id or _active_model_version()
    if not mv or vec is None:
        return []
    flt, params = _chunk_filters(profile_id, project_id, exclude_hashes=exclude_hashes)
    v = _vec_literal(vec)
    sql = f"""
        SELECT e.id AS embedding_id, mc.chunk_text AS text,
               m.id AS message_id, m.role, m.content_hash,
               c.id AS conversation_id, c.hermes_session_id,
               m.created_at, m.turn_index,
               1 - (e.vector <=> %s::vector) AS score
        FROM embeddings e
        JOIN message_chunks mc ON mc.id = e.chunk_id
        JOIN messages m ON m.id = mc.message_id
                       AND m.deleted_at IS NULL AND NOT m.index_suppressed
        JOIN conversations c ON c.id = m.conversation_id
        WHERE e.model_version_id = %s AND ({flt})
        ORDER BY e.vector <=> %s::vector
        LIMIT %s
    """
    rows = db.query(sql, [v, str(mv)] + params + [v, limit * 2])
    return [_row_to_chunk(r) for r in rows[:limit]]


def fts_chunk_search(query_text, profile_id, limit=20, project_id=None):
    flt, params = _chunk_filters(profile_id, project_id)
    sql = f"""
        SELECT e.id AS embedding_id, mc.chunk_text AS text,
               m.id AS message_id, m.role, m.content_hash,
               c.id AS conversation_id, c.hermes_session_id,
               m.created_at, m.turn_index,
               ts_rank(mc.fts, plainto_tsquery('simple', %s)) AS score
        FROM message_chunks mc
        JOIN messages m ON m.id = mc.message_id
                       AND m.deleted_at IS NULL AND NOT m.index_suppressed
        JOIN conversations c ON c.id = m.conversation_id
        LEFT JOIN embeddings e ON e.chunk_id = mc.id
        WHERE ({flt}) AND mc.fts @@ plainto_tsquery('simple', %s)
        ORDER BY score DESC
        LIMIT %s
    """
    rows = db.query(sql, [query_text] + params + [query_text, limit])
    return [_row_to_chunk(r) for r in rows]


def keyword_chunk_search(phrase, profile_id, limit=10, project_id=None):
    """Exact-ish substring match for identifiers/keywords FTS misses."""
    flt, params = _chunk_filters(profile_id, project_id)
    sql = f"""
        SELECT mc.chunk_text AS text, m.id AS message_id, m.role, m.content_hash,
               c.id AS conversation_id, c.hermes_session_id, m.created_at, m.turn_index,
               similarity(mc.chunk_text, %s) AS score
        FROM message_chunks mc
        JOIN messages m ON m.id = mc.message_id
                       AND m.deleted_at IS NULL AND NOT m.index_suppressed
        JOIN conversations c ON c.id = m.conversation_id
        WHERE ({flt}) AND mc.chunk_text ILIKE %s
        ORDER BY score DESC
        LIMIT %s
    """
    like = "%" + phrase.strip() + "%"
    rows = db.query(sql, params + [like, like, limit])
    return [{
        "text": r[0], "message_id": str(r[1]), "role": r[2],
        "content_hash": r[3], "conversation_id": str(r[4]),
        "hermes_session_id": r[5], "created_at": r[6].isoformat() if r[6] else None,
        "turn_index": r[7], "score": float(r[8]) if r[8] is not None else 0.0,
        "source_type": "chunk",
    } for r in rows]


def _row_to_chunk(r):
    return {
        "text": r[1], "message_id": str(r[2]), "role": r[3],
        "content_hash": r[4], "conversation_id": str(r[5]),
        "hermes_session_id": r[6],
        "created_at": r[7].isoformat() if r[7] else None,
        "turn_index": r[8], "score": float(r[9]) if r[9] is not None else 0.0,
        "source_type": "chunk",
    }


def memory_vector_search(vec, profile_id, limit=10, project_id=None,
                         categories=None, model_version_id=None,
                         include_superseded=False):
    mv = model_version_id or _active_model_version()
    if not mv or vec is None:
        return []
    clauses = ["lm.profile_id = %s", "lm.deleted_at IS NULL"]
    params = [str(profile_id)]
    if not include_superseded:
        clauses.append("lm.is_current = true")
        clauses.append("(lm.valid_until IS NULL OR lm.valid_until > now())")
    if project_id:
        clauses.append("(lm.project_id = %s OR lm.project_id IS NULL)")
        params.append(str(project_id))
    if categories:
        clauses.append("lm.category = ANY(%s::text[])")
        params.append(list(categories))
    v = _vec_literal(vec)
    sql = f"""
        SELECT me.id, lm.fact_text, lm.category, lm.importance, lm.confidence,
               lm.source, lm.provenance, lm.created_at, lm.last_accessed_at,
               lm.id AS memory_id,
               1 - (me.vector <=> %s::vector) AS score
        FROM memory_embeddings me
        JOIN long_term_memories lm ON lm.id = me.memory_id
        WHERE me.model_version_id = %s AND ({ " AND ".join(clauses) })
        ORDER BY me.vector <=> %s::vector
        LIMIT %s
    """
    rows = db.query(sql, [v, str(mv)] + params + [v, limit * 2])
    return [{
        "memory_id": str(r[9]), "text": r[1], "category": r[2],
        "importance": float(r[3]), "confidence": float(r[4]),
        "source": r[5], "provenance": r[6],
        "created_at": r[7].isoformat() if r[7] else None,
        "last_accessed_at": r[8].isoformat() if r[8] else None,
        "score": float(r[10]) if r[10] is not None else 0.0,
        "source_type": "memory",
    } for r in rows[:limit]]


def memory_fts_search(query_text, profile_id, limit=10, categories=None,
                      project_id=None):
    clauses = ["lm.profile_id = %s", "lm.deleted_at IS NULL", "lm.is_current = true"]
    params = [str(profile_id)]
    if project_id:
        clauses.append("(lm.project_id = %s OR lm.project_id IS NULL)")
        params.append(str(project_id))
    if categories:
        clauses.append("lm.category = ANY(%s::text[])")
        params.append(list(categories))
    sql = f"""
        SELECT lm.id, lm.fact_text, lm.category, lm.importance, lm.confidence,
               lm.source, lm.created_at,
               ts_rank(lm.fts, plainto_tsquery('simple', %s)) AS score
        FROM long_term_memories lm
        WHERE ({ " AND ".join(clauses) }) AND lm.fts @@ plainto_tsquery('simple', %s)
        ORDER BY score DESC LIMIT %s
    """
    rows = db.query(sql, [query_text] + params + [query_text, limit])
    return [{
        "memory_id": str(r[0]), "text": r[1], "category": r[2],
        "importance": float(r[3]), "confidence": float(r[4]),
        "source": r[5], "created_at": r[6].isoformat() if r[6] else None,
        "score": float(r[7]) if r[7] is not None else 0.0,
        "source_type": "memory",
    } for r in rows]


def hybrid_search(query_text, profile_id, *, project_id=None, categories=None,
                  max_results=20, recency_boost=0.15, importance_boost=0.25,
                  exclude_hashes=None, use_vector=True):
    """Full hybrid pipeline. Returns ranked, deduplicated, source-referenced
    results. Never raises: each leg degrades independently (fail-open)."""
    vec = None
    if use_vector:
        vecs = embedding_client.embed(query_text)
        vec = vecs[0] if vecs else None

    chunk_lists, memory_lists = [], []
    if vec is not None:
        chunk_lists.append(_safe_leg(vector_chunk_search, vec, profile_id,
                                     max_results, project_id, exclude_hashes))
        memory_lists.append(_safe_leg(memory_vector_search, vec, profile_id,
                                      max_results, project_id, categories))
    chunk_lists.append(_safe_leg(fts_chunk_search, query_text, profile_id,
                                 max_results, project_id))
    memory_lists.append(_safe_leg(memory_fts_search, query_text, profile_id,
                                  max_results, categories, project_id))
    chunk_lists.append(_safe_leg(keyword_chunk_search, query_text, profile_id,
                                 10, project_id))

    fused_chunks = _rrf(chunk_lists)
    fused_memories = _rrf(memory_lists, importance_boost=importance_boost)

    results = fused_memories + fused_chunks
    results = _apply_boosts(results, recency_boost, importance_boost)
    results = _dedup(results)
    return results[:max_results]


def _rrf(lists, importance_boost=0.0):
    """Reciprocal rank fusion across result lists."""
    scores = {}
    for lst in lists:
        for rank, item in enumerate(lst):
            key = (item.get("memory_id") or item.get("message_id"),
                   item.get("text", "")[:100])
            entry = scores.setdefault(key, {"item": item, "score": 0.0})
            entry["score"] += 1.0 / (RRF_K + rank + 1)
            if importance_boost and item.get("importance"):
                entry["score"] *= (1.0 + importance_boost * float(item["importance"]))
    out = [{"item": v["item"], "rrf": v["score"]} for v in scores.values()]
    out.sort(key=lambda x: -x["rrf"])
    results = []
    for o in out:
        item = dict(o["item"])
        item["score"] = round(o["rrf"], 5)
        results.append(item)
    return results


def _apply_boosts(results, recency_boost, importance_boost):
    import datetime
    now = datetime.datetime.now(datetime.timezone.utc)
    for r in results:
        boost = 0.0
        if r.get("created_at"):
            try:
                age_days = max(0.0, (now - datetime.datetime.fromisoformat(
                    r["created_at"])).total_seconds() / 86400.0)
                boost += recency_boost / (1.0 + age_days / 30.0)
            except Exception:
                pass
        if r.get("importance"):
            boost += importance_boost * float(r["importance"])
        r["score"] = round(float(r.get("score", 0)) * (1.0 + boost), 5)
    results.sort(key=lambda x: -x["score"])
    return results


def _active_model_version():
    rows = db.query(
        "SELECT id FROM embedding_model_versions WHERE is_active LIMIT 1")
    return rows[0][0] if rows else None