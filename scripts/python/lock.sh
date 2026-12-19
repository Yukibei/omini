#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
mkdir -p logs
exec > >(tee -a logs/python-dependencies.log) 2>&1
uv lock --offline --project services/python-review
