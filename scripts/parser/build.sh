#!/usr/bin/env bash
set -euo pipefail
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
project_root="$(cd "$script_dir/../.." && pwd)"
mkdir -p "$project_root/logs" "$project_root/services/tidb-parser/bin"
exec > >(tee -a "$project_root/logs/parser-build.log") 2>&1
export GOTOOLCHAIN=local
export GOPROXY="${GOPROXY:-https://goproxy.cn,https://proxy.golang.org,direct}"
cd "$project_root/services/tidb-parser"
go mod tidy
go fmt ./...
suffix="$(go env GOEXE)"
go build -trimpath -o "bin/tidb-parser$suffix" .
echo '[parser-build] CLI built'
