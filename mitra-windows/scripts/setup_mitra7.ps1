<#
.SYNOPSIS
  MITRA 7 for Windows — Guided Local Setup & Health Check.
.DESCRIPTION
  Checks Windows/Python compatibility, preserves existing %APPDATA%\Mitra data,
  reports RAM/disk/GPU headroom, installs core dependencies into .venv (optional),
  checks Ollama & microphones, and asks explicit user permission before downloading
  any large model files.
#>
param(
    [switch]$InstallCore,
    [switch]$SkipPrompts
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root

Write-Host "=== MITRA 7 Setup & Local Health Check ===" -ForegroundColor Cyan

# 1. OS & Python check
$os = [Environment]::OSVersion.VersionString
Write-Host "OS: $os"
$VenvPy = Join-Path $Root ".venv\Scripts\python.exe"
$SysPy = Get-Command python -ErrorAction SilentlyContinue
if (-not (Test-Path $VenvPy) -and -not $SysPy) {
    throw "Python 3.10+ is required. Install from https://www.python.org/downloads/windows/"
}

$Py = if (Test-Path $VenvPy) { $VenvPy } else { $SysPy.Source }
$pyVer = & $Py -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')"
Write-Host "Python: $pyVer ($Py)"

# 2. Preserve existing user data
$DataDir = Join-Path $env:APPDATA "Mitra"
if (Test-Path $DataDir) {
    $DbPath = Join-Path $DataDir "local.sqlite"
    Write-Host "Existing MITRA data preserved at: $DataDir (DB exists: $(Test-Path $DbPath))" -ForegroundColor Green
} else {
    Write-Host "No existing %APPDATA%\Mitra folder yet (will be created on first launch)."
}

# 3. Hardware headroom (RAM & disk)
$MemInfo = Get-CimInstance Win32_OperatingSystem
$TotalGB = [Math]::Round($MemInfo.TotalVisibleMemorySize / 1MB, 1)
$FreeGB = [Math]::Round($MemInfo.FreePhysicalMemory / 1MB, 1)
$DiskFreeGB = [Math]::Round((Get-PSDrive -Name C).Free / 1GB, 1)
Write-Host "RAM: $FreeGB GiB free / $TotalGB GiB total | Disk (C:): $DiskFreeGB GiB free"

if ($TotalGB -lt 10 -or $FreeGB -lt 4) {
    Write-Host "Recommended LLM profile: qwen3:1.7b (low resource, ~1.4 GiB)" -ForegroundColor Yellow
} elseif ($TotalGB -ge 24 -and $FreeGB -ge 7.5) {
    Write-Host "Recommended LLM profile: qwen3:8b (advanced, ~5.2 GiB)" -ForegroundColor Green
} else {
    Write-Host "Recommended LLM profile: qwen3:4b (balanced, ~2.6 GiB)" -ForegroundColor Green
}

# 4. Create venv & install core deps only when requested or missing
if ($InstallCore) {
    if (-not (Test-Path $VenvPy)) {
        Write-Host "Creating .venv..."
        & $SysPy.Source -m venv (Join-Path $Root ".venv")
        $VenvPy = Join-Path $Root ".venv\Scripts\python.exe"
    }
    Write-Host "Installing core requirements.txt into .venv..."
    & $VenvPy -m pip install --upgrade pip
    & $VenvPy -m pip install -r (Join-Path $Root "requirements.txt")
    $Py = $VenvPy
} elseif (-not (Test-Path $VenvPy)) {
    Write-Host "Tip: Run '.\scripts\setup_mitra7.ps1 -InstallCore' to create .venv and install core dependencies." -ForegroundColor Yellow
}

# 5. Detect Ollama
$Ollama = Get-Command ollama -ErrorAction SilentlyContinue
if ($Ollama) {
    $ov = & ollama --version 2>&1
    Write-Host "Ollama found: $ov" -ForegroundColor Green
    $ManifestDir = Join-Path $env:USERPROFILE ".ollama\models\manifests\registry.ollama.ai\library"
    if (Test-Path $ManifestDir) {
        $cached = Get-ChildItem $ManifestDir -Directory | ForEach-Object {
            $m = $_.Name
            Get-ChildItem $_.FullName -File | ForEach-Object { "$m`:$($_.Name)" }
        }
        Write-Host "Cached local Ollama manifests: $($cached -join ', ')"
    }
    if (-not $SkipPrompts) {
        $ans = Read-Host "Would you like to open the interactive model downloader? (y/N)"
        if ($ans -match "^[Yy]") {
            & (Join-Path $Root "scripts\download_models.ps1")
        }
    }
} else {
    Write-Host "Ollama not detected. Install free local Ollama from https://ollama.com/ for local AI reasoning." -ForegroundColor Yellow
    Write-Host "MITRA 7 deterministic commands, SQLite memory, OCR, and tutor still work offline without Ollama."
}

# 6. Validate microphone & run quick Python health check
Write-Host "Running local component health check..."
& $Py -c @"
import sys
sys.path.insert(0, r'$Root')
from backend.performance_manager import PerformanceManager
from backend.model_manager import ModelManager
from backend.speech_backends import TTSManager, cached_whisper_models
from backend.voice_engine import NativeVoiceEngine
hw = PerformanceManager().detect_hardware()
mm = ModelManager().recommend(hw)
print('Hardware:', hw['cpuName'], '| RAM:', hw['availableRamGiB'], '/', hw['totalRamGiB'], 'GiB')
print('Recommended Ollama tag:', mm['recommendedTag'], '| Installed ready:', mm['installedReadyModel'])
print('Cached Whisper models:', cached_whisper_models())
print('TTS Telugu note:', TTSManager().available_providers()['teluguGuidance'])
try:
    import sounddevice as sd
    ins = [d['name'] for d in sd.query_devices() if d.get('max_input_channels', 0) > 0]
    print('Audio input devices detected:', len(ins))
except Exception as e:
    print('Audio probe skipped:', e)
"@

Write-Host "=== Setup check complete. Launch with .\start_mitra.bat ===" -ForegroundColor Cyan
