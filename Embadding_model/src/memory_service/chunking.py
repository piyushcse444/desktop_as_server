"""Chunking for long messages (spec section 9).

Targets: 400-800 tokens per chunk, ~50-100 token overlap, respecting
sentence boundaries, headings, and fenced code blocks. Token counts are
estimates (words * 1.3 for Latin text, chars-based for Devanagari-heavy
text) — good enough for budgeting; the embedding server does exact
tokenization at embed time.
"""
import re

_SENT_SPLIT = re.compile(r"(?<=[.!?।\n])\s+")
_FENCE = re.compile(r"```.*?```", re.DOTALL)


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    devanagari = len(re.findall(r"[\u0900-\u097F]", text))
    words = len(text.split())
    latin_part = max(0, words - devanagari // 4)
    return int(latin_part * 1.3 + devanagari * 1.1 + len(text) * 0.05) + 1


def _split_units(text: str):
    """Split into atomic units: fenced code blocks stay whole; prose splits
    at sentence boundaries; headings become their own unit."""
    units = []
    pos = 0
    for m in _FENCE.finditer(text):
        if m.start() > pos:
            units.extend(_split_prose(text[pos:m.start()]))
        units.append(("code", m.group(0)))
        pos = m.end()
    if pos < len(text):
        units.extend(_split_prose(text[pos:]))
    return units


def _split_prose(text: str):
    parts = _SENT_SPLIT.split(text)
    out = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        # A markdown heading is its own unit.
        out.append(("heading" if re.match(r"^#{1,6}\s", p) else "text", p))
    return out


def chunk_message(text: str, min_tokens: int = 400, max_tokens: int = 800,
                  overlap_tokens: int = 75):
    """Chunk a message into [(chunk_text, start_offset, end_offset, token_est)].

    Oversized single units (huge code blocks) are split at line boundaries.
    Overlap re-includes trailing sentences of the previous chunk up to
    overlap_tokens when the boundary is a sentence boundary.
    """
    if not text or not text.strip():
        return []
    if estimate_tokens(text) <= max_tokens:
        return [(text.strip(), 0, len(text), estimate_tokens(text))]

    units = _split_units(text)
    chunks = []
    cur_parts, cur_tokens, cur_start = [], 0, None
    cur_end = 0
    tail_parts, tail_tokens = [], 0  # carried-over overlap tail

    def flush():
        nonlocal cur_parts, cur_tokens, tail_parts, tail_tokens
        if not cur_parts:
            return
        chunk_text = "\n".join(cur_parts).strip()
        chunks.append((chunk_text, cur_start or 0, cur_end, estimate_tokens(chunk_text)))
        # Build the overlap tail from the end of this chunk.
        tail_parts, tail_tokens = [], 0
        for part in reversed(cur_parts):
            pt = estimate_tokens(part)
            if tail_tokens + pt > overlap_tokens and tail_parts:
                break
            tail_parts.insert(0, part)
            tail_tokens += pt
        cur_parts, cur_tokens = [], 0

    for kind, unit in units:
        unit_tokens = estimate_tokens(unit)
        # Oversized unit: hard-split at line boundaries.
        while unit_tokens > max_tokens and kind == "code":
            lines = unit.splitlines(keepends=True)
            buf, buf_tokens = [], 0
            for ln in lines:
                lt = estimate_tokens(ln)
                if buf and buf_tokens + lt > max_tokens * 0.9:
                    seg = "".join(buf).strip()
                    if seg:
                        chunks.append((seg, cur_end, cur_end + len(seg), buf_tokens))
                    cur_end += len("".join(buf))
                    buf, buf_tokens = [ln], lt
                else:
                    buf.append(ln)
                    buf_tokens += lt
            if buf:
                unit, unit_tokens = "".join(buf).strip(), buf_tokens
                kind = "code"

        if cur_tokens + unit_tokens > max_tokens and cur_parts:
            flush()
            if cur_start is None:
                cur_start = cur_end
            # seed overlap
            cur_parts = list(tail_parts)
            cur_tokens = tail_tokens
        if cur_start is None:
            # find offset of this unit in the original text (approx via search)
            idx = text.find(unit[:60]) if unit[:60] else -1
            cur_start = idx if idx >= 0 else cur_end
        cur_parts.append(unit)
        cur_tokens += unit_tokens
        cur_end = cur_start + sum(estimate_tokens(p) for p in cur_parts) * 4 // 3

    flush()
    # Dedupe + drop empties.
    seen, final = set(), []
    for c in chunks:
        key = c[0][:200]
        if key and key not in seen:
            seen.add(key)
            final.append(c)
    return final