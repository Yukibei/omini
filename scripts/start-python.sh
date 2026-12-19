#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
project_root="$(cd "$script_dir/.." && pwd)"
mkdir -p "$project_root/logs"
exec > >(tee -a "$project_root/logs/start-python.log") 2>&1
if command -v cygpath >/dev/null 2>&1; then
  export OMINI_LOG_DIR="$(cygpath -m "$project_root/logs")"
else
  export OMINI_LOG_DIR="$project_root/logs"
fi
if ! command -v uv >/dev/null 2>&1; then
  echo "缺少 uv，请在当前运行环境中安装" >&2
  exit 1
fi
: "${OMINI_DATABASE_PASSWORD:?Set OMINI_DATABASE_PASSWORD before starting Python.}"
export LANGGRAPH_STRICT_MSGPACK=true
exec uv run --project "$project_root/services/python-review" python "$script_dir/local/serve_review.py"
