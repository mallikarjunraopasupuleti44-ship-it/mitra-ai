param(
    [switch]$Mini,
    [int]$Port = 8765
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

# Check if MITRA is already running on $Port
$HealthUrl = "http://127.0.0.1:$Port/api/health"
$ServerProc = $null
$Running = $false
try {
    $resp = Invoke-RestMethod -Uri $HealthUrl -TimeoutSec 1
    if ($resp.ok) { $Running = $true }
} catch {}

if (-not $Running) {
    $py = Get-Command python -ErrorAction SilentlyContinue
    if (-not $py) { throw "Python 3 is required. Install Python 3.10+ from python.org." }
    $logOut = Join-Path $env:TEMP "mitra-server.out.log"
    $logErr = Join-Path $env:TEMP "mitra-server.err.log"
    $ServerProc = Start-Process -FilePath $py.Source -ArgumentList @("server.py", "--port", "$Port") -WorkingDirectory $Root -WindowStyle Hidden -RedirectStandardOutput $logOut -RedirectStandardError $logErr -PassThru
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Milliseconds 200
        try {
            $resp = Invoke-RestMethod -Uri $HealthUrl -TimeoutSec 1
            if ($resp.ok) { $Running = $true; break }
        } catch {}
    }
    if (-not $Running) {
        $errText = if (Test-Path $logErr) { Get-Content $logErr -Raw } else { "Unknown startup error" }
        throw "Failed to start MITRA server: $errText"
    }
}

$Url = "http://127.0.0.1:$Port/" + $(if ($Mini) { "?mode=mini" } else { "" })
$WinSize = if ($Mini) { "420,440" } else { "1340,820" }

# Prefer Edge or Chrome in native chromeless --app mode (WebGL2 + Web Speech API)
$Candidates = @(
    "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe",
    "${env:ProgramFiles}\Microsoft\Edge\Application\msedge.exe",
    "${env:ProgramFiles}\Google\Chrome\Application\chrome.exe",
    "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
    "${env:LOCALAPPDATA}\Google\Chrome\Application\chrome.exe"
)
$Browser = $Candidates | Where-Object { Test-Path $_ } | Select-Object -First 1

if ($Browser) {
    $ProfileDir = Join-Path $env:LOCALAPPDATA "Mitra\AppProfile"
    New-Item -ItemType Directory -Force -Path $ProfileDir | Out-Null
    $args = @(
        "--app=$Url",
        "--window-size=$WinSize",
        "--user-data-dir=$ProfileDir",
        "--no-first-run",
        "--disable-extensions"
    )
    Start-Process -FilePath $Browser -ArgumentList $args
} else {
    Start-Process $Url
}

Write-Host "MITRA 6 (Windows) launched at $Url"
