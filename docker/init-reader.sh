#!/bin/sh
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --set=reader_password="$MOBILITY_READER_PASSWORD" <<'SQL'
CREATE ROLE mobility_reader LOGIN PASSWORD :'reader_password';
SQL
