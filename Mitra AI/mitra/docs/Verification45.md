# MITRA 4.5 verification

24 December 2026 · Apple Silicon · arm64 · local.mitra.desktop

## What was observed on the microphone

The original running V4 window showed microphone permission granted, standby, and wake off. Both wake-on-launch and explicit transcript review were unset. V4 wrote the final recognized sentence to the keyboard draft and skipped submission if review was requested or confidence was below 78%. The old condition also discarded confirmation input while a task was busy.

The [first live trace](evidence/v45/first.csv) records the permission request, incoming microphone frames, 11 finalizations, one completed WhatsApp launch and three unclear follow-up attempts. The [second live trace](evidence/v45/adaptive.csv) records seven finalizations after adding adaptive noise handling. Default audio was EarPods at 44.1 kHz during the initial investigation. These early traces did not record device identifiers per event. The files contain timestamps, shortened random turn IDs and event metadata. Microphone PCM was never written to disk. Normal operation has a 96-entry in-memory event history. Existing local task history and study progress are separate.

| Event for live turn 68268439 | Time since previous listed event |
| --- | ---: |
| Speech gate opened | 0 ms |
| VAD finalized the segment | 4,299 ms |
| Final dispatched directly to Assistant | 727 ms |
| Verified WhatsApp launch | 641 ms |
| Local speech playback started | 1,662 ms |
| Playback completed | 1,602 ms |
| Follow-up frames arrived | 456 ms |

The largest measured post-command delay was speech startup. The app now prefers the meterable installed Indian-English voice when available. The first table interval includes both speech and silence. The logs cannot establish when the speaker's final syllable ended.

The user reported hearing a greeting after speaking. Neither captured trace includes a Wake detected event. The WhatsApp launch followed entry into command listening, so it demonstrates voice dispatch without Enter but cannot prove hands-free wake. Room sound sometimes held the gate open, including one 18.7-second segment. The subsequent build added a short rolling wake probe and bounded repeat requests. A repeat check of this revision waited for macOS access. Live reliability remains unresolved.

## Requested scenarios

| # | Scenario | Evidence and status |
| --- | --- | --- |
| 1 | Hey Mitra or Mitra | Both passed recorded speech. User heard a greeting. No correlated live wake event. |
| 2 | One-shot Safari | Real Safari foreground verified from recorded mixed speech. Exact live sentence unverified. |
| 3 | Open WhatsApp | Live auto-finalization, dispatch, launch, playback callbacks and resumption observed. No real message sent. |
| 4 | Java lesson | Recorded mixed speech started the lesson at 74% confidence. Live unverified. |
| 5 | Continue | A subsequent recording advanced the lesson without wake. Live unverified. |
| 6 | Interrupt | Playback cancellation is implemented. Spoken interruption needs a detected headset and sufficient speech before playback ends. Live unverified. |
| 7 | Pause after speech | Live finalization observed. Exact pause verified in gate tests only. |
| 8 | Internal pause | Synthetic gate test preserved a pause and used the extended endpoint. Live unverified. |
| 9 | Safari foreground | Background capture is independent of window focus. Live wake in Safari unverified. |
| 10 | Mute | In-flight decode discarded and wake preference cleared in tests. Live button timing unverified. |
| 11 | Mixed speech | Recorded Telugu-English commands passed. No verified live mixed command. |
| 12 | Offline | Network denied to test processes. System connectivity left alone. External apps can use their own network connections. |
| 13 | 20 commands | Twenty recordings through the production decoder and controller, with injected duplicate final callbacks, produced exactly 20 replies. Speech output muted for this stress run. Physical 20-turn run unverified. |
| 14 | Restart | Settings survived two test processes. The signed app relaunched. Automatic live capture after an opted-in production restart remains unverified. |
| 15 | Built-in mic and speakers | No paired hardware test. Also unverified are physical device swaps, sleep/wake, permission revocation, and controlled noise trials. |

## Implementation boundaries

- The manager owns the voice phase, utterance ledger, timings and session settings. The Voice subclass manages AVAudioEngine, the speech queue, and local playback. The optional keyboard path keeps its draft. Partial English previews are provisional and may differ from final multilingual recognition.
- The VAD uses an adaptive RMS threshold. Defaults are 200 ms voiced, 800 ms silence, 1,300 ms for longer or previously paused phrases, 8 seconds to begin a command and a 20-second buffer cap. Follow-up defaults to 15 seconds and can be set to 5–60 seconds or continuous. A manual session ends with the microphone off unless wake was enabled.
- The offline wake detector uses Whisper tiny.en with a small-model fallback. Only a standalone keyword can wake from a rolling probe. An action needs an endpoint. Confidence scores are decoder heuristics, not identity verification. Short or noisy speech can still be missed. Recovery uses a stream watchdog, one immediate retry and up to three delayed restarts.
- Output metering uses AVAudioPlayer for the default installed system voice. The direct AVSpeech fallback has no playback meter. Speaker playback suspends recognition to avoid feedback. On recognized headphones, Stop Mitra or a high-confidence wake-prefixed command can interrupt a longer reply. Speech overlapping the last part of playback can be missed.
- A voice-initiated WhatsApp draft can accept a confident Yes after its own spoken prompt. A No, stale response, timeout, failed playback, or draft mismatch cannot authorize sending. The native adapter requires an exact, unique contact row, identifiable chat heading, and matching composer and draft. WhatsApp versions exposing different Accessibility metadata may be refused. A new visible message and cleared composer indicate UI submission only. No delivery receipt is claimed. Actual message workflow tests used a test adapter.
- Safari plus YouTube and volume commands were parsed without navigating to an external page or changing system volume during the checks. A Safari URL handoff cannot verify page load. MITRA Core remains a deterministic command and local lesson engine.

## Build and reproducibility

The application at [build/Mitra.app](../build/Mitra.app) passed [strict ad hoc signing verification](evidence/v45/signing.txt) and launched on this Mac. The previous V4 bundle is retained at build/Mitra-v4.backup. The new signature is local and has no Developer ID or notarization. macOS can require fresh consent for each changed ad hoc binary. In the [last bounded check](evidence/v45/final-permission.txt), authorization remained pending for five minutes before automatic disable. The installed app was then launched in normal mode with wake off, as shown in the [final cockpit screenshot](evidence/v45/Cockpit.png).

Run `scripts/test.sh --offline --voice-actions` from the project root. The [regression output](evidence/v45/regression.txt) recorded exit status 0 and 270 PASS lines across several runs, including repeated assertions. The 16 recorded regression cases use the installed Rishi voice. Four app-launch checks verified the actual foreground application. The two-turn test used live synthesis callbacks with playback volume zero. The 20-command check used a Java request, Continue, and 18 status requests, with a deliberate attempt to redeliver every final. The separate Yes and No checks used a test double. The raw decoder probes at the end of the log are diagnostics and contain recognition errors, including mixed-language words. They are not additional passing tests.

The Metal test compiled the shaders, rendered nonempty pixels at 1280 × 800 with 4× MSAA, and measured a 1.02 ms mean offscreen frame time in this run. This is not an on-screen FPS estimate. Idle rendering is capped at 30 FPS, with lower caps for reduced motion and background power management.

The opt-in `--live-check` launch argument requests microphone access and limits recognized commands to Safari and WhatsApp launches, greetings, status, help and local lessons. It writes an event-only trace beside the app and mutes after five minutes. It does not bypass system permission. The production launch does not write this trace.
