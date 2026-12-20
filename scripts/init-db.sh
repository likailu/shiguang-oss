#!/bin/sh
set -eu
# The web process has no PostgreSQL administrative privileges.
psql -v ON_ERROR_STOP=1 --username postgres --dbname shiguang <<'SQL'
\getenv password SG_APP_PASSWORD
CREATE ROLE shiguang LOGIN PASSWORD :'password';
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO shiguang;
SQL
