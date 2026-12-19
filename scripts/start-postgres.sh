#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
project_root="$(cd "$script_dir/.." && pwd)"
mkdir -p "$project_root/logs"
exec > >(tee -a "$project_root/logs/start-postgres.log") 2>&1

container_name="${OMINI_POSTGRES_CONTAINER:-omini-postgres}"
host_port="${OMINI_DATABASE_PORT:-55433}"
password="${OMINI_DATABASE_PASSWORD:-omini-local-only}"
image="${OMINI_POSTGRES_IMAGE:-docker.m.daocloud.io/library/postgres:16-alpine}"

if ! command -v docker >/dev/null 2>&1; then
  echo "缺少 docker，请启动 Docker Desktop" >&2
  exit 1
fi

if docker container inspect "$container_name" >/dev/null 2>&1; then
  docker start "$container_name" >/dev/null || true
else
  docker run --name "$container_name" \
    --publish "$host_port:5432" \
    --env POSTGRES_DB=omini \
    --env POSTGRES_USER=omini \
    --env POSTGRES_PASSWORD="$password" \
    --volume omini-postgres-data:/var/lib/postgresql/data \
    --detach "$image"
fi

for attempt in $(seq 1 30); do
  if docker exec "$container_name" pg_isready -U omini -d omini >/dev/null 2>&1; then
    echo "PostgreSQL ready: container=$container_name host_port=$host_port"
    exit 0
  fi
  sleep 1
done

echo "PostgreSQL 未在预期时间内就绪" >&2
exit 1
