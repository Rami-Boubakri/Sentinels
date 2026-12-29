<#
.SYNOPSIS
    Starts, checks, or stops the Sentinels production Docker Compose stack.
.EXAMPLE
    .\scripts\prod-up.ps1 -Action reset    # fresh volume + build + wait + health check
    .\scripts\prod-up.ps1 -Action up       # start / rebuild keeping data
    .\scripts\prod-up.ps1 -Action status   # show containers and /health JSON
    .\scripts\prod-up.ps1 -Action logs     # tail backend logs
    .\scripts\prod-up.ps1 -Action down     # stop containers (keep volume)
#>
[CmdletBinding()]
param(
    [ValidateSet("up", "reset", "status", "logs", "down")]
    [string]$Action = "up",
    [string]$EnvFile = ".env.prod"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Push-Location $repoRoot
try {
    if (-not (Test-Path -LiteralPath $EnvFile)) {
        throw "$EnvFile not found. Run .\scripts\prod-setup.ps1 first."
    }
    $composeArgs = @("compose", "-f", "docker-compose.yml", "-f", "docker-compose.prod.yml", "--env-file", $EnvFile)

function Invoke-Compose {
    param([string[]]$ComposeCommand)
    & docker @composeArgs @ComposeCommand
    if ($LASTEXITCODE -ne 0) {
        Write-Host ""
        Write-Host "docker compose failed (exit $LASTEXITCODE). Container status and recent logs:" -ForegroundColor Red
        & docker @composeArgs ps -a
        & docker @composeArgs logs --tail=40
        throw "docker compose $($ComposeCommand -join ' ') failed. Paste the output above when asking for help."
    }
}

function Show-Health {
    for ($i = 1; $i -le 10; $i++) {
        try {
            $health = Invoke-RestMethod -Uri "http://localhost:8000/health" -TimeoutSec 5
            Write-Host ""
            Write-Host "Health check:" -ForegroundColor Green
            $health | ConvertTo-Json -Compress
            Write-Host "Console: http://localhost:3000" -ForegroundColor Cyan
            return
        } catch {
            Start-Sleep -Seconds 3
        }
    }
    throw "Backend did not answer on http://localhost:8000/health. Run .\scripts\prod-up.ps1 -Action logs"
}

    switch ($Action) {
        "reset" {
            Invoke-Compose @("down", "-v")
            Invoke-Compose @("up", "--build", "-d", "--wait")
            Show-Health
        }
        "up" {
            Invoke-Compose @("up", "--build", "-d", "--wait")
            Show-Health
        }
        "status" {
            & docker @composeArgs ps
            $health = Invoke-RestMethod -Uri "http://localhost:8000/health" -TimeoutSec 10
            Write-Host ""
            Write-Host "Health:" -ForegroundColor Green
            $health | ConvertTo-Json -Compress
        }
        "logs" {
            & docker @composeArgs logs -f --tail=100 backend
        }
        "down" {
            & docker @composeArgs down
        }
    }
} finally {
    Pop-Location
}
