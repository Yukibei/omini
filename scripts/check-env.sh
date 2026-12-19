#!/usr/bin/env bash
set -u

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
project_root="$(cd "$script_dir/.." && pwd)"
log_dir="$project_root/logs"
mkdir -p "$log_dir"
log_file="$log_dir/check-env.log"

exec > >(tee -a "$log_file") 2>&1

echo "[check-env] project=$project_root"
echo "[check-env] timestamp=$(date -Iseconds 2>/dev/null || date)"

check_command() {
  local name="$1"
  if command -v "$name" >/dev/null 2>&1; then
    echo "[ok] $name=$(command -v "$name")"
  else
    echo "[missing] $name"
  fi
}

check_command java
check_command mvn
check_command uv
check_command go
check_command psql
check_command docker
echo "[check-env] environment inspection completed"
