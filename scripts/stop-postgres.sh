#!/usr/bin/env bash
set -euo pipefail

container_name="${OMINI_POSTGRES_CONTAINER:-omini-postgres}"
if ! command -v docker >/dev/null 2>&1; then
  echo "缺少 docker，请启动 Docker Desktop" >&2
  exit 1
fi
docker stop "$container_name" >/dev/null || true
echo "PostgreSQL stopped: container=$container_name"
