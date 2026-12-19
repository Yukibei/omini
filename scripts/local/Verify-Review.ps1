$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$base = 'http://127.0.0.1:8080/api'
function Submit-Review([string]$Sql) {
    $key = 'parser-check-' + [guid]::NewGuid().ToString()
    $ticket = Invoke-RestMethod "$base/review-tickets" -Method Post -ContentType 'application/json' `
        -Headers @{'Idempotency-Key'=$key} `
        -Body (@{sqlText=$Sql; businessContext='Synthetic parser verification; never execute SQL'} | ConvertTo-Json)
    $run = Invoke-RestMethod "$base/review-tickets/$($ticket.ticketId)/runs" -Method Post `
        -ContentType 'application/json' -Headers @{'Idempotency-Key'=$key} `
        -Body (@{revisionId=$ticket.currentRevisionId} | ConvertTo-Json)
    for ($i = 0; $i -lt 30; $i++) {
        $run = Invoke-RestMethod "$base/review-runs/$($run.runId)" -TimeoutSec 3
        if ($run.status -notin @('QUEUED', 'RUNNING')) { break }
        Start-Sleep -Milliseconds 500
    }
    return $run
}

$cases = @(
    @{Name='template-a'; Sql='SELECT id FROM orders WHERE id = 1'; State='SUCCEEDED'; Risk='UNKNOWN'; Count=1},
    @{Name='template-b'; Sql='select `id` from `orders` where `id`=2'; State='SUCCEEDED'; Risk='UNKNOWN'; Count=1},
    @{Name='missing-where'; Sql="UPDATE orders SET status='WHERE; literal' /* WHERE id=1 */"; State='SUCCEEDED'; Risk='HIGH'; Count=1},
    @{Name='constant-true'; Sql='DELETE FROM orders WHERE 1=1'; State='SUCCEEDED'; Risk='HIGH'; Count=1},
    @{Name='string-true'; Sql="DELETE FROM orders WHERE 'paid'='paid'"; State='SUCCEEDED'; Risk='HIGH'; Count=1},
    @{Name='string-different'; Sql="DELETE FROM orders WHERE 'paid'='open'"; State='SUCCEEDED'; Risk='UNKNOWN'; Count=1},
    @{Name='or-branch'; Sql="UPDATE orders SET flag=1 WHERE shop_id=3 AND state=1 OR state=2"; State='SUCCEEDED'; Risk='MEDIUM'; Count=1},
    @{Name='or-group'; Sql="UPDATE orders SET flag=1 WHERE shop_id=3 AND (state=1 OR state=2)"; State='SUCCEEDED'; Risk='UNKNOWN'; Count=1},
    @{Name='or-tautology'; Sql="DELETE FROM orders WHERE (shop_id=3 AND state=1) OR 7=7"; State='SUCCEEDED'; Risk='HIGH'; Count=1},
    @{Name='multi'; Sql='SELECT 1; ALTER TABLE orders ADD COLUMN n INT'; State='SUCCEEDED'; Risk='MEDIUM'; Count=2},
    @{Name='syntax-error'; Sql='SELECT FROM'; State='FAILED'; Error='SQL_PARSE_ERROR'}
)
$results = @()
$fingerprints = @()
foreach ($case in $cases) {
    $run = Submit-Review $case.Sql
    if ($run.status -ne $case.State -or $run.outcomeUnknown -or $run.attemptNumber -ne 1) {
        throw "Unexpected result for $($case.Name): $($run.status) / $($run.errorCode)"
    }
    if ($case.State -eq 'SUCCEEDED') {
        $report = $run.reportJson | ConvertFrom-Json
        if ($report.risk_level -ne $case.Risk -or $report.statements.Count -ne $case.Count -or
            $report.analysis_mode -ne 'RULES_ONLY' -or -not $report.degraded -or -not $report.needs_human_review -or
            $report.model_status -ne 'NOT_CONFIGURED' -or $report.model_profile -ne 'disabled' -or
            $report.skill_version -ne 'sql-risk-review-v1' -or $report.explain_status -ne 'NOT_CONFIGURED' -or
            $report.uncertainties.Count -lt 1 -or $report.recommendations.Count -lt 1) {
            throw "Invalid evidence for $($case.Name)"
        }
        $successfulTools = @($report.tool_trace | Where-Object { $_.status -eq 'SUCCEEDED' } | ForEach-Object { $_.name })
        $missingTools = @('sql-risk-review', 'tidb-parser', 'sql-risk-rules' |
            Where-Object { $_ -notin $successfulTools })
        if ($missingTools.Count -gt 0) {
            throw "Agent tool trace is incomplete for $($case.Name)"
        }
        $modelTrace = @($report.tool_trace | Where-Object { $_.name -eq 'llm-review' })
        if ($modelTrace.Count -ne 1 -or $modelTrace[0].status -ne 'SKIPPED') {
            throw "Disabled model was not marked skipped for $($case.Name)"
        }
        if ($case.Risk -eq 'UNKNOWN' -and $null -ne $report.risk_score) { throw 'Unknown risk must not be scored' }
        if ($case.Name -like 'template-*') { $fingerprints += $report.template_fingerprint }
        if ($case.Name -eq 'missing-where' -and ($report.statements[0].has_where -ne $false -or
            $report.findings[0].code -ne 'WRITE_WITHOUT_WHERE')) { throw 'Missing WHERE not detected' }
    } elseif ($run.errorCode -ne $case.Error -or $null -ne $run.reportJson) { throw 'Wrong rejection' }
    $results += [pscustomobject]@{case=$case.Name; runId=$run.runId; status=$run.status; errorCode=$run.errorCode}
}
if ($fingerprints[0] -ne $fingerprints[1]) { throw 'Equivalent templates produced different fingerprints' }
$results | ConvertTo-Json | Tee-Object -FilePath (Join-Path $projectRoot 'logs/verify-review.json')
Write-Output 'LangGraph Skill, Parser, rules, tool trace, rejection and persistence verified; model/Explain not configured.'
