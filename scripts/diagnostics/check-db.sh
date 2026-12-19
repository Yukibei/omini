#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
mkdir -p logs
exec > >(tee -a logs/check-db.log) 2>&1
docker exec "${OMINI_POSTGRES_CONTAINER:-omini-postgres}" psql -X -v ON_ERROR_STOP=1 \
  -U "${OMINI_DATABASE_USER:-omini}" -d "${OMINI_DATABASE_NAME:-omini}" -c \
  "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename;"
