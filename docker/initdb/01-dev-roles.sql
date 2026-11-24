-- DEVELOPMENT ONLY. Runs once when the dev Postgres volume is first created.
-- The application connects as doccontent_app: not a superuser, not the table owner,
-- no BYPASSRLS, so row-level security applies to everything it does.
-- In production, create this role yourself with a strong password.
CREATE ROLE doccontent_app LOGIN PASSWORD 'dev_app_password';
CREATE DATABASE doccontent_test;
