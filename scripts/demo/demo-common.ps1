# Shared helpers for the MediFlow demo scripts. Read-only: nothing here changes data or settings.

$script:Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$script:Backend = Join-Path $script:Root 'backend'
$script:Frontend = Join-Path $script:Root 'frontend'
$script:ApiPort = 8000
$script:WebPort = 3000
$script:Containers = @('mediflow-recovery-20261102', 'mediflow-elasticsearch', 'mediflow-qdrant')

function Write-Step([string]$Text) { Write-Host ""; Write-Host "== $Text" -ForegroundColor Cyan }
function Write-Ok([string]$Text) { Write-Host "  [ OK ] $Text" -ForegroundColor Green }
function Write-Warn([string]$Text) { Write-Host "  [WARN] $Text" -ForegroundColor Yellow }
function Write-Bad([string]$Text) { Write-Host "  [FAIL] $Text" -ForegroundColor Red }
function Write-Fix([string]$Text) { Write-Host "         fix: $Text" -ForegroundColor Gray }

function Get-EnvSetting([string]$Name, [string]$Default) {
    # Reads one non-secret setting from backend/.env without printing anything else.
    $file = Join-Path $script:Backend '.env'
    if (Test-Path $file) {
        foreach ($line in Get-Content $file) {
            if ($line -match "^\s*$Name\s*=\s*(.*)$") { return $Matches[1].Trim().Trim("'").Trim('"') }
        }
    }
    return $Default
}

function Get-QdrantPort {
    $url = Get-EnvSetting 'QDRANT_URL' 'http://127.0.0.1:6333'
    if ($url -match ':(\d+)/?$') { return [int]$Matches[1] }
    return 6333
}

function Get-ReservedPortRanges {
    # Windows (Hyper-V / WinNAT) can reserve port ranges at boot; Docker then cannot publish them.
    $ranges = @()
    foreach ($line in (netsh interface ipv4 show excludedportrange protocol=tcp 2>$null)) {
        if ($line -match '^\s*(\d+)\s+(\d+)') { $ranges += , @([int]$Matches[1], [int]$Matches[2]) }
    }
    return $ranges
}

function Test-PortReserved([int]$Port, $Ranges) {
    foreach ($r in $Ranges) { if ($Port -ge $r[0] -and $Port -le $r[1]) { return $true } }
    return $false
}

function Test-TcpPort([string]$HostName, [int]$Port, [int]$TimeoutMs = 1500) {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $task = $client.ConnectAsync($HostName, $Port)
        if ($task.Wait($TimeoutMs)) { return $client.Connected }
        return $false
    } catch { return $false } finally { $client.Close() }
}

function Get-HttpStatus([string]$Url, [int]$TimeoutSec = 5) {
    try {
        return (Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec $TimeoutSec).StatusCode
    } catch {
        if ($_.Exception.Response) { return [int]$_.Exception.Response.StatusCode }
        return 0
    }
}

function Wait-Http([string]$Url, [int]$Seconds, [int[]]$Accept = @(200)) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        if ($Accept -contains (Get-HttpStatus $Url 3)) { return $true }
        Start-Sleep -Seconds 2
    }
    return $false
}

function Get-PortOwner([int]$Port) {
    $c = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -eq $c) { return $null }
    return Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue
}

function Write-ReservedPortFix {
    Write-Fix "Windows has reserved this port. In an *Administrator* PowerShell run:"
    Write-Fix "  net stop winnat"
    Write-Fix "  net start winnat"
    Write-Fix "then run: docker restart $($script:Containers -join ' ')   and start the demo again."
    Write-Fix "Permanent fix (once, admin, then reboot): netsh int ipv4 set dynamic tcp start=49152 num=16384"
}
