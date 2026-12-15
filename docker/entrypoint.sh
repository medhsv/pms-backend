#!/bin/sh
set -e

# Applies pending sql/*.sql migrations using MIGRATION_DATABASE_URL (a
# schema-owning connection) if set, else DATABASE_URL — see sql/migrate.py's
# docstring for why these are deliberately different roles in production.
python sql/migrate.py

exec uvicorn app.main:app --host 0.0.0.0 --port 8000
