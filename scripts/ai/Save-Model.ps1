$ErrorActionPreference = 'Stop'
$directory = Join-Path $env:LOCALAPPDATA 'omini'
New-Item -ItemType Directory -Force -Path $directory | Out-Null
$config = [Console]::In.ReadToEnd().TrimEnd()
if (($config -split "\r?\n").Length -ne 4) { throw 'Invalid model settings.' }
$protected = [System.Net.NetworkCredential]::new('', $config).SecurePassword
$protected | Export-Clixml -LiteralPath (Join-Path $directory 'model.xml')
