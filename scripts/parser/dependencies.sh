#!/usr/bin/env bash
set -euo pipefail
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
project_root="$(cd "$script_dir/../.." && pwd)"
mkdir -p "$project_root/logs"
exec > >(tee -a "$project_root/logs/parser-dependencies.log") 2>&1
export GOTOOLCHAIN=local
export GOPROXY="${GOPROXY:-https://goproxy.cn,https://proxy.golang.org,direct}"
export GOSUMDB=sum.golang.org
case "${1:-inspect}" in
  inspect)
    go version
    go env GOOS GOARCH
    ;;
  download)
    cd "$project_root/services/tidb-parser"
    go mod download all
    go mod verify
    echo '[parser-dependencies] download and checksum verification completed'
    ;;
  resolve)
    cd "$project_root/services/tidb-parser"
    go list -m -json github.com/pingcap/tidb/pkg/parser
    ;;
  *) echo 'Usage: dependencies.sh inspect|resolve|download' >&2; exit 2 ;;
esac
