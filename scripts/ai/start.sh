#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
mkdir -p logs
exec > >(tee -a logs/ai.log) 2>&1
export OMINI_DATABASE_PASSWORD="${OMINI_DATABASE_PASSWORD:-omini-local-only}"
export OMINI_REVIEW_MODEL_PROFILE=openai-compatible
export OMINI_LLM_REQUEST_LIMIT="${1:-3}"
[[ "$OMINI_LLM_REQUEST_LIMIT" =~ ^[1-9][0-9]*$ ]] || { echo '请输入正整数请求上限'; exit 2; }
export OMINI_LOCAL_MODEL=1
bash scripts/local.sh restart
echo "AI 已启用，仅显式 --ai 调用。当前 Python 进程请求上限 $OMINI_LLM_REQUEST_LIMIT，含重试。"
