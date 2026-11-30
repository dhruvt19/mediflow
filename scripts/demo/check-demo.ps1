<#
.SYNOPSIS
  Read-only readiness check for the MediFlow demo. Changes nothing.
.DESCRIPTION
  Checks Docker, the three data services, the Qdrant access tokens, reserved Windows ports,
  the API, the web app,
  internet access to the AI provider and free AI capacity. Prints a fix for each failure.
  Exit code 0 = ready, 1 = something needs attention.
#>
param([switch]$ServicesOnly)
. (Join-Path $PSScriptRoot 'demo-common.ps1')
$failures = 0
$ranges = Get-ReservedPortRanges
$qdrantPort = Get-QdrantPort

Write-Step "Docker"
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Bad "Docker Desktop is not running"; Write-Fix "start Docker Desktop and wait until it says 'Engine running'"
    exit 1
}
Write-Ok "Docker Desktop is running"
foreach ($name in $script:Containers) {
    $state = docker inspect $name --format "{{.State.Status}}" 2>$null
    if ($state -eq 'running') { Write-Ok "$name running" }
    else { $failures++; Write-Bad "$name is '$state'"; Write-Fix "docker start $name" }
}

Write-Step "Data services reachable from this laptop"
$services = @(
    @{ Name = 'PostgreSQL'; Port = 5545 },
    @{ Name = 'Elasticsearch'; Port = 9200 },
    @{ Name = 'Qdrant'; Port = $qdrantPort }
)
foreach ($svc in $services) {
    if (Test-TcpPort '127.0.0.1' $svc.Port) { Write-Ok "$($svc.Name) on 127.0.0.1:$($svc.Port)" }
    else {
        $failures++
        Write-Bad "$($svc.Name) is not reachable on 127.0.0.1:$($svc.Port)"
        if (Test-PortReserved $svc.Port $ranges) { Write-ReservedPortFix }
        else { Write-Fix "docker restart the container above, then re-run this check" }
    }
}
Write-Step "Semantic search access (Qdrant tokens, read-only)"
$renewFix = "backend\.venv\Scripts\python.exe scripts\demo\qdrant_tokens.py renew --apply  (then restart the API)"
try {
    $tok = (& (Join-Path $script:Backend '.venv\Scripts\python.exe') -I (Join-Path $PSScriptRoot 'qdrant_tokens.py') status 2>$null) -join "`n" | ConvertFrom-Json
    foreach ($key in $tok.keys) {
        if ($null -eq $key.hours_left) { Write-Ok "$($key.name) token has no expiry" }
        elseif ($key.hours_left -le 0) {
            if ($key.name -eq 'search') { $failures++; Write-Bad "search token expired $(-$key.hours_left) h ago (semantic search will fail)" }
            else { Write-Warn "ingestion token expired (only needed to re-index protocols)" }
            Write-Fix $renewFix
        }
        elseif ($key.hours_left -lt 24) { Write-Warn "$($key.name) token expires in $($key.hours_left) h"; Write-Fix $renewFix }
        else { Write-Ok "$($key.name) token valid for $([math]::Round($key.hours_left / 24, 1)) more day(s)" }
    }
    if ($tok.search_probe -eq 200) { Write-Ok "Qdrant accepts the search token ($($tok.points) protocol chunks in $($tok.collection))" }
    elseif ($tok.search_probe -ne 0) { $failures++; Write-Bad "Qdrant refused the search token (HTTP $($tok.search_probe))"; Write-Fix $renewFix }
} catch { Write-Warn "Could not check the Qdrant tokens" }

foreach ($port in @($script:ApiPort, $script:WebPort)) {
    if (Test-PortReserved $port $ranges) {
        $failures++; Write-Bad "Port $port is reserved by Windows, so the app cannot listen on it"; Write-ReservedPortFix
    }
}

Write-Step "Internet access to the AI provider (LLM_BASE_URL)"
$llmUrl = Get-EnvSetting 'LLM_BASE_URL' 'https://api.anthropic.com'
$llmHost = ([Uri]$llmUrl).Host
if (Test-TcpPort $llmHost 443 4000) { Write-Ok "${llmHost}:443 reachable" }
else {
    $failures++; Write-Bad "Cannot reach ${llmHost}:443 (AI features will fail)"
    Write-Fix "switch to a phone hotspot or another network; university Wi-Fi may block it"
}

if (-not $ServicesOnly) {
    Write-Step "MediFlow application"
    $api = "http://127.0.0.1:$($script:ApiPort)/api/v1"
    if ((Get-HttpStatus "$api/health") -eq 200) { Write-Ok "API healthy ($api/health)" }
    else { $failures++; Write-Bad "API not answering on port $($script:ApiPort)"; Write-Fix "run scripts\demo\start-demo.ps1" }
    $kh = Get-HttpStatus "$api/knowledge/health" 15
    if ($kh -eq 200) { Write-Ok "Knowledge search backends healthy (Elasticsearch + Qdrant)" }
    elseif ($kh -ne 0) { $failures++; Write-Bad "Knowledge health returned HTTP $kh"; Write-Fix "check the Qdrant/Elasticsearch lines above" }
    if ((Get-HttpStatus "http://127.0.0.1:$($script:WebPort)/login" 20) -eq 200) { Write-Ok "Web app at http://127.0.0.1:$($script:WebPort)" }
    else { $failures++; Write-Bad "Web app not answering on port $($script:WebPort)"; Write-Fix "run scripts\demo\start-demo.ps1" }
}

Write-Step "AI capacity (usage controls, read-only)"
Push-Location $script:Backend
try {
    $raw = (& .\.venv\Scripts\python.exe -W ignore -m app.usage_controls status 2>$null) -join "`n"
    $status = $raw | ConvertFrom-Json
    $limit = [int](Get-EnvSetting 'PROVIDER_CONCURRENCY' '4')
    # Expired leases (interrupted calls older than the 5-minute window) no longer hold a slot.
    $active = @($status.leases | Where-Object { -not $_.expired }).Count
    $old = @($status.leases).Count - $active
    $free = $limit - $active
    $note = if ($old -gt 0) { " ($old old interrupted call(s) recorded for the operator; they do not block AI)" } else { "" }
    if ($free -ge 1) { Write-Ok "$free of $limit AI slots free$note" }
    else {
        $failures++; Write-Bad "All $limit AI slots are busy right now"
        Write-Fix "wait 5 minutes (an interrupted call frees its slot after its lease window), then re-check"
    }
} catch { Write-Warn "Could not read usage-control status" } finally { Pop-Location }

Write-Host ""
if ($failures -eq 0) { Write-Host "READY: everything checked is OK." -ForegroundColor Green; exit 0 }
Write-Host "$failures problem(s) found - see the fixes above." -ForegroundColor Red
exit 1
