<#
.SYNOPSIS
  Stop the MediFlow API (port 8000) and web app (port 3000) started by start-demo.ps1.
.DESCRIPTION
  Only stops a python/node process that is listening on those two ports. Docker services
  (database, search) keep running; their data is untouched.
#>
. (Join-Path $PSScriptRoot 'demo-common.ps1')
foreach ($port in @($script:ApiPort, $script:WebPort)) {
    $owner = Get-PortOwner $port
    if ($null -eq $owner) { Write-Ok "nothing listening on port $port"; continue }
    if (@('python', 'node') -notcontains $owner.ProcessName) {
        Write-Warn "port $port belongs to '$($owner.ProcessName)' (PID $($owner.Id)); not stopping it"
        continue
    }
    Stop-Process -Id $owner.Id -Confirm:$false
    Write-Ok "stopped $($owner.ProcessName) (PID $($owner.Id)) on port $port"
}
