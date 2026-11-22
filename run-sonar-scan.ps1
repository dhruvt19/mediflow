# Runs the official SonarScanner against this repository and prints the
# resulting Quality Gate status. Requires Docker (the project already uses
# docker compose for PostgreSQL / Qdrant / Elasticsearch / SonarQube).
#
# Usage (from the repository root, in PowerShell):
#   docker compose up -d sonarqube        # first run: starts the dashboard
#   $env:SONAR_TOKEN = "sqa_..."          # analysis token (My Account -> Security)
#   .\run-sonar-scan.ps1                  # scans, then prints the verdict
#
# Dashboard: http://localhost:9000 (use the protected operator credential).
# The token is a credential - keep it out of git (it lives in your shell
# env only), and never commit it to the repository.

$ErrorActionPreference = "Stop"

if (-not $env:SONAR_TOKEN) {
    Write-Error "SONAR_TOKEN is not set. Get a token from http://localhost:9000/account/security (My Account -> Security -> Generate Tokens) and run: `$env:SONAR_TOKEN = `"sqa_...`""
    exit 1
}

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$projectKey = "mediflow"
$hostUrl = "http://sonarqube:9000"   # scanner runs in a container on the compose network

Write-Host "Running SonarScanner (this takes a few minutes)..."
docker run --rm --network mediflow_default `
    -v "${root}:/usr/src" `
    -e SONAR_HOST_URL=$hostUrl `
    -e SONAR_TOKEN `
    sonarsource/sonar-scanner-cli

if ($LASTEXITCODE -ne 0) {
    Write-Error "sonar-scanner failed (exit $LASTEXITCODE). Is the sonarqube container up? Try: docker compose up -d sonarqube"
    exit $LASTEXITCODE
}

# Fetch the Quality Gate verdict from the web API.
Start-Sleep -Seconds 5
$headers = @{ Authorization = "Bearer $env:SONAR_TOKEN" }
$status = Invoke-RestMethod -Uri "http://localhost:9000/api/qualitygates/project_status?projectKey=$projectKey" -Headers $headers
Write-Host ""
Write-Host ("Quality Gate: " + $status.projectStatus.status)
foreach ($c in $status.projectStatus.conditions) {
    Write-Host ("  {0}: {1} ({2})" -f $c.metricKey, $c.status, $c.actualValue)
}
Write-Host ""
Write-Host "Full report: http://localhost:9000/dashboard?id=$projectKey"
