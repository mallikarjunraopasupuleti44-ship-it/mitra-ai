# MITRA 6 — macOS & Windows

This repository contains both the **Windows-compatible port** and the original **macOS 14+ (Apple Silicon)** source for **MITRA 6**, a local voice & desktop assistant featuring a ray-traced 3D crystal core, English + Telugu/Tenglish intent engine, SQLite memory, offline coding tutor, and safe approval-gated desktop automation.

## Structure

- **[mitra-windows/](mitra-windows/)** — Windows port (Python 3 local server + WebGL2 3D crystal cockpit + Windows desktop automation, WinRT OCR, CoreAudio volume, SAPI/Web Speech voice, optional local Ollama fallback).
  - Run `mitra-windows\start_mitra.bat` (or `start_mitra_mini.bat` for Mini mode).
  - Run tests: `cd mitra-windows && python -m unittest discover -s tests -v`.
- **[Mitra AI/mitra/](Mitra%20AI/mitra/)** — Original macOS 14+ arm64 app source (Swift/SwiftUI, Metal shaders, whisper.cpp, SQLite, Accessibility/EventKit).
  - Requires an Apple Silicon Mac with Homebrew `whisper.cpp` and `ggml`, plus local model weights placed under `Mitra AI/mitra/models/`.

## Excluded large artifacts

To stay within GitHub's 100 MB per-file limit, local build outputs (`Mitra AI/mitra/build/`), model weights (`Mitra AI/mitra/models/` such as `Qwen3-4B-Q4_K_M.gguf`, `ggml-small.bin`, and `ggml-tiny.en.bin`), `__MACOSX/`, and local SQLite databases are excluded via `.gitignore`.
