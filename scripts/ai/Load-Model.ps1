$ErrorActionPreference = 'Stop'
$file = Join-Path $env:LOCALAPPDATA 'omini/model.xml'
if (-not (Test-Path -LiteralPath $file)) { throw 'Run bash scripts/ai/configure.sh first.' }
$protected = Import-Clixml -LiteralPath $file
$settings = [System.Net.NetworkCredential]::new('', $protected).Password -split "\r?\n"
if ($settings.Length -ne 4 -or [string]::IsNullOrWhiteSpace($settings[3])) { throw 'Invalid model settings.' }
$env:OMINI_LLM_BASE_URL, $env:OMINI_LLM_MODEL, $env:OMINI_LLM_MODE, $env:OMINI_LLM_API_KEY = $settings
