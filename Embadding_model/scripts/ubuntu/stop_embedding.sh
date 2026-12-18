#!/usr/bin/env bash
# stop_embedding.sh — stop ONLY the embedding server (PID-file scoped).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SVC_DIR="$(dirname "$HERE")"
source "$SVC_DIR/config/embedding.env"
PIDFILE="$SVC_DIR/embedding.pid"

if [ ! -f "$PIDFILE" ]; then
  echo "No PID file — embedding server not managed/running."
  exit 0
fi
PID="$(cat "$PIDFILE")"
if ! kill -0 "$PID" 2>/dev/null; then
  echo "Stale PID file (PID $PID not running) — removing."
  rm -f "$PIDFILE"
  exit 0
fi

# Safety: confirm the PID really is our llama-server before killing.
CMD="$(tr '\0' ' ' < "/proc/$PID/cmdline" 2>/dev/null || true)"
case "$CMD" in
  *llama-server*) : ;;
  *) echo "WARNING: PID $PID is not llama-server ($CMD) — aborting."; exit 1 ;;
esac

kill "$PID"
for i in $(seq 1 15); do
  kill -0 "$PID" 2>/dev/null || break
  sleep 1
done
if kill -0 "$PID" 2>/dev/null; then
  echo "Graceful stop timed out — sending SIGKILL."
  kill -9 "$PID" 2>/dev/null || true
fi
rm -f "$PIDFILE"
echo "Embedding server stopped (was PID $PID)."