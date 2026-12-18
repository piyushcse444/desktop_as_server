"""Migration runner: applies database/migrations/*.sql in version order,
recording each in schema_migrations with a SHA256 checksum. Re-running is
safe: already-applied versions (matching checksum) are skipped."""
import hashlib
import re
import sys
from pathlib import Path

import db

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"


def main():
    db.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
        version INT PRIMARY KEY, filename TEXT NOT NULL,
        applied_at TIMESTAMPTZ NOT NULL DEFAULT now(), checksum TEXT)""")
    applied = {r[0]: r[1] for r in db.query(
        "SELECT version, checksum FROM schema_migrations")}
    files = sorted(MIGRATIONS_DIR.glob("*.sql"),
                   key=lambda p: int(re.match(r"(\d+)", p.name).group(1)))
    if not files:
        print(f"No migrations found in {MIGRATIONS_DIR}")
        return 1
    rc = 0
    for path in files:
        version = int(re.match(r"(\d+)", path.name).group(1))
        sql = path.read_text(encoding="utf-8")
        checksum = hashlib.sha256(sql.encode()).hexdigest()[:16]
        if version in applied:
            if applied[version] == checksum:
                print(f"skip  {path.name} (applied, checksum matches)")
                continue
            print(f"WARN  {path.name} checksum changed since apply "
                  f"({applied[version]} -> {checksum}) — re-applying "
                  "(idempotent migrations only)")
        print(f"apply {path.name} ...")
        with db.conn() as c:
            with c.cursor() as cur:
                cur.execute(sql)
                cur.execute(
                    """INSERT INTO schema_migrations (version, filename, checksum)
                       VALUES (%s, %s, %s)
                       ON CONFLICT (version) DO UPDATE
                       SET checksum = EXCLUDED.checksum, applied_at = now()""",
                    [version, path.name, checksum])
                c.commit()
        print(f"ok    {path.name}")
    return rc


if __name__ == "__main__":
    sys.exit(main())