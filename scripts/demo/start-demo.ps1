<#
.SYNOPSIS
  Start the MediFlow demo on this laptop: Docker services, API (port 8000) and web app (port 3000).
.DESCRIPTION
  Safe to run more than once: anything already running is left alone. Changes no data,
  passwords, quotas or system settings. The API and web app open in their own windows
  ("MediFlow API", "MediFlow Web"); run stop-demo.ps1 (or close those windows) to stop them.
.PARAMETER Rebuild
  Rebuild the web app first (only needed after frontend code changes; takes ~2 minutes).
.PARAMETER NoBrowser
  Do not open the login page at the end.
#>
param([switch]$Rebuild, [switch]$NoBrowser)
. (Join-Path $PSScriptRoot 'demo-common.ps1')

Write-Step "1/5 Docker services"
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Bad "Docker Desktop is not running."
    Write-Fix "start Docker Desktop, wait for 'Engine running', then run this script again"
    exit 1
}
$names = $script:Containers
docker start $names *> $null
Write-Ok "started (or already running): $($script:Containers -join ', ')"

Write-Step "2/5 Ports and data services"
& (Join-Path $PSScriptRoot 'check-demo.ps1') -ServicesOnly | Out-Host
if ($LASTEXITCODE -ne 0) {
    Write-Warn "Fix the problems above first (the API cannot start without its data services)."
    exit 1
}

Write-Step "3/5 API on http://127.0.0.1:$($script:ApiPort)"
$api = "http://127.0.0.1:$($script:ApiPort)/api/v1/health"
if ((Get-HttpStatus $api) -eq 200) {
    Write-Ok "already running"
} else {
    $owner = Get-PortOwner $script:ApiPort
    if ($owner) { Write-Bad "port $($script:ApiPort) is used by '$($owner.ProcessName)' (PID $($owner.Id))"; Write-Fix "run stop-demo.ps1 or close that program"; exit 1 }
    $cmd = "`$host.UI.RawUI.WindowTitle = 'MediFlow API (close to stop)'; Set-Location '$($script:Backend)'; " +
        "`$env:HF_HUB_OFFLINE = '1'; `$env:TRANSFORMERS_OFFLINE = '1'; " +
        ".\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port $($script:ApiPort) --no-proxy-headers"
    Start-Process powershell -ArgumentList '-NoExit', '-Command', $cmd -WindowStyle Minimized | Out-Null
    Write-Host "  starting (loads the search models, ~20-40 s)..."
    if (Wait-Http $api 150) { Write-Ok "API healthy" }
    else { Write-Bad "API did not become healthy"; Write-Fix "open the 'MediFlow API' window and read the last error lines"; exit 1 }
}

Write-Step "4/5 Web app on http://127.0.0.1:$($script:WebPort)"
$web = "http://127.0.0.1:$($script:WebPort)/login"
if ((Get-HttpStatus $web 10) -eq 200) {
    Write-Ok "already running"
} else {
    $owner = Get-PortOwner $script:WebPort
    if ($owner) { Write-Bad "port $($script:WebPort) is used by '$($owner.ProcessName)' (PID $($owner.Id))"; Write-Fix "run stop-demo.ps1 or close that program"; exit 1 }
    Push-Location $script:Frontend
    try {
        if ($Rebuild -or -not (Test-Path '.next\BUILD_ID')) {
            Write-Host "  building the web app (~2 minutes)..."
            npm run build
            if ($LASTEXITCODE -ne 0) { Write-Bad "web build failed"; exit 1 }
        }
    } finally { Pop-Location }
    $cmd = "`$host.UI.RawUI.WindowTitle = 'MediFlow Web (close to stop)'; Set-Location '$($script:Frontend)'; " +
        "npx next start --hostname 127.0.0.1 --port $($script:WebPort)"
    Start-Process powershell -ArgumentList '-NoExit', '-Command', $cmd -WindowStyle Minimized | Out-Null
    if (Wait-Http $web 90) { Write-Ok "web app ready" }
    else { Write-Bad "web app did not start"; Write-Fix "open the 'MediFlow Web' window and read the last error lines"; exit 1 }
}

Write-Step "5/5 Full readiness check"
& (Join-Path $PSScriptRoot 'check-demo.ps1') | Out-Host
$ready = $LASTEXITCODE -eq 0
if (-not $NoBrowser) { Start-Process $web }
Write-Host ""
Write-Host "Next: log in and generate ONE warm-up AI draft (the first one after a restart is slower)." -ForegroundColor Cyan
if (-not $ready) { exit 1 }
