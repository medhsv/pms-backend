CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT NOT NULL UNIQUE,
    first_name TEXT,
    middle_name TEXT,
    last_name TEXT,
    date_of_birth DATE,
    mobile_number TEXT,
    google_sub TEXT UNIQUE,
    role TEXT NOT NULL DEFAULT 'STANDARD_USER'
        CHECK (role IN ('SUPER_ADMIN', 'STANDARD_USER', 'VIEWER')),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- No RLS: the backend connects with a service-level role to look users up
-- by email/google_sub during login, before any per-request user context exists.
