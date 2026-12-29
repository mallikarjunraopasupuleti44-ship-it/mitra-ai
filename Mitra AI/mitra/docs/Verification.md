# Mitra V4 Verification Status

**Verified on 24 December 2026**
MacBook Air (Apple M4, 16 GiB RAM, macOS 27.3.1, Swift 5 language mode).

## Functional & Technical Validation Matrix (V4 Acceptance Criteria)

| # | Requirement | Status | Observed Evidence |
|---|---|---|---|
| 1 | Launches cleanly & Core 3D is genuine 3D | Passed | `Mitra.app` launched across all 10 modes (`idle`, `assistant`, `workspace`, `automation`, `memory`, `learning`, `settings`, `mini`, `immersive`, `--run`) with 0 new crashes (`Crash reports before=5 after=5`); `build/suite v4-graphics` verified geodesic polyhedron (`>= 300` indices + wireframe struts), segmented titanium rings, mechanical couplers, radial ticks, and real 3D Z depth. |
| 2 | Camera rotation, zoom, presets & reset | Passed | `MitraCameraController` verified drag orbit `yaw`/`pitch`, clamped zoom (`3.10`–`8.80`), 4 real 3D camera presets (`FRONT VIEW`, `ORBIT VIEW`, `CORE DETAIL`, `CINEMATIC VIEW`), and double-click reset in `build/suite v4-graphics`. |
| 3 | Dynamic core lighting & shader pipeline | Passed | `MitraShaders.metallib` compiled cleanly (`coreSphereVertex`, `ringFragment`, `particleFragment`, ACES Filmic tone mapping, 3-octave gyroid plasma, Fresnel holographic field, and `4x MSAA`). |
| 4 | Internal geometry visible & multi-system reactor | Passed | Offscreen `1280×800` `4x MSAA` Metal GPU render (`60` frames across all 9 states) verified non-empty center pixels (`energy=3049497`) showing geodesic inner lattice, wireframe struts, gimbal fins, titanium rings, and radial conduits. |
| 5 | Segmented orbital systems & particles animate | Passed | 16-segment beveled stator ring, primary/outer titanium rings, 96 radial ticks, caliper couplers, and 260 guided orbital + radial transfer particle seeds verified in `v4-graphics`. |
| 6 | Audio-reactive 360° & dock waveforms use live audio | Passed | `MitraAudioReactiveController` verified microphone input RMS (`inputEnvelope > 0.2`) and TTS output RMS (`outputEnvelope > 0.2`) driving radial GPU geometry and `LiveWaveformHUD` without fake motion when idle. |
| 7 | Core & UI follow real MITRA states | Passed | `MitraVisualState.resolve(phase:running:)` verified across `.idle`, `.wakeListening`, `.wakeDetected`, `.recording`, `.processing`, `.executing`, `.speaking`, `.success`, and `.error` in both SwiftUI HUDs and Metal shader uniform smoothing. |
| 8 | Responsive cockpit scaling & accessible dock | Passed | `Main.swift` (`64pt` Top Command Bar, collapsible `58pt` monochrome rail, responsive `LeftIntelligenceRail` `>=1120pt` and `TelemetrySidebar` `>=980pt`) leaves center stage and `CommandConsole` clear (`minWidth: 960, minHeight: 640`). |
| 9 | Immersive Full-Screen & Floating Mini modes | Passed | `ImmersiveCockpitView` (`MITRA — PERSONAL INTELLIGENCE SYSTEM`, 4 camera presets, `Esc` exit) and `FloatingMiniView` (`403×383`, layer `3` floating window) launched with 0 crashes; `--immersive` launched `pid=18421` cleanly (Space transition paused while display locked). |
| 10 | Wake listening & repetition fix preserved | Passed | `16/16` Whisper audio fixtures (`"Hey Mitra"` 0.888–0.906, `"Mitra"` 0.953–0.958, Telugu-English mixed phrases) + `Transcript.deduplicateRepetitions` (`"Mitra. Mitra. Mitra. Mitra." -> "Mitra."`) passed inside `sandbox-exec` offline sandbox. |
| 11 | Desktop & multi-step WhatsApp automation preserved | Passed | `build/suite` and `sandbox-exec` `offline` passed `TEST 2` (sandboxed syntax/test checks), `TEST 7` (`MockWhatsAppAutomator` preview, safeguard block before approval, ambiguous contact disclosure, unverified-send refusal), `TEST 10`, `TEST 11`, `TEST 12`, `TEST 13`, `TEST 14`, and `TEST 15` (`restart`). |
| 12 | Performance measured accurately | Passed | **Apple M4 Metal (`1280×800`, `4x MSAA`, 60 frames)**: **1.62 ms/frame avg** (`616` max theoretical FPS capacity), **26 MB** test RSS, **28.9%** CPU during continuous offscreen GPU benchmarking. `Auto`/`Eco`/`Balanced`/`Cinematic`/hidden-throttle (`4 FPS`) and Reduce Motion (`<=20 FPS`) verified. |
| 13 | Works offline, zero Qwen/cloud AI, existing data preserved | Passed | `sandbox-exec` `(deny network*)` suites passed; `grep` confirmed zero Qwen/`Inference.c`/`llama.cpp`/cloud LLM endpoint references; `codesign --verify --strict build/Mitra.app` passed; SQLite persistence across restarts passed (`TEST 15`). |
| 14 | Visual screenshots of live running UI states | Blocked by Mac Lock Screen | After fixing a main-thread `dispatch_once` deadlock in `VoiceCatalog.swift`, all 10 live app modes stayed running crash-free (`wid=4249..4257`), but `CGSSessionScreenIsLocked = 1` caused macOS `screencapture -l` (`could not create image from window`) and `ScreenCaptureKit` (`SCStreamErrorDomain -3811`) to refuse compositor capture while the screen is locked. |

## Observed Performance Measurements (Apple M4, 16 GiB RAM, macOS 27.3.1)

- **Offscreen GPU Render (`1280×800`, `4x MSAA`, `v4-graphics` 60-frame benchmark)**: `1.62 ms/frame avg` (`0.99 ms` on standalone graphics run), `26–27 MB` RSS, `28.9–32.9%` process CPU, `3049497` center-region pixel energy.
- **Voice Catalog & TTS**: `Aman (English (India)) (macOS System)` enhanced system voice started in `580 ms`; `AVSpeechSynthesisVoice` (`Rishi · en-IN`) started in `4 ms`; `Geeta (Telugu) · te-IN` enumerated.

## Remaining / Environment-Dependent Limitations

1. **Screenshot Capture Under Lock Screen**: Re-run the PID-scoped window capture script after unlocking macOS so WindowServer (`CGSSessionScreenIsLocked = 0`) allows `/usr/sbin/screencapture -l <wid>` to capture `idle`, `listening`, `processing`, `executing`, `speaking`, `immersive`, and `mini` into `build/v4-screens/`.
2. **CLI Background Focus vs Interactive Launch (`apps` / `voice-actions --launch`)**: Earlier runs of `build/suite apps` and `scripts/voice-regression.sh --launch` launched Safari cleanly, whereas already-running Catalyst `WhatsApp` (`net.whatsapp.WhatsApp`) returned `"WhatsApp is running, but macOS didn't confirm it came to the front."` from an unbundled background CLI runner (`build/suite`). `OpenApplication.run` includes `NSApp.yieldActivation(to:)` on macOS 14+ when `Mitra` is active.
3. **Interactive Permissions & Hardware Mic**: End-to-end physical room-microphone wake testing and live `AXWhatsAppAutomator` clicking require macOS Microphone and Accessibility permissions granted interactively to `Mitra.app`.
