-- PrepZendra database roles: least privilege (run once per environment as the database owner).
--
--   the owner            the login you run this file with (Railway: postgres). Migrations only, never the app.
--   prepzendra_app       the API and workers: DML only, no DDL, no TRUNCATE, cannot alter append-only records.
--   prepzendra_readonly  reporting / support queries: SELECT only, and not on secrets-bearing tables.
--
-- Passwords are set out-of-band from the secrets manager:  ALTER ROLE prepzendra_app PASSWORD '...';
-- Re-run the GRANT section after each migration that adds tables (default privileges cover most cases).

\set ON_ERROR_STOP on

DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'prepzendra_app') THEN
    CREATE ROLE prepzendra_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
      CONNECTION LIMIT 200;
  END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'prepzendra_readonly') THEN
    CREATE ROLE prepzendra_readonly LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
      CONNECTION LIMIT 10;
  END IF;
END $$;

-- Nobody but the owner may create objects in the schema (blocks search_path hijacking and ad-hoc tables).
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
SELECT current_database() AS db \gset
REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db" TO prepzendra_app, prepzendra_readonly;
GRANT USAGE ON SCHEMA public TO prepzendra_app, prepzendra_readonly;

-- ---------------------------------------------------------------- application role
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO prepzendra_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO prepzendra_app;
REVOKE TRUNCATE, REFERENCES, TRIGGER ON ALL TABLES IN SCHEMA public FROM prepzendra_app;

-- Append-only / immutable records (also protected by triggers — this is the second, independent layer).
REVOKE UPDATE, DELETE ON audit_events, question_versions, question_validations FROM prepzendra_app;
REVOKE DELETE ON receipts, payments, refunds, orders, order_items, webhook_events, reconciliation_cases,
                 consent_records, exam_subscriptions FROM prepzendra_app;
-- Schema bookkeeping and RBAC seed data are changed by migrations only.
REVOKE INSERT, UPDATE, DELETE ON alembic_version, roles, permissions, role_permissions FROM prepzendra_app;

ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO prepzendra_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO prepzendra_app;

-- ---------------------------------------------------------------- read-only role
GRANT SELECT ON ALL TABLES IN SCHEMA public TO prepzendra_readonly;
-- Credential material and bearer-token hashes are never readable for reporting.
REVOKE SELECT ON sessions, mfa_factors, mfa_recovery_codes, verification_tokens, reset_tokens, download_grants,
                 financial_idempotency, outbox_events FROM prepzendra_readonly;
-- Column privileges cannot subtract from a table grant, so users is granted column-by-column without password_hash.
REVOKE SELECT ON users FROM prepzendra_readonly;
GRANT SELECT (id, email, full_name, phone, region, state_of_origin, status, verified_at, last_login_at,
              password_changed_at, failed_login_count, locked_until, created_at, updated_at)
  ON users TO prepzendra_readonly;

-- ---------------------------------------------------------------- safety rails for the application role
ALTER ROLE prepzendra_app SET statement_timeout = '15s';
ALTER ROLE prepzendra_app SET idle_in_transaction_session_timeout = '30s';
ALTER ROLE prepzendra_app SET lock_timeout = '5s';
ALTER ROLE prepzendra_readonly SET statement_timeout = '60s';
ALTER ROLE prepzendra_readonly SET default_transaction_read_only = on;
