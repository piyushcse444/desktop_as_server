#!/usr/bin/env bash
# start_embedding.sh — start the Qwen3-Embedding llama.cpp server (port 8002).
# Never touches the main LLM (port 8001) or ComfyUI (8188).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SVC_DIR="$(dirname "$HERE")"
source "$SVC_DIR/config/embedding.env"

PIDFILE="$SVC_DIR/embedding.pid"
LOGFILE="$SVC_DIR/logs/embedding.log"
BIN="$LLAMA_CPP_DIR/build/bin/llama-server"

[ -x "$BIN" ] || { echo "ERROR: llama-server not found at $BIN"; exit 1; }
[ -f "$MODEL_PATH" ] || { echo "ERROR: model not found at $MODEL_PATH"; exit 1; }

if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
  echo "Embedding server already running (PID $(cat "$PIDFILE"))"
  exit 0
fi

# Refuse to start if the port is taken by something else.
if ss -tln | grep -q ":$PORT "; then
  echo "ERROR: port $PORT already in use by another process:"
  ss -tlnp | grep ":$PORT "
  exit 1
fi

mkdir -p "$SVC_DIR/logs"
echo "[start] $(date -Is) launching alias=$ALIAS device=$DEVICE port=$PORT" >> "$LOGFILE"

nohup "$BIN" \
  -m "$MODEL_PATH" \
  --alias "$ALIAS" \
  --embedding --pooling last \
  -c "$CTX_SIZE" -ub "$UBATCH" \
  -ngl "${NG_LAYERS:-0}" \
  --threads "$THREADS" \
  -np 1 \
  ${DEVICE:+--device "$DEVICE"} \
  --host "$HOST" --port "$PORT" \
  >> "$LOGFILE" 2>&1 &
echo $! > "$PIDFILE"

for i in $(seq 1 90); do
  if curl -sf "http://$HOST:$PORT/health" >/dev/null 2>&1; then
    echo "Embedding server healthy on http://$HOST:$PORT (PID $(cat "$PIDFILE"))"
    exit 0
  fi
  sleep 1
done

echo "ERROR: server not healthy after 90s — last log lines:"
tail -25 "$LOGFILE"
exit 1