"""
Applies the numbered .sql files in this folder to DATABASE_URL, in order,
tracking what's already been applied in a `schema_migrations` table so it's
safe to call repeatedly.

Local dev: run directly — `python sql/migrate.py` — against your local Postgres.
VM / production: import `run_migrations` and call it from the backend's FastAPI
startup/lifespan handler before the app starts serving requests, so tables get
created automatically on deploy with no manual step.

Requires: psycopg2-binary, and DATABASE_URL set in the environment.
"""

import os
import pathlib

import psycopg2

MIGRATIONS_DIR = pathlib.Path(__file__).parent


def run_migrations(database_url: str | None = None) -> None:
    database_url = database_url or os.environ["DATABASE_URL"]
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
