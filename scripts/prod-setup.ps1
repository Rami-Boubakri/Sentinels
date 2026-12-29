<#
.SYNOPSIS
    Generates a production .env.prod file for Sentinels with CSPRNG secrets and atomic file writes.
.DESCRIPTION
    Creates strong random SECRET_KEY, AUDIT_HMAC_KEY, and POSTGRES_PASSWORD, prompts securely
    for GROQ_API_KEY without echoing it, validates that it looks like a Groq key, and writes
    .env.prod atomically with retries so OneDrive or antivirus file locks on Windows do not
    interrupt setup. In the hidden prompt Ctrl+V does not paste in Windows PowerShell 5.1
    (it inserts a control character); right-click to paste, or use -FromClipboard.
.EXAMPLE
    .\scripts\prod-setup.ps1
.EXAMPLE
    .\scripts\prod-setup.ps1 -SeedProfile large -Force
.EXAMPLE
    .\scripts\prod-setup.ps1 -Force -FromClipboard
#>
[CmdletBinding()]
param(
    [ValidateSet("demo", "large", "stress")]
    [string]$SeedProfile = "large",
    [string]$GroqModel = "qwen/qwen3.8-27b",
    [string]$OutputPath = ".env.prod",
    [switch]$Force,
    [switch]$FromClipboard
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function New-RandomToken {
    param([int]$ByteLength = 48)
    $bytes = New-Object byte[] $ByteLength
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $rng.GetBytes($bytes)
    } finally {
        $rng.Dispose()
    }
    return [Convert]::ToBase64String($bytes).TrimEnd("=").Replace("+", "-").Replace("/", "_")
}

function Read-SecretValue {
    param([string]$Prompt)
    $secure = Read-Host -Prompt $Prompt -AsSecureString
    $ptr = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try {
        return [System.Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr).Trim()
    } finally {
        [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
    }
}

function ConvertTo-CleanGroqKey {
    param([AllowNull()][AllowEmptyString()][string]$Value)
    if ([string]::IsNullOrEmpty($Value)) { return "" }
    # Drop whitespace and control characters (for example 0x16, which Ctrl+V inserts in a hidden prompt).
    return [regex]::Replace($Value, '[\s\p{Cc}]', '')
}

function Test-GroqKeyFormat {
    param([AllowNull()][AllowEmptyString()][string]$Value)
    return ($Value -cmatch '^gsk_[A-Za-z0-9]{20,}$')
}

function Get-GroqKeyWarning {
    param([int]$Length)
    return "That does not look like a Groq key (got $Length characters). In this prompt Ctrl+V does not paste; right-click to paste, or rerun with -FromClipboard."
}

function Read-GroqKeyFromClipboard {
    $clip = $null
    try {
        $clip = Get-Clipboard -Raw -ErrorAction Stop
    } catch {
        throw "Could not read the clipboard. Copy your Groq key (starts with gsk_) and rerun with -FromClipboard."
    }
    if ($clip -is [array]) { $clip = $clip -join "" }
    $candidate = ConvertTo-CleanGroqKey -Value ([string]$clip)
    if (-not (Test-GroqKeyFormat -Value $candidate)) {
        throw "The clipboard does not hold a Groq key (got $($candidate.Length) characters). Copy the key that starts with gsk_ and rerun with -FromClipboard."
    }
    return $candidate
}

function Write-FileAtomicWithRetry {
    param(
        [string]$Destination,
        [string]$Content,
        [int]$MaxAttempts = 6
    )
    $fullDest = [System.IO.Path]::GetFullPath($Destination)
    $dir = [System.IO.Path]::GetDirectoryName($fullDest)
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    $tempFile = Join-Path $dir (".env.prod.tmp." + [Guid]::NewGuid().ToString("N"))

    try {
        [System.IO.File]::WriteAllText($tempFile, $Content, $utf8NoBom)
        for ($attempt = 1; $attempt -le $MaxAttempts; $attempt++) {
            try {
                Move-Item -LiteralPath $tempFile -Destination $fullDest -Force
                return
            } catch [System.IO.IOException] {
                if ($attempt -eq $MaxAttempts) { throw }
                $delayMs = 250 * $attempt
                Write-Warning "Destination '$Destination' is temporarily locked (attempt $attempt/$MaxAttempts); retrying in ${delayMs}ms..."
                Start-Sleep -Milliseconds $delayMs
            }
        }
    } finally {
        if (Test-Path -LiteralPath $tempFile) {
            Remove-Item -LiteralPath $tempFile -Force -ErrorAction SilentlyContinue
        }
    }
}

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$targetPath = if ([System.IO.Path]::IsPathRooted($OutputPath)) { $OutputPath } else { Join-Path $repoRoot $OutputPath }

if ((Test-Path -LiteralPath $targetPath) -and -not $Force) {
    $reply = Read-Host "$OutputPath already exists. Overwrite with fresh secrets? [y/N]"
    if ($reply -notmatch "^[Yy]$") {
        Write-Host "Aborted. Existing $OutputPath left untouched."
        exit 0
    }
}

Write-Host "=== Sentinels v1.0.0 Production Setup ===" -ForegroundColor Cyan
Write-Host "Generating CSPRNG secrets (SECRET_KEY, AUDIT_HMAC_KEY, POSTGRES_PASSWORD)..."

$secretKey = New-RandomToken -ByteLength 48
$auditHmacKey = New-RandomToken -ByteLength 48
$postgresPassword = New-RandomToken -ByteLength 24

$groqKey = ""
if ($FromClipboard) {
    $groqKey = Read-GroqKeyFromClipboard
} else {
    Write-Host "Paste tip: in this hidden prompt Ctrl+V does not paste. Right-click to paste, or rerun with -FromClipboard."
    while (-not $groqKey) {
        $rawEntered = Read-SecretValue -Prompt "Enter your GROQ_API_KEY (input hidden)"
        $entered = ConvertTo-CleanGroqKey -Value $rawEntered
        if (-not $rawEntered) {
            Write-Warning "GROQ_API_KEY is required for production Groq mode. Press Ctrl+C to cancel."
        } elseif (-not (Test-GroqKeyFormat -Value $entered)) {
            Write-Warning (Get-GroqKeyWarning -Length $rawEntered.Length)
        } else {
            $groqKey = $entered
        }
    }
}

$lines = @(
    "# Generated by scripts/prod-setup.ps1 - never commit this file."
    "APP_ENV=production"
    "LOG_JSON=true"
    "LOG_LEVEL=INFO"
    "POSTGRES_PASSWORD=$postgresPassword"
    "SECRET_KEY=$secretKey"
    "AUDIT_HMAC_KEY=$auditHmacKey"
    "CORS_ORIGINS=http://localhost:3000"
    "NEXT_PUBLIC_API_URL=http://localhost:8000"
    "LLM_PROVIDER=groq"
    "GROQ_API_KEY=$groqKey"
    "GROQ_MODEL=$GroqModel"
    "# Free-tier safe defaults (Groq cap: 10 RPM / 8,000 TPM / 100 RPD)"
    "GROQ_MAX_CONCURRENCY=1"
    "GROQ_RPM=6"
    "GROQ_TPM=6000"
    "SEED_PROFILE=$SeedProfile"
    "SEED_RANDOM_SEED=42"
    "SEED_DEMO_PASSWORD=Sentinels!Demo2026"
    "# Strict production rate limits"
    "RATE_LIMIT_LOGIN_PER_MINUTE=10"
    "RATE_LIMIT_USER_PER_MINUTE=10"
    "RATE_LIMIT_IP_PER_MINUTE=30"
    "RATE_LIMIT_PAYLOAD_LAB_PER_MINUTE=60"
)

$content = ($lines -join "`n") + "`n"
Write-FileAtomicWithRetry -Destination $targetPath -Content $content

Write-Host ""
Write-Host "Wrote $OutputPath successfully (gitignored)." -ForegroundColor Green
Write-Host "  SEED_PROFILE : $SeedProfile"
Write-Host "  LLM_PROVIDER : groq"
Write-Host "  GROQ_API_KEY : $($groqKey.Substring(0, 4))... ($($groqKey.Length) characters)"
Write-Host "  GROQ_MODEL   : $GroqModel"
Write-Host "  AUDIT_HMAC   : enabled (64-char CSPRNG key)"
Write-Host ""
Write-Host "Next step: start the production stack with:" -ForegroundColor Cyan
Write-Host "  .\scripts\prod-up.ps1 -Action reset"
