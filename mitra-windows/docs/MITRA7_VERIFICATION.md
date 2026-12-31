# MITRA 7 — Verification Matrix & Benchmark Report

Generated from live execution on Windows 11 (`10.0.26340`, AMD64). No fabricated numbers; optional hardware/models not installed locally are explicitly marked.

## Automated Test Suite

- **Command:** `.\.venv\Scripts\python.exe -m pytest -q` (plus `scripts/doctor.py`)
- **Result:** **61 / 61 passed (`PYTEST_EXIT=0`)** — zero warnings, `pip check`: `No broken requirements found.`
- **JS Syntax Check:** `node --check web\app.js`, `web\voice.js`, `web\crystal3d.js` → **`JS_EXIT=0`**

*Note: See [MITRA7_DEPENDENCIES.md](MITRA7_DEPENDENCIES.md) for the exact reused, newly installed, and deferred optional dependency report.*

Suites executed:
- `tests/test_mitra.py` (19 MITRA 6 regression + MITRA 7 auth/version smoke tests)
- `tests/test_mitra7_intelligence.py` (6 tests: 4-level routing, RAM-aware recommendations, cloud non-fallback, streaming + RAG mock, truncation/JSON validation, Telugu time/profiles)
- `tests/test_mitra7_voice.py` (5 tests: multilingual Whisper `.en` guard, wake-word honesty/debounce/false triggers, token preservation & TTS segmentation, EN/TE/Tenglish barge-in, 9-state FSM)
- `tests/test_mitra7_memory.py` (4 tests: legacy migration + 6 categories, semantic dedupe/search/Telugu retrieval/delete-embedding, forget/expiration/secret block, unconfirmed feedback inferences)
- `tests/test_mitra7_screen.py` (3 tests: opt-in disabled pause, excluded apps & password title / lock screen pause, `<UNTRUSTED_DATA>` wrapping)
- `tests/test_mitra7_security.py` (7 tests: command allowlist/chaining, path traversal/sensitive/reparse-point mock, SSRF/scheme block, prompt injection & secret redaction, 4-level permissions, `ApprovalManager` mismatch/poison/replay/expiry/isolation, `server.py` `401` + bad `Host` `403`)
- `tests/test_mitra7_autonomy.py` (4 tests: schema validation & independent file verification, cancellation & bounded invalid-JSON retry limit, Level-3 executor block, crash recovery pauses instead of replaying)
- `tests/test_mitra7_proactive.py` (3 tests: low battery + cooldown dedupe, high RAM / focus mode / subscription toggle, disabled + hourly rate limit)
- `tests/test_mitra7_integration.py` (3 tests: remember → restart → persist → forget with explicit approval, proactive event + prohibited refusal + emergency stop, time intent + v7.0 snapshot contract)

## Measured Local Benchmark (`scripts/benchmark_mitra7.py`)

Hardware detected on this PC:
- **CPU:** AMD Ryzen AI 7 350 w/ Radeon 860M (8 physical / 16 logical cores)
- **GPU:** AMD Radeon(TM) 860M Graphics (`cpu-int8`, `rocm/vulkan (ollama)`, `directml`)
- **RAM:** `4.21 GiB` available / `23.29 GiB` total (81.9% used) → recommended profile: **`eco`**
- **Disk Free:** `498.9 GiB`
- **Sync WMI Probe Time:** `2832.5 ms` (offloaded to async background thread in `Assistant.snapshot()` so UI stays instant)
- **Cached Ollama Manifests:** `llama3.2:latest`, `moondream:latest`, `qwen:latest` (`ollama` daemon was not running during benchmark; `qwen3:*` not pulled yet)

| Operation | Samples | Avg (ms) | P95 (ms) | Max (ms) |
| --- | ---: | ---: | ---: | ---: |
| Deterministic intent parse (EN/TE/Tenglish) | 200 | 0.584 | 0.955 | 38.372 |
| Task planning (`build_plan`) | 200 | 0.033 | 0.074 | 0.566 |
| Security validation (4 calls/iter, offline) | 50 | 0.152 | 0.353 | 1.152 |
| Semantic memory insert (`local-ngram-v1` + SQLite) | 40 | 8.951 | 10.855 | 12.860 |
| Semantic memory search (40 rows) | 60 | 6.570 | 10.794 | 12.345 |

*Ollama LLM TTFT and live Whisper RTF were not measured here because the Ollama daemon was stopped and benchmark ran without a live audio recording.*

## Feature Verification Table

| Feature | Implementation Status | Test Status | Local or Online | Known Limitations |
| --- | --- | --- | --- | --- |
| Existing UI, Obsidian Cockpit, `crystal3d.js`, Mini Orb, Tray, Hotkeys | IMPLEMENTED AND VERIFIED | JS check + bundle test + exe smoke-check | Local | WebView2 opaque origin uses in-memory storage fallback; hotkeys require desktop session |
| 4-Level Intelligence Router (`intelligence_core.py`) | IMPLEMENTED AND VERIFIED | Unit + integration tests passed | Local | L3 requires running Ollama daemon |
| Local Ollama Client, Streaming & `ModelManager` | IMPLEMENTED BUT NOT HARDWARE-VERIFIED | Mocked streaming/JSON/cancel tests passed | Local | Ollama daemon not running; `qwen3:1.7b`/`4b`/`8b` not pulled locally yet |
| Multilingual Intent Engine (EN / TE / Tenglish) | IMPLEMENTED AND VERIFIED | Regression + benchmark tests passed | Local | Complex Telugu sentences outside deterministic rules require L3 Ollama |
| Offline Faster-Whisper STT & `.en` Guard | IMPLEMENTED BUT NOT HARDWARE-VERIFIED | Selection/FSM/audio-norm tests passed; live mic tested in MITRA 6 | Local | Only `base.en`, `small.en`, `large-v3-turbo` cached locally (`tiny`/`base`/`small` multilingual not pulled) |
| Optional AI4Bharat IndicConformer STT | PARTIALLY IMPLEMENTED | Adapter contract only | Local (optional) | Package/model weights not installed; often requires isolated WSL2 env on Windows |
| Wake-Word Detection (`wake_word.py`) | IMPLEMENTED AND VERIFIED | Transcript wake, debounce & false-trigger tests passed | Local | No custom trained MITRA OpenWakeWord `.onnx` model installed (`openwakeword` absent) |
| Local TTS (`SAPI` + optional `Kokoro` / `Indic Parler-TTS`) | IMPLEMENTED BUT NOT HARDWARE-VERIFIED | Provider status & segmentation tests passed | Local (Edge opt-in online) | `Kokoro` & `Indic Parler-TTS` not installed; Telugu SAPI voice depends on Windows speech pack |
| Barge-In & Emergency Stop | IMPLEMENTED AND VERIFIED | Unit + integration tests passed | Local | Mid-sentence mic echo cancellation depends on hardware speaker/mic acoustics |
| 5-Layer Screen Awareness (`screen_awareness.py`) | IMPLEMENTED BUT NOT HARDWARE-VERIFIED | Privacy pause & `<UNTRUSTED_DATA>` tests passed | Local | Opt-in OFF by default; Tesseract not installed; Layer 5 vision requires running Ollama + `moondream`/`qwen2.5vl` |
| 6-Category Semantic Memory (`semantic_memory.py`) | IMPLEMENTED AND VERIFIED | Migration, dedupe, TE/EN retrieval, delete-embedding tests passed | Local | Uses `local-ngram-v1` offline vectors; `sentence-transformers` / `intfloat/multilingual-e5-small` not installed |
| Feedback & Adaptation Engine (`feedback_engine.py`) | IMPLEMENTED AND VERIFIED | Unconfirmed inference & approval tests passed | Local | Tracks local counts/corrections only (no weight fine-tuning) |
| Bounded Autonomous Agent & Crash Recovery | IMPLEMENTED AND VERIFIED | Schema, verification, retry-limit, cancel & recovery tests passed | Local | Real multi-step LLM execution depends on running local Ollama tool-calling model |
| Playwright Browser Automation & SSRF Guard | IMPLEMENTED BUT NOT HARDWARE-VERIFIED | SSRF/scheme unit tests passed | Online (targets) | Playwright Python package installed, Chromium browser binaries not downloaded yet |
| Proactive Intelligence (`proactive_engine.py`) | IMPLEMENTED AND VERIFIED | Cooldown, dedupe, focus mode, rate limit & event tests passed | Local | Runs 30s polling loop; quiet hours default `23:00–07:00` |
| Security & Permission Engine (`security_engine.py`) | IMPLEMENTED AND VERIFIED | Command, path, reparse-point, SSRF, injection, approval tests passed | Local | SQLite DB itself is unencrypted (OS ACLs + `secure_delete=ON`); DPAPI helpers available for secrets |
| Hardened Dev Server (`server.py`) | IMPLEMENTED AND VERIFIED | `401` unauth, `403` bad `Host`, token auth & SSE tests passed | Local (`127.0.0.1`) | Optional dev fallback only; native `MITRA.exe` opens zero ports |
| Windows Packaging (`dist\MITRA\MITRA.exe`) | IMPLEMENTED AND VERIFIED | PyInstaller build + launch smoke-check (see below) | Local | Rebuilt for current Windows x64 environment only |
