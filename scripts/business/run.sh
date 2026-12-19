#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
mkdir -p logs
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8 PYTHONDONTWRITEBYTECODE=1
export PYTHONUNBUFFERED=1
exec > >(tee -a logs/business.log) 2>&1
if [[ "${1:-}" == workload || "${1:-}" == replay || "${1:-}" == demo ]]; then
  bash scripts/business/load-trace.sh >/dev/null || { echo '公开数据不可用，详情见 logs/load-trace.log。可用 orders 单独评审。'; exit 1; }
fi
exec uv run --locked --project services/python-review python scripts/business/cli.py "$@"
