#!/usr/bin/env bash
# status_embedding.sh — report embedding server state + health.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SVC_DIR="$(dirname "$HERE")"
source "$SVC_DIR/config/embedding.env"
PIDFILE="$SVC_DIR/embedding.pid"

echo "=== Embedding service status ==="
echo "Config: alias=$ALIAS host=$HOST port=$PORT device=$DEVICE"
echo "Model:  $MODEL_FILE"

if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
  PID="$(cat "$PIDFILE")"
  echo "Process: RUNNING (PID $PID)"
  ps -o pid,pcpu,pmem,rss,etime -p "$PID" | tail -1
else
  echo "Process: NOT RUNNING (no live PID file)"
fi

if curl -sf --max-time 3 "http://$HOST:$PORT/health" >/dev/null 2>&1; then
  echo "Health:    OK"
else
  echo "Health:    UNREACHABLE"
fi

if curl -sf --max-time 3 "http://$HOST:$PORT/v1/models" 2>/dev/null; then
  echo
fi

echo "Main LLM check (must stay untouched):"
curl -sf --max-time 3 "http://$HOST:8001/health" >/dev/null 2>&1 \
  && echo "  main LLM :8001 healthy" \
  || echo "  main LLM :8001 unreachable (informational)"