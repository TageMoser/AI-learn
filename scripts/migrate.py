"""Apply db/migrations/*.sql to DATABASE_URL, in order, each once.

    DATABASE_URL=postgresql://... python -m scripts.migrate

Use the *session* or direct connection string here (port 5432), not the
transaction pooler: migrations are a one-off from your own computer.
"""
import os
import sys
from pathlib import Path

import psycopg

MIGRATIONS = Path(__file__).resolve().parent.parent / "db" / "migrations"


def main() -> None:
    url = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL_NON_POOLING") or os.getenv("POSTGRES_URL")
    if not url:
        sys.exit("Set DATABASE_URL first.")
    with psycopg.connect(url, autocommit=True) as c:
        c.execute("create table if not exists schema_migrations (name text primary key, applied_at timestamptz default now())")
        done = {r[0] for r in c.execute("select name from schema_migrations")}
        for f in sorted(MIGRATIONS.glob("*.sql")):
            if f.name in done:
                print(f"  {f.name} already applied")
                continue
            with c.transaction():
                c.execute(f.read_text(encoding="utf-8"))
                c.execute("insert into schema_migrations (name) values (%s)", (f.name,))
            print(f"  {f.name} applied")


if __name__ == "__main__":
    main()
