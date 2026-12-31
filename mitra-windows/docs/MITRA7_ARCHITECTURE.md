# MITRA 7 — System Architecture

MITRA 7 upgrades MITRA 6 into a modular, local-first autonomous Windows desktop assistant while preserving the existing `pywebview` (Edge WebView2) obsidian-glass cockpit, `web/crystal3d.js`, `backend/tutor.py`, system tray, Mini Orb mode, and global hotkeys.

## Component Map

| Subsystem | Module(s) | Responsibility |
| --- | --- | --- |
| Typed contracts | `backend/contracts.py` | Enums (`VoiceState`, `TaskLifecycle`, `RoutingLevel`, `PermissionLevel`, `MemoryCategory`, `ResourceProfile`) and dataclasses (`EventEnvelope`, `CancellationToken`, `ApprovalBinding`, `ScreenSnapshot`, `ProactiveAlert`, `MemoryRecord`). |
| Event bus | `backend/event_bus.py` | Thread-safe pub/sub with wildcard subscription and bounded history ring buffer. |
| 4-Level Intelligence | `backend/intelligence_core.py`, `backend/intent_engine.py`, `backend/model_manager.py`, `backend/ollama_client.py` | L1 instant deterministic commands, L2 context-aware follow-ups, L3 local Ollama streaming reasoning (zero cloud fallback), L4 bounded autonomous execution. |
| Voice & Multilingual | `backend/voice_engine.py`, `backend/wake_word.py`, `backend/speech_backends.py`, `backend/language_engine.py` | 9-state `VoiceState` FSM, adaptive noise-floor VAD + auto-gain, WDM-KS/WASAPI/DirectSound/MME probing, `WakeWordDetector`, `faster-whisper` (multilingual guard), optional `IndicConformer`/`Kokoro`/`Indic Parler-TTS`, Windows SAPI offline TTS, English/Telugu/Tenglish barge-in. |
| Screen Awareness | `backend/screen_awareness.py`, `backend/tools/uia_tools.py` | Opt-in 5-layer stack: foreground app → window/monitors → UIA tree → Windows OCR / optional Tesseract → optional local Ollama vision (in-memory PNG bytes). Pauses on lock screen, password titles, and excluded apps. |
| Semantic Memory & Learning | `backend/semantic_memory.py`, `backend/feedback_engine.py`, `backend/store.py` | 6-category SQLite memory + derived embeddings (`intfloat/multilingual-e5-small` if installed, else offline 256-dim blake2b char/word n-gram vectors), non-destructive `schema_migrations`, unconfirmed inferred preference suggestions requiring explicit user approval. |
| Autonomous Execution | `backend/action_executor.py`, `backend/agent_engine.py`, `backend/task_planner.py`, `backend/task_runner.py` | Typed tool validation, bounded retries/steps/time, independent post-action verification, crash recovery (pauses previously running tasks — never auto-replays irreversible steps), per-task `CancellationToken`. |
| Proactive Intelligence | `backend/proactive_engine.py` | Opt-in monitors (battery `<15%`, RAM `>=88%`, CPU `>=85%`, disk `<15 GiB`, upcoming reminders, stalled tasks) with quiet hours, focus mode, cooldowns, dedupe, and rate limiting. |
| Security & Privacy | `backend/security_engine.py`, `backend/secrets_store.py`, `server.py` | 4-level permission engine independent of LLM prose, typed command allowlist, path traversal + Windows reparse-point check, SSRF guard with redirect validation, `<UNTRUSTED_DATA>` wrapping, secret redaction, task-bound expiring single-use approvals, Windows Credential Manager + DPAPI helpers, authenticated loopback dev server. |
| Performance & UI Bridge | `backend/performance_manager.py`, `backend/assistant.py`, `desktop_shell.py`, `web/*` | `ECO`/`BALANCED`/`PERFORMANCE` profiles, real hardware detection, sequential-loading memory gate, latency tracking, native `window.pywebview.api.*` bridge. |

## Execution Pipeline

```text
User / Voice / Hotkey
  → Normalization (language_engine, preserves original text)
  → 4-Level Routing (L1 Instant | L2 Context | L3 Local Ollama | L4 Autonomous Plan)
  → Tool Schema Validation (action_executor)
  → Centralized Risk & Permission Check (security_engine)
  → Task-Bound Expiring Approval Modal (if Level 2)
  → Execution (Windows OS / UIA / Browser / Docs / System)
  → Independent Verification (action_executor.verify_execution)
  → Audited State Push → Native UI / TTS (with barge-in cancellation)
```

## Non-Blocking Execution

All AI inference, STT transcription, TTS playback, OCR/screen capture, browser automation, and background task queues run off the WebView2 UI thread. Real-time events push asynchronously via `window.evaluate_js(...)` (native shell) or authenticated SSE `/api/events?token=...` (dev server).
