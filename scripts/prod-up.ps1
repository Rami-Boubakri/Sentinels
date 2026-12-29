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


function Get-EnvProdValue {
    param([string]$Path, [string]$Name)
    $found = $null
    foreach ($line in (Get-Content -LiteralPath $Path)) {
        if ($line -match "^\s*(?:export\s+)?$Name\s*=(.*)$") {
            $found = $Matches[1].Trim()
        }
    }
    if ($null -ne $found -and $found.Length -ge 2) {
        $first = $found.Substring(0, 1)
        if (($first -eq '"' -or $first -eq "'") -and $found.EndsWith($first)) {
            $found = $found.Substring(1, $found.Length - 2)
        }
    }
    return $found
}

function Assert-GroqKeyConfigured {
    param([string]$Path)
    $provider = Get-EnvProdValue -Path $Path -Name "LLM_PROVIDER"
    # docker-compose.prod.yml defaults LLM_PROVIDER to groq when it is not set.
    if ($null -ne $provider -and $provider -ne "" -and $provider.ToLowerInvariant() -ne "groq") { return }
    $raw = Get-EnvProdValue -Path $Path -Name "GROQ_API_KEY"
    if ($null -eq $raw) { $raw = "" }
    $key = [regex]::Replace($raw, '[\s\p{Cc}]', '')
    if ($key -cnotmatch '^gsk_[A-Za-z0-9]{20,}$') {
        throw "$Path has a GROQ_API_KEY that does not look like a Groq key (got $($key.Length) characters; expected gsk_ followed by at least 20 letters or digits). Copy your Groq key, then rerun .\scripts\prod-setup.ps1 -Force -FromClipboard"
    }
}

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Push-Location $repoRoot
try {
    if (-not (Test-Path -LiteralPath $EnvFile)) {
        throw "$EnvFile not found. Run .\scripts\prod-setup.ps1 first."
    }
    if ($Action -eq "up" -or $Action -eq "reset") {
        Assert-GroqKeyConfigured -Path $EnvFile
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
