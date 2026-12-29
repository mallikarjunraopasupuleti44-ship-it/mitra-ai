# MITRA 6 for Windows

A native-feeling Windows port of **MITRA 6** built from the macOS source in `../Mitra AI/mitra`. It runs locally on `127.0.0.1` using Python 3, SQLite, Windows desktop APIs, and a WebGL2 port of the original 3D step-cut crystal & titanium gimbal assembly.

## Quick start

Double-click [start_mitra.bat](start_mitra.bat) (or run it from a terminal), or launch compact mode with [start_mitra_mini.bat](start_mitra_mini.bat):

```powershell
.\start_mitra.bat
```

Or run the server directly:

```powershell
python server.py --open-browser
```

The launcher starts the local Python backend (`127.0.0.1:8765`) and opens the UI in a frameless **Microsoft Edge** or **Google Chrome** `--app` window (supporting WebGL2, Web Speech API, and live audio waveforms).

## Features ported from MITRA 6

- **3D Crystal & Titanium Gimbal (`web/crystal3d.js`)**: WebGL2/GLSL port of `QuantumGeometry.swift` and `MitraShaders.metal` with 48-plane internal refraction, gyroid plasma filaments, open vanes, machined titanium races, orbital particles, 360° radial audio waveform ring, drag-to-orbit, scroll-to-zoom, double-click reset, and 4 camera presets (`Front`, `Orbit`, `Detail`, `Cinematic`).
- **MITRA Core (`backend/`)**: Deterministic English + Telugu + Tenglish intent engine (30+ intents, compound commands, wake word stripping, safety refusals), 11-stage execution pipeline, risk & approval gates, 7 personality modes, and 4 language settings.
- **SQLite Memory (`%APPDATA%\Mitra\local.sqlite`)**: Exact 7-table schema (`notes`, `actions`, `projects`, `aliases`, `preferences`, `task_context`, `learning_progress`) plus local `reminders`, with credential/secret filtering and JSON export.
- **Windows Desktop Automation (`backend/automation.py`)**:
  - Open, close (`WM_CLOSE`), and focus Windows apps (`Get-StartApps`, standard paths, `PATH`, URI schemes).
  - Open YouTube, standard folders (`Downloads`, `Documents`, `Desktop`, `Home`), and saved project aliases in File Explorer.
  - Workspace file browser, search, safe read, document creation, Downloads organizer with session undo, and sandboxed checks (`git status`, Python AST parse, Node `--check`, `npm --offline --ignore-scripts test`).
  - Master volume control (CoreAudio COM via PowerShell with media-key fallback).
  - Primary display **Screenshot** (to Desktop) and **Screen OCR** (local `Windows.Media.Ocr`) behind explicit approval modals.
  - Local **Reminders** with background scheduler and Windows balloon notifications.
  - **WhatsApp** workflow with recipient & message preview modal (copies/opens draft safely without unverified auto-send).
  - Live **Telemetry** (FPS, GPU, CPU %, RAM, battery, active window title) and Windows Startup shortcut toggle.
- **Offline Tutor**: Built-in `Java`, `Java loops`, `Python`, `Swift`, `Arrays`, and `Git` lessons in English and Telugu + English.
- **Optional Local Ollama**: Off by default (keeping MITRA Core deterministic). Toggle it in **Settings** to route open-ended queries to a locally installed Ollama model (e.g. `llama3.2:latest`, `qwen:latest`).

## Keyboard shortcuts

- `Ctrl+1` – `Ctrl+7`: Switch between Home, Assistant, Workspace, Automation, Memory, Learning, and Settings
- `Ctrl+Alt+M`: Start/toggle manual voice listening
- `Escape`: Cancel modal, exit Immersive mode, or close inline typing

## Tests

```powershell
python -m unittest discover -s tests -v
```
