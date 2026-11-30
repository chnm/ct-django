#!/bin/sh
set -eu
# Build the template BEFORE promotion: web requests would otherwise reconnect
# to the live database while CREATE DATABASE ... TEMPLATE needs it idle.
psql -X -v ON_ERROR_STOP=1 -q -d "${DEVELOPER_APP}_next" \
  -v dumped_at="$(cat /restore/dumped-at)" -v image="$APP_IMAGE" <<'SQL'
CREATE TABLE IF NOT EXISTS public._developer_copy (
  refreshed_at timestamptz NOT NULL DEFAULT now(),
  dumped_at timestamptz NOT NULL,
  sanitized_by text NOT NULL
);
TRUNCATE public._developer_copy;
INSERT INTO public._developer_copy (dumped_at, sanitized_by) VALUES (:'dumped_at', :'image');
SQL
psql -X -v ON_ERROR_STOP=1 -q -d postgres \
  -v app="$DEVELOPER_APP" -v next="${DEVELOPER_APP}_next" -v pristine="${DEVELOPER_APP}_pristine" <<'SQL'
SELECT format('ALTER DATABASE %I WITH IS_TEMPLATE false', datname)
  FROM pg_database WHERE datname = :'pristine' AND datistemplate
\gexec
DROP DATABASE IF EXISTS :"pristine";
CREATE DATABASE :"pristine" TEMPLATE :"next";
ALTER DATABASE :"pristine" WITH IS_TEMPLATE true ALLOW_CONNECTIONS false;
SELECT format('DROP DATABASE %I WITH (FORCE)', d.datname)
  FROM pg_database d JOIN pg_roles r ON r.oid = d.datdba
 WHERE r.rolname = current_user
   AND d.datname NOT IN (:'next', :'pristine')
   AND (d.datname = :'app' OR starts_with(d.datname, :'app' || '_'))
\gexec
ALTER DATABASE :"next" RENAME TO :"app";
SQL
echo "[refresh] $DEVELOPER_APP promoted"
