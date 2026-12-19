#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
project_root="$(cd "$script_dir/.." && pwd)"
log_dir="$project_root/logs"

mkdir -p "$log_dir"
exec > >(tee -a "$log_dir/start-java.log") 2>&1
if command -v cygpath >/dev/null 2>&1; then
  export OMINI_LOG_DIR="$(cygpath -m "$log_dir")"
else
  export OMINI_LOG_DIR="$log_dir"
fi

for dependency in java mvn; do
  if ! command -v "$dependency" >/dev/null 2>&1; then
    echo "缺少 $dependency，请在当前运行环境中安装" >&2
    exit 1
  fi
done

: "${OMINI_DATABASE_PASSWORD:?请设置 OMINI_DATABASE_PASSWORD}"

source "$script_dir/local/maven.sh"
cd "$project_root"
exec mvn -f "$project_root/services/java-api/pom.xml" spring-boot:run
