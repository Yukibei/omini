#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
mkdir -p logs
exec > >(tee -a logs/check-model-config.log) 2>&1
tmp="$(mktemp -d logs/model-test.XXXXXX)"
trap 'rm -f "$tmp/omini/model.xml"; rmdir "$tmp/omini" "$tmp"' EXIT
export LOCALAPPDATA="$(cygpath -w "$tmp")"
[[ -n "$LOCALAPPDATA" ]] || exit 1
printf 'offline-fixture\n' | bash scripts/ai/configure.sh deepseek
powershell.exe -NoProfile -NonInteractive -Command '
  $ErrorActionPreference = "Stop"
  & ./scripts/ai/Load-Model.ps1
  if ($env:OMINI_LLM_API_KEY -ne "offline-fixture" -or $env:OMINI_LLM_MODE -ne "deepseek") { exit 1 }
  if (Select-String -Quiet -LiteralPath (Join-Path $env:LOCALAPPDATA "omini/model.xml") -Pattern "offline-fixture") { exit 1 }
  Write-Output "Offline Windows credential round trip passed."
'
