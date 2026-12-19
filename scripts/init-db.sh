#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
project_root="$(cd "$script_dir/.." && pwd)"
mkdir -p "$project_root/logs"
exec > >(tee -a "$project_root/logs/init-db.log") 2>&1

: "${OMINI_DATABASE_PASSWORD:?请设置 OMINI_DATABASE_PASSWORD}"
export PGPASSWORD="$OMINI_DATABASE_PASSWORD"
export PGCONNECT_TIMEOUT=5

# 新建学习库一次性初始化；已有表时事务失败，不覆盖现有数据。
directory="$project_root/services/java-api/src/main/resources/db"
case "${1:-all}" in
  all) files=("$directory/schema.sql" "$directory/labels.sql" "$directory/model-requests.sql") ;;
  model) files=("$directory/model-requests.sql") ;;
  labels) files=("$directory/labels.sql") ;;
  *) echo "用法：bash scripts/init-db.sh [labels|model]" >&2; exit 2 ;;
esac
if command -v psql >/dev/null 2>&1; then
  cat "${files[@]}" | psql --no-psqlrc --no-password --set=ON_ERROR_STOP=1 \
    --host="${OMINI_DATABASE_HOST:-127.0.0.1}" \
    --port="${OMINI_DATABASE_PORT:-55433}" \
    --username="${OMINI_DATABASE_USER:-omini}" \
    --dbname="${OMINI_DATABASE_NAME:-omini}" \
    --file=-
  exit
fi

container_name="${OMINI_POSTGRES_CONTAINER:-omini-postgres}"
if ! command -v docker >/dev/null 2>&1; then
  echo "缺少 psql 和 docker，无法初始化数据库" >&2
  exit 1
fi
cat "${files[@]}" | docker exec -i "$container_name" psql --no-psqlrc --set=ON_ERROR_STOP=1 \
  --username="${OMINI_DATABASE_USER:-omini}" \
  --dbname="${OMINI_DATABASE_NAME:-omini}"
