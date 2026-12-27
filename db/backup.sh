#!/usr/bin/env sh
set -eu
pg_dump "${DATABASE_URL:-postgresql://uk_user:uk_password@localhost:5432/uk_manager}" > "${1:-backup.sql}"
echo "Backup written to ${1:-backup.sql}"
