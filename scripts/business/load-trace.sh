#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
mkdir -p logs
exec > >(tee -a logs/load-trace.log) 2>&1
name=elb_request_count_8c0756.csv
file=logs/$name
digest=74c26574a01ca9fb89dddb5021e2e13c3a93eb25dc640438a9acb1ceb00f1021
verify_trace() {
  printf '%s *%s\n' "$digest" "$1" | sha256sum --check --status
}
if [[ ! -s "$file" ]] || ! verify_trace "$file"; then
  tmp="$(mktemp logs/nab.XXXXXX)"
  trap 'rm -f "$tmp"' EXIT
  curl -fsSL --compressed --max-time 60 "https://cdn.jsdelivr.net/gh/numenta/NAB@master/data/realAWSCloudwatch/$name" -o "$tmp"
  verify_trace "$tmp" || { echo '采样文件校验失败，未使用下载内容。'; exit 1; }
  mv -f "$tmp" "$file"
fi
echo "$digest  $file"
