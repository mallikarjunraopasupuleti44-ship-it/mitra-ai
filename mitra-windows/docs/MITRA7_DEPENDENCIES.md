# MITRA 7 — Dependency Installation Report

Environment: **Windows 11 (`10.0.26340`, AMD64)** · **Python 3.13.0** (existing `.venv` reused cleanly) · **`pip check`: `No broken requirements found.`**

## 1. Existing Packages Reused

| Package | Version | Role |
| --- | --- | --- |
| `pip` / `setuptools` | `26.3.1` / `84.2.1` | Packaging toolchain |
| `httpx` | `0.29.0` | Async/HTTP utility |
| `packaging` | `26.4` | Version parsing |
| `psutil` | `7.2.2` | CPU/RAM/disk/process/network telemetry |
| `pywebview` / `pythonnet` / `clr_loader` | `6.2.1` / `3.2.1` / `0.3.1` | Native Edge WebView2 desktop shell |
| `pystray` / `pillow` | `0.19.5` / `13.0.0` | System tray & imaging |
| `pywinauto` / `pywin32` / `comtypes` | `0.6.9` / `312` / `1.5.1` | Semantic UIA & Win32 COM |
| `keyring` | `25.7.0` | Windows Credential Manager |
| `python-docx` / `pypdf` | `1.2.0` / `7.4.2` | Document tools |
| `playwright` | `1.66.1` | Browser automation (Chromium binaries not yet pulled) |
| `faster-whisper` / `ctranslate2` / `onnxruntime` | `1.2.1` / `4.9.5` / `1.32.0` | Offline local STT |
| `sounddevice` / `numpy` | `0.5.6` / `2.6.0` | Audio capture & FFT/resampling |
| `huggingface_hub` / `tokenizers` | `2.8.0` / `0.23.3` | Whisper asset support |
| `pyinstaller` | `6.22.3` | Standalone `MITRA.exe` packaging |
| `edge-tts` | `7.4.3` | Optional online TTS (disabled by default) |

## 2. Newly Installed Packages (Verified Clean via `pip check`)

| Package | Version | Role |
| --- | --- | --- |
| `wheel` | `0.48.0` | Build tooling |
| `requests` | `2.34.2` | HTTP client utility |
| `pydantic` | `2.14.4` | Typed schema validation |
| `python-dotenv` | `1.2.5` | Optional local `.env` support |
| `platformdirs` | `4.16.0` | Standard OS app paths |
| `pyautogui` | `0.9.54` | DPI-aware mouse/keyboard fallback (`FAILSAFE=True`) |
| `pyperclip` | `1.11.0` | Unicode/Telugu clipboard paste helper |
| `pycaw` | `20260927` | CoreAudio volume interface |
| `screen-brightness-control` | `0.27.2` | Laptop display brightness control |
| `send2trash` | `2.2.0` | Safe Recycle Bin deletion |
| `mss` | `10.2.0` | Fast in-memory multi-monitor screen capture |
| `cryptography` | `51.0.1` | Local cryptographic primitives |
| `pytest` / `pytest-asyncio` / `pytest-cov` | `9.2.0` / `1.5.0` / `7.1.0` | Test runner & coverage |
| `aiofiles` | `25.1.0` | Async file I/O utility |
| `google-api-python-client` | `2.204.1` | Official Gmail / Calendar / Drive API SDK |
| `google-auth-oauthlib` | `1.6.0` | Google OAuth 2.0 helper |
| `msal` | `1.40.0` | Microsoft Graph / Outlook / OneDrive OAuth |

*Playwright Chromium cache detected locally:* `chromium-1223`, `chromium-1255`, `chromium_headless_shell-1223`, `chromium_headless_shell-1255` under `%LOCALAPPDATA%\ms-playwright`.

*Failed installations:* **None (0 failures, `INSTALL_EXIT=0`).**

## 3. Intentionally Deferred / Optional Packages (Minimum Stable Set)

| Package / Asset | Reason Deferred | Install Command (If Approved) |
| --- | --- | --- |
| `keyboard`, `mouse` | Overlap with Win32 `RegisterHotKey` + `pyautogui` and install global low-level hooks | Not needed |
| `ollama` (Python client) | Overlaps with existing stdlib streaming HTTP client [ollama_client.py](file:///C:/Users/ARJUN/Downloads/Mitra%20AI/mitra-windows/backend/ollama_client.py) | Not needed |
| `scipy` | Overlaps with `numpy` resampling/Hanning/FFT | Not needed |
| `opencv-python`, `pytesseract` + Tesseract binary (`eng`+`tel`) | Windows `Windows.Media.Ocr` is built-in; Tesseract requires external Windows binary installer | Manual Tesseract install + `pip install pytesseract` |
| `playwright install chromium` | ~150–300 MB browser download (requires user consent) | `.\.venv\Scripts\python.exe -m playwright install chromium` |
| `sentence-transformers` + `torch` (`intfloat/multilingual-e5-small`) | Large download (~1–2.5 GB) while current free RAM is `~4.0 GiB`; `local-ngram-v1` works offline now | See `requirements-vision.txt` |
| `openwakeword` | Package lacks a pre-trained custom `"Hey Mitra"` `.onnx` model | See `requirements-voice.txt` |
| `kokoro`, `soundfile`, `indic-parler-tts` | Large neural TTS stacks (`torch` + model weights) | See `requirements-voice.txt` |
| `qwen3:1.7b` / `qwen3:4b` / `qwen3:8b` | Large Ollama downloads (`~1.4–5.2 GiB`); **requires explicit approval** | `.\scripts\download_models.ps1` |
