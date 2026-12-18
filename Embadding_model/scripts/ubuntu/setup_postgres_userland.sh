#!/usr/bin/env bash
# setup_postgres_userland.sh — sudo-free PostgreSQL 16 + pgvector install.
# Builds from source into ~/model_learning/postgres (user-owned, localhost only).
# Idempotent: skips steps already done. Run: bash setup_postgres_userland.sh
set -uo pipefail
BASE="$HOME/model_learning"
PG="$BASE/postgres"
SRC="$BASE/src_build"
PGVERSION="16.16"
PGVECTOR="v0.8.7"
CRED="$BASE/embedding_service/config/credentials.env"

echo "== 0/6 prerequisites =="
command -v gcc >/dev/null || { echo "gcc missing"; exit 1; }
command -v make >/dev/null || { echo "make missing"; exit 1; }
command -v curl >/dev/null || { echo "curl missing"; exit 1; }

echo "== 1/6 PostgreSQL source build =="
if [ -x "$PG/bin/postgres" ]; then
  echo "already built: $("$PG/bin/postgres" --version)"
else
  mkdir -p "$SRC"
  cd "$SRC"
  if [ ! -f "postgresql-$PGVERSION.tar.bz2" ]; then
    curl -fsSLO "https://ftp.postgresql.org/pub/source/v$PGVERSION/postgresql-$PGVERSION.tar.bz2" || exit 1
  fi
  [ -d "postgresql-$PGVERSION" ] || tar xjf "postgresql-$PGVERSION.tar.bz2"
  cd "postgresql-$PGVERSION"
  ./configure --prefix="$PG" --without-readline --without-zlib --without-icu > configure.log 2>&1 \
    || { tail -5 configure.log; exit 1; }
  make -j"$(nproc)" > build.log 2>&1 || { tail -10 build.log; exit 1; }
  make install > install.log 2>&1 || { tail -10 install.log; exit 1; }
  echo "built $("$PG/bin/postgres" --version)"
fi

echo "== 1b/6 contrib modules (pg_trgm) =="
if [ -f "$("$PG/bin/pg_config" --sharedir)/extension/pg_trgm.control" ]; then
  echo "pg_trgm already available"
else
  cd "$SRC/postgresql-$PGVERSION/contrib"
  make -j"$(nproc)" > contrib_build.log 2>&1 || { tail -10 contrib_build.log; exit 1; }
  make install >> contrib_build.log 2>&1 || { tail -10 contrib_build.log; exit 1; }
  echo "contrib installed"
fi

echo "== 2/6 pgvector =="
if "$PG/bin/pg_config" --sharedir 2>/dev/null | grep -q . && \
   [ -f "$("$PG/bin/pg_config" --sharedir)/extension/vector.control" ]; then
  echo "pgvector already installed"
else
  cd "$SRC"
  [ -d pgvector ] || git clone --branch "$PGVECTOR" --depth 1 https://github.com/pgvector/pgvector.git
  cd pgvector
  make PG_CONFIG="$PG/bin/pg_config" OPTFLAGS="-O2" > build.log 2>&1 \
    || { tail -10 build.log; exit 1; }
  make install PG_CONFIG="$PG/bin/pg_config" > install.log 2>&1 || { tail -10 install.log; exit 1; }
  echo "pgvector $PGVECTOR installed"
fi

echo "== 3/6 initdb + start =="
mkdir -p "$PG/socket" "$PG/logs"
if [ ! -f "$PG/data/PG_VERSION" ]; then
  "$PG/bin/initdb" -D "$PG/data" -U "$(whoami)" --auth-local=trust --auth-host=scram-sha-256 \
    > "$PG/logs/initdb.log" 2>&1 || { tail -5 "$PG/logs/initdb.log"; exit 1; }
fi
if "$PG/bin/pg_ctl" -D "$PG/data" status >/dev/null 2>&1; then
  echo "postgres already running"
else
  "$PG/bin/pg_ctl" -D "$PG/data" -l "$PG/logs/postgres.log" -w start \
    -o "-p 5432 -k $PG/socket -c listen_addresses=127.0.0.1" || { tail -5 "$PG/logs/postgres.log"; exit 1; }
fi
"$PG/bin/pg_isready" -h 127.0.0.1 -p 5432 || { echo "postgres not ready"; exit 1; }

echo "== 4/6 role + database =="
DBPASS=$(grep '^AI_MEMORY_DB_PASSWORD=' "$CRED" 2>/dev/null | cut -d= -f2-)
if [ -z "$DBPASS" ]; then echo "no DB password in $CRED — run setup_memory_service.sh first"; exit 1; fi
# Admin via the local Unix socket (trust auth) — TCP needs a password even
# for the superuser, which a fresh initdb does not have yet.
PSQL="$PG/bin/psql -h $PG/socket -U $(whoami) -d postgres"
$PSQL -tAc "SELECT 1 FROM pg_roles WHERE rolname='ai_memory_app'" | grep -q 1 \
  || { $PSQL -c "CREATE ROLE ai_memory_app LOGIN PASSWORD '$DBPASS'" || { echo "CREATE ROLE failed"; exit 1; }; }
$PSQL -tAc "SELECT 1 FROM pg_database WHERE datname='ai_memory'" | grep -q 1 \
  || { $PSQL -c "CREATE DATABASE ai_memory OWNER ai_memory_app" || { echo "CREATE DATABASE failed"; exit 1; }; }
echo "role ai_memory_app + database ai_memory ready"

echo "== 5/6 migrations =="
cd "$BASE/embedding_service/app"
# Migrations run as the local superuser via the Unix socket: CREATE EXTENSION
# needs superuser, and IF NOT EXISTS makes re-runs safe.
export AI_MEMORY_DB_URL="postgresql://$(whoami)@/ai_memory?host=$PG/socket"
"$BASE/embedding_service/.venv-service/bin/python" migrate.py || echo "MIGRATION FAILED"

echo "== 6/6 verify =="
$PSQL -d ai_memory -c "CREATE EXTENSION IF NOT EXISTS vector; CREATE EXTENSION IF NOT EXISTS pg_trgm;" \
  || { echo "extension creation failed"; exit 1; }
$PSQL -d ai_memory -tAc "SELECT extname FROM pg_extension"
# TCP check with the app credentials (what the memory service uses).
PGPASSWORD="$DBPASS" "$PG/bin/psql" -h 127.0.0.1 -p 5432 -U ai_memory_app -d ai_memory \
  -tAc "SELECT 'tcp-auth-ok', current_user" || { echo "TCP auth failed"; exit 1; }
echo "DONE. Memory service should now report database: up"