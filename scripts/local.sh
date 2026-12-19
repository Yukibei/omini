#!/usr/bin/env bash
set -euo pipefail
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if ! command -v cygpath >/dev/null 2>&1; then
  echo "此后台管理入口用于 Windows Git Bash；Linux 使用 start-java.sh/start-python.sh" >&2
  exit 1
fi
exec powershell.exe -NoProfile -File "$(cygpath -w "$script_dir/local/Manage-Local.ps1")" -BashPath "$(cygpath -w "$BASH")" "$@"
