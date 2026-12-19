#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
mkdir -p logs
exec > >(tee -a logs/ai.log) 2>&1
powershell.exe -NoProfile -NonInteractive -Command '
  $ErrorActionPreference = "Stop"
  & ./scripts/ai/Load-Model.ps1
  $uri = [uri]$env:OMINI_LLM_BASE_URL
  $path = $uri.AbsolutePath.TrimEnd("/")
  $kind = if ($path -match "/(chat/completions|responses)$") { "full_endpoint_check_base_url" }
          elseif ($path -match "/v1$") { "v1" }
          elseif ($path.Length -eq 0) { "root" }
          else { "custom_prefix" }
  $secure = $uri.Scheme -eq "https"
  Write-Output "Saved config only. Mode=$env:OMINI_LLM_MODE base_path=$kind HTTPS=$secure"
'
