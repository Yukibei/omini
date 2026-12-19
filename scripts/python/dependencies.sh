#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
project_root="$(cd "$script_dir/../.." && pwd)"
log_dir="$project_root/logs"
mkdir -p "$log_dir"
exec > >(tee -a "$log_dir/python-dependencies.log") 2>&1

if ! command -v uv >/dev/null 2>&1; then
  echo "缺少 uv，请在当前运行环境中安装" >&2
  exit 1
fi

uv venv --project "$project_root/services/python-review" --python 3.12 --clear
uv sync --project "$project_root/services/python-review" --python 3.12
