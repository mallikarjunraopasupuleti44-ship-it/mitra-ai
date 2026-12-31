# MITRA 7 — Local AI, Speech & Embedding Models

MITRA 7 is designed to run **free and offline by default** with zero mandatory paid APIs or cloud subscriptions. Model weights are never bundled in Git or downloaded silently.

## 1. Local LLM Profiles (Ollama — https://ollama.com/)

| Tier | Ollama Tag | Approx. Size | Target Hardware | Notes |
| --- | --- | --- | --- | --- |
| Low Resource | `qwen3:1.7b` | ~1.4 GiB | 8 GB RAM / tight headroom | Sequential loading recommended |
| Balanced (Default) | `qwen3:4b` | ~2.6 GiB | 16 GB RAM | Good everyday English/Telugu & structured JSON |
| Advanced | `qwen3:8b` | ~5.2 GiB | 24–32 GB+ RAM | Higher reasoning capacity |

Optional local vision models (Layer 5 screen awareness only):
- `moondream:latest` (~1.7 GiB, lightweight)
- `qwen2.5vl:3b` (~3.2 GiB, stronger UI/code OCR reasoning)

Use `.\scripts\download_models.ps1` to pull models interactively after reviewing size and confirming.

## 2. Speech-to-Text (STT) Backends

| Backend | Status | Offline | Multilingual / Telugu | License / Install |
| --- | --- | --- | --- | --- |
| **Faster-Whisper** (`SYSTRAN/faster-whisper`) | Default primary | Yes (CPU `int8` / CUDA) | Yes — **never selects `.en` model when Telugu/multilingual is active** | MIT; included in `requirements.txt` |
| **Windows System.Speech** | Lightweight fallback | Yes | Depends on installed Windows speech packs | Built into Windows |
| **AI4Bharat IndicConformer** | Optional experimental adapter | Yes | Strong Telugu + Indic support | Requires separate install (often best via isolated WSL2 env due to `nemo_toolkit` on Windows); verify model card before use |

*Google cloud speech recognition is disabled in default local mode.*

## 3. Wake-Word Detection (`backend/wake_word.py`)

- Default built-in mode: **local transcript wake-word detector** for `"Hey Mitra"`, `"Mitra"`, `"హే మిత్రా"` with sensitivity, threshold, false-trigger filtering, and debounce.
- Optional mode: **OpenWakeWord** custom `.onnx` model adapter (`openwakeword` not bundled by default; **no custom trained MITRA `.onnx` wake model ships with this repository** — the UI reports this honestly).

## 4. Text-to-Speech (TTS) Backends

| Backend | Status | Offline | Notes |
| --- | --- | --- | --- |
| **Windows SAPI** | Default built-in | Yes | Uses actually installed Windows voices; clearly warns if no local Telugu voice is installed |
| **Kokoro TTS** (`hexgrad/Kokoro-82M`) | Optional adapter | Yes | Natural English; install manually via `requirements-voice.txt` |
| **AI4Bharat Indic Parler-TTS** | Optional adapter | Yes | Telugu/Indic neural TTS; large `torch` + `transformers` download |
| **edge-tts** | Optional online fallback | **No** | Disabled unless explicitly opted in (`allow_online_edge`) |

To add a local Windows Telugu voice: **Settings → Time & language → Speech → Add voices → Telugu**.

## 5. Semantic Memory Embeddings (`backend/semantic_memory.py`)

| Backend | Status | Offline | Notes |
| --- | --- | --- | --- |
| `local-ngram-v1` (256-dim blake2b char 3-gram + word hash) | Default built-in | Yes | Pure Python, zero extra RAM/weights, supports Telugu + English Unicode |
| `intfloat/multilingual-e5-small` (`sentence-transformers`) | Optional adapter | Yes (once cached locally) | ~470 MB weights; auto-detected when `sentence-transformers` is installed with local files cached |

## 6. Screen OCR (`backend/screen_awareness.py`)

- **Windows.Media.Ocr** (built into Windows 10/11, zero extra install).
- **Tesseract OCR** (optional; detected dynamically via `tesseract --list-langs`, checks for `tel` traineddata).
