-- One-time Postgres role bootstrap for a fresh database (e.g. on the VM).
--
-- Run ONCE per Postgres cluster, as a superuser (e.g. `postgres`), using the
-- SAME role you will use to run sql/migrate.py (ALTER DEFAULT PRIVILEGES
-- below only applies to objects that role itself later creates). Order vs.
-- migrate.py doesn't matter — safe to run before or after.
--
-- Usage:
--   psql "postgresql://postgres:<superuser_password>@<host>:5432/pms_prod" \
--     -v app_user_password="<pick a strong password>" \
--     -v app_worker_password="<pick a different strong password>" \
--     -f scripts/bootstrap_roles.sql
--
-- Then put postgresql://app_user:<that password>@<host>:5432/pms_prod in the
-- backend's DATABASE_URL for actual runtime traffic, and
-- postgresql://app_worker:<that password>@<host>:5432/pms_prod in
-- WORKER_DATABASE_URL (Phase 3's nightly SIP job — see below). Never point
-- the app at the superuser connection — Postgres superusers bypass Row-Level
-- Security entirely, which defeats the tenant-isolation policies in sql/.
--
-- Safe to re-run: every statement here is idempotent.

\set ON_ERROR_STOP on

-- psql does NOT substitute `:'var'` inside a dollar-quoted (`$$...$$`) string,
-- since that body is passed through to the server verbatim as plpgsql source
-- — so the password can't be interpolated from inside a DO block. Build the
-- CREATE/ALTER ROLE statement as plain SQL text instead (where substitution
-- does apply) and run it via \gexec.
SELECT format(
    'ALTER ROLE app_user WITH LOGIN PASSWORD %L NOSUPERUSER NOBYPASSRLS',
    :'app_user_password'
) WHERE EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_user')
UNION ALL
SELECT format(
    'CREATE ROLE app_user LOGIN PASSWORD %L NOSUPERUSER NOBYPASSRLS',
    :'app_user_password'
) WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_user')
\gexec

GRANT USAGE ON SCHEMA public TO app_user;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_user;

-- Covers tables/sequences created by LATER migrations (Phase 2+) too, so this
-- script never needs to be re-run just because a new table shows up.
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO app_user;

-- rls_helper (the BYPASSRLS role the RLS-recursion fix depends on) is created
-- by sql/008_portfolio_access.sql itself when migrate.py runs as a superuser
-- — nothing to do for it here.

-- app_worker (Phase 3's nightly SIP job): the only role allowed to list due
-- SIPs across every user in one query — sip_schedules is tenant-isolated via
-- RLS, so without BYPASSRLS a single connection can only ever see one user's
-- rows. The job then does the actual write for each SIP through a normal
-- per-user tenant_connection (see app/core/db.py), not through this role —
-- app_worker is read-only in practice, SELECT-only grants are enough.
SELECT format(
    'ALTER ROLE app_worker WITH LOGIN PASSWORD %L NOSUPERUSER BYPASSRLS',
    :'app_worker_password'
) WHERE EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_worker')
UNION ALL
SELECT format(
    'CREATE ROLE app_worker LOGIN PASSWORD %L NOSUPERUSER BYPASSRLS',
    :'app_worker_password'
) WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_worker')
\gexec

GRANT USAGE ON SCHEMA public TO app_worker;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO app_worker;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT ON TABLES TO app_worker;
