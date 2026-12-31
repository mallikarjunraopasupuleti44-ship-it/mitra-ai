<#
.SYNOPSIS
  Interactive, consent-gated model downloader for MITRA 7 (Ollama / local models).
.DESCRIPTION
  Displays approximate download sizes and asks explicit confirmation before pulling
  any model weights. Never commits weights into the repository.
#>
param(
    [string]$ModelTag = ""
)

$ErrorActionPreference = "Stop"

$Catalog = @(
    @{ Tag = "qwen3:1.7b";   Size = "~1.4 GiB"; Use = "Low-resource LLM (8 GB RAM laptops)" },
    @{ Tag = "qwen3:4b";     Size = "~2.6 GiB"; Use = "Balanced LLM (16 GB RAM, recommended default)" },
    @{ Tag = "qwen3:8b";     Size = "~5.2 GiB"; Use = "Advanced LLM (24-32 GB+ RAM)" },
    @{ Tag = "moondream";    Size = "~1.7 GiB"; Use = "Optional lightweight local vision model" },
    @{ Tag = "qwen2.5vl:3b"; Size = "~3.2 GiB"; Use = "Optional higher-accuracy vision-language model" }
)

if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
    throw "Ollama CLI is not installed. Download free Ollama from https://ollama.com/ first."
}

if (-not $ModelTag) {
    Write-Host "=== MITRA 7 Optional Local Models (Ollama) ===" -ForegroundColor Cyan
    for ($i = 0; $i -lt $Catalog.Count; $i++) {
        $c = $Catalog[$i]
        Write-Host "[$($i+1)] $($c.Tag.PadRight(15)) $($c.Size.PadRight(10)) - $($c.Use)"
    }
    Write-Host "[Q] Quit without downloading"
    $pick = Read-Host "Choose a model number to pull"
    if ($pick -match "^[Qq]" -or -not $pick) {
        Write-Host "Cancelled. No models downloaded."
        exit 0
    }
    $idx = [int]$pick - 1
    if ($idx -lt 0 -or $idx -ge $Catalog.Count) {
        throw "Invalid selection."
    }
    $ModelTag = $Catalog[$idx].Tag
    $SizeLabel = $Catalog[$idx].Size
} else {
    $SizeLabel = "size varies (check https://ollama.com/library)"
}

$confirm = Read-Host "Download '$ModelTag' ($SizeLabel) into your local Ollama store? (y/N)"
if ($confirm -notmatch "^[Yy]") {
    Write-Host "Aborted by user. Nothing downloaded."
    exit 0
}

Write-Host "Pulling $ModelTag via Ollama..." -ForegroundColor Green
& ollama pull $ModelTag
Write-Host "Done. Select '$ModelTag' inside MITRA 7 Settings -> Local AI Model Manager." -ForegroundColor Cyan
