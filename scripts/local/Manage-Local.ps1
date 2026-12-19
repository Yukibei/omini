param(
    [ValidateSet('start', 'stop', 'restart', 'status', 'verify')][string]$Action = 'status',
    [ValidateSet('all', 'java', 'python')][string]$Service = 'all',
    [Parameter(Mandatory=$true)][string]$BashPath
)
$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$bash = (Resolve-Path -LiteralPath $BashPath).Path
$services = if ($Service -eq 'all') { @('python', 'java') } else { @($Service) }
New-Item -ItemType Directory -Force -Path (Join-Path $projectRoot 'logs') | Out-Null

function Find-ServiceProcess([string]$Name, [int]$Port) {
    $listeners = @(Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue)
    if ($listeners.Count -eq 0) { return $null }
    $processInfo = Get-CimInstance Win32_Process -Filter "ProcessId = $($listeners[0].OwningProcess)"
    if ($null -eq $processInfo) { return $null }
    $command = $processInfo.CommandLine
    $owned = $false
    if ($Name -eq 'python') {
        $owned = ($command -replace '\\', '/').Contains($projectRoot.Replace('\', '/') + '/scripts/local/serve_review.py')
    } elseif ($command -like '*com.omini.api.OminiApplication*') {
        $classPath = $command
        if ($command -match '@([^\s"]+\.argfile)') {
            $classPath = Get-Content -LiteralPath $Matches[1] -Raw
        }
        $normalized = $classPath -replace '\\+', '/'
        $owned = $normalized.Contains($projectRoot.Replace('\', '/') + '/services/java-api/')
    }
    if (-not $owned) { throw "Port $Port belongs to another process; refusing PID $($processInfo.ProcessId)" }
    return $processInfo
}

if ($Action -eq 'verify') {
    & (Join-Path $PSScriptRoot 'Verify-Review.ps1')
    exit
}

if ($Action -in @('start', 'restart') -and $services -contains 'java' -and
    [string]::IsNullOrWhiteSpace($env:OMINI_DATABASE_PASSWORD)) {
    throw 'Set OMINI_DATABASE_PASSWORD before starting Java.'
}

foreach ($name in $services) {
    $port = if ($name -eq 'java') { 8080 } else { 8001 }
    $running = Find-ServiceProcess $name $port
    if ($Action -eq 'status') {
        Write-Output "$name port=$port running=$($null -ne $running)"
        continue
    }
    if ($name -eq 'python' -and $env:OMINI_LOCAL_MODEL -eq '1' -and $Action -in @('start', 'restart')) {
        & (Join-Path $PSScriptRoot '../ai/Load-Model.ps1')
    }
    if ($Action -in @('stop', 'restart') -and $running) {
        Stop-Process -Id $running.ProcessId
        for ($i = 0; $i -lt 20; $i++) {
            if (-not (Find-ServiceProcess $name $port)) { break }
            Start-Sleep -Milliseconds 250
        }
        if (Find-ServiceProcess $name $port) { throw "$name did not stop" }
        $running = $null
        Write-Output "$name stopped"
    }
    if ($Action -eq 'stop' -or $running) { continue }
    if ($name -eq 'java') { Remove-Item Env:OMINI_LLM_API_KEY -ErrorAction SilentlyContinue }
    Start-Process -FilePath $bash -ArgumentList "scripts/start-$name.sh" `
        -WorkingDirectory $projectRoot -WindowStyle Hidden
    $health = if ($name -eq 'java') { '/actuator/health' } else { '/health' }
    $ready = $false
    for ($i = 0; $i -lt 30; $i++) {
        try {
            $response = Invoke-RestMethod "http://127.0.0.1:$port$health" -TimeoutSec 1
            if ($response.status -in @('ok', 'UP')) { $ready = $true; break }
        } catch { }
        Start-Sleep -Milliseconds 500
    }
    if (-not $ready) { throw "$name not ready; check logs/start-$name.log. Downloads may still be running." }
    Write-Output "$name ready port=$port"
}
