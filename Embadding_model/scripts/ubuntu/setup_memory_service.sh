#!/usr/bin/env bash
# setup_memory_service.sh — one-time setup for the Embadding memory service.
#
# Modes:
#   bash setup_memory_service.sh                  user-level parts only
#   bash setup_memory_service.sh --with-privileged
#       additionally: apt install PostgreSQL+pgvector, create DB/role,
#       enable lingering (needs sudo; run as a user with sudo).
#
# Idempotent: safe to re-run.
set -euo pipefail
SVC="$HOME/model_learning/embedding_service"
PRIVILEGED=0
[ "${1:-}" = "--with-privileged" ] && PRIVILEGED=1

echo "== 1/7 venv + dependencies =="
if [ ! -x "$SVC/.venv-service/bin/python" ]; then
  python3 -m venv "$SVC/.venv-service"
fi
"$SVC/.venv-service/bin/pip" install --quiet --upgrade pip
"$SVC/.venv-service/bin/pip" install --quiet -r "$SVC/app/requirements.txt"
echo "ok"

echo "== 2/7 credentials (token + DB password) =="
mkdir -p "$SVC/config" "$SVC/logs"
CRED="$SVC/config/credentials.env"
if [ ! -f "$CRED" ]; then
  TOKEN=$("$SVC/.venv-service/bin/python" -c "import secrets; print(secrets.token_hex(32))")
  DBPASS=$("$SVC/.venv-service/bin/python" -c "import secrets; print(secrets.token_urlsafe(24))")
  umask 077
  cat > "$CRED" <<EOF
# Embadding memory service credentials — chmod 600, never commit to docs.
MEMORY_SERVICE_TOKEN=$TOKEN
AI_MEMORY_DB_PASSWORD=$DBPASS
AI_MEMORY_DB_URL=postgresql://ai_memory_app:$DBPASS@127.0.0.1:5432/ai_memory
EMBEDDING_BASE_URL=http://127.0.0.1:8002/v1
EOF
  chmod 600 "$CRED"
  echo "created $CRED"
else
  echo "$CRED already exists — keeping it"
fi
DBPASS=$(grep '^AI_MEMORY_DB_PASSWORD=' "$CRED" | cut -d= -f2-)

echo "== 3/7 PostgreSQL + pgvector (apt) =="
if command -v psql >/dev/null 2>&1; then
  echo "PostgreSQL already installed: $(psql --version)"
elif [ "$PRIVILEGED" = "1" ]; then
  sudo apt-get update -qq
  sudo apt-get install -y -qq postgresql postgresql-16-pgvector
  sudo systemctl enable --now postgresql
  echo "installed: $(psql --version)"
else
  echo "SKIPPED (no --with-privileged). Run later with: sudo bash setup_memory_service.sh --with-privileged"
fi

echo "== 4/7 database + role =="
if command -v psql >/dev/null 2>&1; then
  sudo -u postgres psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='ai_memory_app'" | grep -q 1 \
    || sudo -u postgres psql -c "CREATE ROLE ai_memory_app LOGIN PASSWORD '$DBPASS'"
  sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname='ai_memory'" | grep -q 1 \
    || sudo -u postgres createdb -O ai_memory_app ai_memory
  echo "db ai_memory ready"
else
  echo "SKIPPED (PostgreSQL not installed yet)"
fi

echo "== 5/7 migrations =="
if command -v psql >/dev/null 2>&1; then
  set -a; source "$CRED"; set +a
  "$SVC/.venv-service/bin/python" "$SVC/app/migrate.py" || echo "migration failed (is PostgreSQL up?)"
else
  echo "SKIPPED (PostgreSQL not installed yet)"
fi

echo "== 6/7 systemd user services =="
mkdir -p "$HOME/.config/systemd/user"
cp "$SVC/../embedding_service/../../desktop_as_server/Embadding_model/scripts/ubuntu/ai-embedding.service" \
   "$HOME/.config/systemd/user/" 2>/dev/null || true
# (files are pushed here by the deploy step; copy from a staging dir if present)
for u in ai-embedding ai-memory-service; do
  if [ -f "$HOME/.config/systemd/user/$u.service" ]; then
    systemctl --user daemon-reload
    systemctl --user enable "$u.service" 2>/dev/null || true
  fi
done
echo "ok (units enabled where present)"

echo "== 7/7 lingering (boot persistence) =="
if [ "$PRIVILEGED" = "1" ]; then
  sudo loginctl enable-linger "$USER"
  echo "linger enabled for $USER"
else
  echo "SKIPPED (run with --with-privileged to auto-start services at boot)"
fi

echo
echo "Setup complete (privileged parts: $PRIVILEGED)."
echo "Start services:  systemctl --user start ai-embedding ai-memory-service"
echo "Check:           curl -s http://127.0.0.1:8003/health"