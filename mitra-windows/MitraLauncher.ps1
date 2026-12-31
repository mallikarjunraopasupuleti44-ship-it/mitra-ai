param(
    [switch]$Mini,
    [switch]$DevServer,
    [int]$Port = 8765
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

# Prefer standalone native MITRA.exe unless -DevServer is explicitly requested
$ExePath = Join-Path $Root "dist\MITRA\MITRA.exe"
if (-not $DevServer -and (Test-Path $ExePath)) {
    $exeArgs = @()
    if ($Mini) { $exeArgs += "--mini" }
    Start-Process -FilePath $ExePath -ArgumentList $exeArgs -WorkingDirectory $Root
    Write-Host "MITRA 7 (Windows native) launched: $ExePath"
    exit 0
}

# Pick project venv Python if present, otherwise system Python
$VenvPy = Join-Path $Root ".venv\Scripts\python.exe"
$VenvPyw = Join-Path $Root ".venv\Scripts\pythonw.exe"
$PyExe = if (Test-Path $VenvPy) { $VenvPy } else { (Get-Command python -ErrorAction Stop).Source }

if (-not $DevServer) {
    $Runner = if (Test-Path $VenvPyw) { $VenvPyw } else { $PyExe }
    $shellArgs = @("desktop_shell.py")
    if ($Mini) { $shellArgs += "--mini" }
    Start-Process -FilePath $Runner -ArgumentList $shellArgs -WorkingDirectory $Root
    Write-Host "MITRA 7 (Windows desktop shell) launched via $Runner"
    exit 0
}

# Authenticated loopback dev server mode (127.0.0.1 only, session token injected into index.html)
$HealthUrl = "http://127.0.0.1:$Port/api/health"
$Running = $false
try {
    $resp = Invoke-RestMethod -Uri $HealthUrl -TimeoutSec 1
    if ($resp.ok) { $Running = $true }
} catch {}

if (-not $Running) {
    $logOut = Join-Path $env:TEMP "mitra7-server.out.log"
    $logErr = Join-Path $env:TEMP "mitra7-server.err.log"
    Start-Process -FilePath $PyExe -ArgumentList @("server.py", "--port", "$Port") -WorkingDirectory $Root -WindowStyle Hidden -RedirectStandardOutput $logOut -RedirectStandardError $logErr | Out-Null
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Milliseconds 200
        try {
            $resp = Invoke-RestMethod -Uri $HealthUrl -TimeoutSec 1
            if ($resp.ok) { $Running = $true; break }
        } catch {}
    }
    if (-not $Running) {
        $errText = if (Test-Path $logErr) { Get-Content $logErr -Raw } else { "Unknown startup error" }
        throw "Failed to start MITRA 7 dev server: $errText"
    }
}

$Url = "http://127.0.0.1:$Port/" + $(if ($Mini) { "?mode=mini" } else { "" })
Start-Process $Url
Write-Host "MITRA 7 (Windows dev server) launched at $Url"
