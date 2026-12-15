"""
Applies the numbered .sql files in this folder to a Postgres connection, in
order, tracking what's already been applied in a `schema_migrations` table so
it's safe to call repeatedly.

Local dev: run directly — `python sql/migrate.py` — against your local
Postgres, with DATABASE_URL pointing at a role that owns the schema (not
app_user: see scripts/bootstrap_roles.sql — app_user only ever gets
SELECT/INSERT/UPDATE/DELETE, deliberately no DDL rights, so it cannot run
these CREATE TABLE statements).

VM / production: run via the backend Docker image's entrypoint script
(docker/entrypoint.sh), BEFORE uvicorn starts — not from the FastAPI
lifespan, since that process connects as app_user for the same DDL-rights
reason above. Set MIGRATION_DATABASE_URL to a schema-owning connection string
for that one step; DATABASE_URL stays app_user's restricted connection for
the app's actual runtime traffic. Falls back to DATABASE_URL if
MIGRATION_DATABASE_URL isn't set, so plain local-dev usage is unchanged.

Requires: psycopg2-binary.
"""

import os
import pathlib

import psycopg2

MIGRATIONS_DIR = pathlib.Path(__file__).parent


def run_migrations(database_url: str | None = None) -> None:
    database_url = database_url or os.environ.get("MIGRATION_DATABASE_URL") or os.environ["DATABASE_URL"]
    conn = psycopg2.connect(database_url)
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    filename TEXT PRIMARY KEY,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
                )
                """
            )
            cur.execute("SELECT filename FROM schema_migrations")
            applied = {row[0] for row in cur.fetchall()}
        conn.commit()

        pending = sorted(
            path for path in MIGRATIONS_DIR.glob("*.sql") if path.name not in applied
        )
        for path in pending:
            with conn.cursor() as cur:
                cur.execute(path.read_text())
                cur.execute(
                    "INSERT INTO schema_migrations (filename) VALUES (%s)",
                    (path.name,),
                )
            conn.commit()
            print(f"Applied migration: {path.name}")
    finally:
        conn.close()


if __name__ == "__main__":
    run_migrations()
