#!/usr/bin/env bash
set -euo pipefail
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
project_root="$(cd "$script_dir/.." && pwd)"
mkdir -p "$project_root/logs"
exec > >(tee -a "$project_root/logs/diagnose-review.log") 2>&1
cd "$project_root"
java "$script_dir/diagnostics/TransportProbe.java"
