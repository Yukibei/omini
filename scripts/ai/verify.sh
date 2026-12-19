#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
mkdir -p logs
exec > >(tee -a logs/verify-ai.log) 2>&1
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8 PYTHONDONTWRITEBYTECODE=1
export LANGCHAIN_TRACING_V2=false LANGSMITH_TRACING=false
export OMINI_LLM_BASE_URL=http://127.0.0.1:1 OMINI_LLM_MODEL=contract-test
export OMINI_LLM_API_KEY=offline-fixture OMINI_LLM_MODE=deepseek OMINI_LLM_REQUEST_LIMIT=11
exec uv run --locked --project services/python-review python scripts/ai/verify.py
