# MITRA 6 for Windows (Native Desktop App)

Standalone **MITRA 6** desktop application for Windows powered by **`pywebview` + Microsoft Edge WebView2**, **System Tray (`pystray`)**, **Win32 global hotkeys**, a **Hybrid Deterministic + Autonomous ReAct Agent Engine**, an **expanded Windows OS automation toolkit**, an **optional offline native voice pipeline (`faster-whisper` + VAD)**, and the **3-column obsidian-glass WebGL2 crystal cockpit**.

## Quick start

Double-click **`dist\MITRA\MITRA.exe`** (or run [start_mitra.bat](start_mitra.bat) / [start_mitra_mini.bat](start_mitra_mini.bat)):

```powershell
.\dist\MITRA\MITRA.exe
```

Zero console window, zero exposed `127.0.0.1` HTTP server port — all UI/backend communication runs directly in-process over the `pywebview` Python-to-JS bridge (`window.pywebview.api.*` + `evaluate_js`).

### Global hotkeys & system tray
- **`Ctrl+Alt+M`**: Summon/focus MITRA and start listening from any app.
- **`Ctrl+Shift+M`**: Toggle the always-on-top **Mini Orb** window.
- **Close button (`×`)**: Hides to the Windows System Tray (right-click the tray icon to open cockpit, toggle Mini Orb, toggle wake listening, pause active tasks, or quit).

## Key architecture

- **`desktop_shell.py`**: Frameless `pywebview` (Edge WebView2) window, in-process HTML/CSS/JS bundler (no CORS/file:// ES-module errors, zero network ports), `pystray` tray, Win32 `RegisterHotKey`.
- **Two-tier MITRA Core (`backend/`)**:
  - **Tier 1 (`intent_engine.py`)**: Fast deterministic (<50 ms) English, Telugu, and Tenglish parser (apps, folders, volume, screenshots, OCR, reminders, `navigateMenu`, tutor, memory, safety refusals).
  - **Tier 2 (`agent_engine.py` + `task_runner.py`)**: Persistent SQLite task queue (`tasks` & `task_steps` tables), cron scheduler, pause/resume/cancel/retry, and structured **Plan → Execute → Verify → Recover** ReAct loop using **Local Ollama** (default) or optional **Gemini / OpenAI** keys stored securely in Windows Credential Manager (`backend/secrets_store.py` via `keyring` — never in plain SQLite).
- **Expanded OS Tools (`backend/tools/`)**:
  - `uia_tools.py`: `pywinauto` UI tree inspection, click/type, window snap/min/max, and **`navigateMenu`**.
  - `browser_tools.py`: Playwright web search, page reader, and approval-gated form filler (with stdlib HTTP fallback).
  - `doc_tools.py`: `.txt`, `.md`, `.csv`, `.json`, `.docx`, `.pdf`, and `.zip` create/read/extract (Zip-Slip & sensitive-file guarded).
  - `system_tools.py`: Brightness, media playback keys, clipboard manager, allowlisted PowerShell execution (high-risk approval for arbitrary commands), and OCR + optional multimodal vision screen inspection.
  - `automation.py`: `ps_quote()` single-quote escaping across all PowerShell paths, CoreAudio volume, screenshots, WinRT OCR, SAPI voices, telemetry, and Windows Startup shortcut.
- **Offline Native Voice (`backend/voice_engine.py`)**: `sounddevice` + `numpy` RMS streaming, VAD endpointing, `faster-whisper` (`tiny`/`base`/`small`), wake-word & barge-in (`"Stop Mitra"`), and TTS (`SAPI` offline default or optional `edge-tts`).
- **3-Tier Risk Policy**: Low (auto), Medium (undoable + audited), High (mandatory `#approvalOverlay` modal — file deletion, arbitrary shell, WhatsApp drafts, form submissions, paths outside home/project).

## Development, tests & rebuild

```powershell
# Activate / use project venv
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# Optional browser dev-server fallback
.\.venv\Scripts\python.exe server.py --open-browser

# Rebuild standalone MITRA.exe
.\.venv\Scripts\pyinstaller.exe --noconfirm --clean mitra.spec
```
