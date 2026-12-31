# MITRA 7 for Windows — Local-First Autonomous AI Operating Assistant

**MITRA 7** upgrades MITRA 6 into a local-first, privacy-respecting personal AI assistant for Windows 11 while preserving the exact **3-column obsidian-glass WebGL2 crystal cockpit**, **pywebview (Edge WebView2)** native shell, **system tray**, **Mini Orb**, global hotkeys, and English + Telugu/Tenglish workflows.

Zero mandatory cloud APIs. Zero hidden telemetry. Zero exposed network port in native desktop mode.

## Quick start

Double-click **`dist\MITRA\MITRA.exe`** or run:

```powershell
.\start_mitra.bat
# Mini Orb mode:
.\start_mitra_mini.bat
# Or PowerShell launcher:
.\MitraLauncher.ps1
```

### Global hotkeys & tray
- **`Ctrl+Alt+M`**: Summon/focus MITRA and start voice listening.
- **`Ctrl+Shift+M`**: Toggle always-on-top **Mini Orb** mode.
- **Close (`×`)**: Hides to the Windows System Tray (menu includes *Open MITRA Cockpit*, *Toggle Mini Orb*, *Toggle Wake Listening*, *Pause Active Tasks*, **Emergency Stop**, and *Quit MITRA 7*).

## What's new in MITRA 7

- **4-Level Intelligence Core** (`intelligence_core.py`, `model_manager.py`, `ollama_client.py`): instant deterministic commands (L1), contextual follow-ups (L2), streaming local Ollama reasoning with zero cloud fallback (L3), and bounded autonomous multi-step execution (L4).
- **Modular Offline Voice Pipeline** (`voice_engine.py`, `wake_word.py`, `speech_backends.py`, `language_engine.py`): 9-state `VoiceState` FSM, adaptive noise-floor VAD + auto-gain, multi-host-API mic selector, multilingual Faster-Whisper guard (never selects `.en` for Telugu), optional IndicConformer/Kokoro/Indic Parler-TTS adapters, and English/Telugu/Tenglish barge-in stop phrases.
- **Opt-In 5-Layer Screen Awareness** (`screen_awareness.py`): foreground app → window/monitors → UIA tree → Windows OCR / optional Tesseract → optional local Ollama vision (in-memory PNG bytes only). Pauses on lock screen, password titles, and excluded apps.
- **6-Category Semantic Memory & Feedback** (`semantic_memory.py`, `feedback_engine.py`): non-destructive SQLite migrations, offline multilingual vectors (optional `intfloat/multilingual-e5-small`), dedupe/search/delete/export/reset, and unconfirmed inferred preference suggestions requiring explicit approval.
- **Bounded Autonomy & Proactive Intelligence** (`action_executor.py`, `task_runner.py`, `proactive_engine.py`): independent post-action verification, crash recovery (never replays irreversible tasks), quiet hours, focus mode, cooldowns, and rate-limited alerts.
- **Centralized Security & Hardened Dev Server** (`security_engine.py`, `secrets_store.py`, `server.py`): 4-level permission engine, typed command allowlist, Windows junction/reparse-point path checks, Recycle Bin deletes, SSRF redirect guard, `<UNTRUSTED_DATA>` wrapping, secret redaction, task-bound expiring single-use approvals, and session-token auth on optional `server.py`.

## Setup, Models, Benchmark & Tests

```powershell
# Guided setup & hardware health check
.\scripts\setup_mitra7.ps1

# Interactive, consent-gated local model downloader (Ollama)
.\scripts\download_models.ps1

# System diagnostics doctor (OS, CPU/GPU/RAM, audio, display, pip, Ollama, Whisper, DB)
.\.venv\Scripts\python.exe scripts\doctor.py

# Run full automated test suite (pytest or unittest)
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# Run real latency & resource benchmark on this PC
.\.venv\Scripts\python.exe scripts\benchmark_mitra7.py

# Rebuild standalone MITRA.exe
.\.venv\Scripts\pyinstaller.exe --noconfirm --clean mitra.spec

# Optional authenticated loopback dev server (browser fallback)
.\.venv\Scripts\python.exe server.py --open-browser
```

## Documentation

- [Architecture](docs/MITRA7_ARCHITECTURE.md)
- [Security & Privacy Model](docs/MITRA7_SECURITY.md)
- [Models & Speech Backends](docs/MITRA7_MODELS.md)
- [Verification Matrix & Benchmarks](docs/MITRA7_VERIFICATION.md)
