-- Database permissions for the API's restricted role (DESIGN_DECISIONS 1.16, 2.4).
-- Applied by app/setup_db.py as the owner, after schema.sql.
--
-- biki_owner : owns every table; used only for setup, seeding and tests.
-- biki_app   : what the API connects as. Not a superuser, owns nothing,
--              cannot create or drop tables.

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO biki_app;

-- Ordinary tables: read and write rows.
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO biki_app;

-- Logs are append-only for the app: it may add and read entries, never
-- change or remove them. (The owner still can: see the limitation in 1.16.)
REVOKE UPDATE, DELETE ON audit_logs, security_events FROM biki_app;

-- Sequences: needed for readable ids (nextval) and identity columns.
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO biki_app;
