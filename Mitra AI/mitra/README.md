# MITRA 6 for macOS

Open [Mitra.app](build/Mitra.app) or run `scripts/launch.sh`. This local arm64 build targets macOS 14 and later. It uses the installed Homebrew whisper.cpp and ggml libraries, bundled Whisper tiny.en and small models, installed macOS voices, SQLite and the existing MITRA Core. Speech recognition and planning run on this Mac. Websites opened by an explicit command can require internet access.

## Talk to MITRA

1. Choose **Enable Microphone** and allow macOS microphone access. If access was denied, use **Open System Settings** to change Microphone under Privacy & Security. The microphone icon shows whether frames are arriving. Wait for **Wake listening**, which requires a live input and loaded wake detector.
2. Say **Hey Mitra** or **Mitra**, wait for the greeting, then say **Explain Java**. Pause to submit. A single phrase such as “Mitra, Safari open chey” also works. Voice commands keep the keyboard draft intact.
3. Say **Continue** after playback. Follow-up listening defaults to 15 seconds, then returns to wake mode. Change the interval or turn on continuous conversation in Settings. The keyboard button is for typing. Press ⌥⌘M for a manual session or click the crystal after granting access. Hold the waveform in Focus to use push-to-talk.
4. **Stop** ends the current turn. Click the active microphone switch or choose **Stop and mute** in the menu bar to disable background listening. Closing or minimizing the window leaves an enabled wake detector available. Wake preference persists across ordinary launches. Speaker playback pauses capture to limit echo. “Stop Mitra” during playback requires a supported headset.
5. Expand **Voice diagnostics** in Settings to see device, model, timing, input and transcription status. Wake recognition is probabilistic. Mixed Telugu-English commands work within MITRA Core’s supported intents. The provisional English caption can differ from the final multilingual transcript. Spoken review is optional. Sensitive actions keep their existing approval steps. Check WhatsApp before retrying an unverified send.

## Navigate

- Drag to orbit, move the pointer for parallax, scroll to zoom, and double-click to reset. The lower-right camera menu selects Front, Orbit, Detail or Cinematic. Detail intentionally zooms into the center.
- The lower-left history button opens recent actions. The gauge opens performance measurements. A task panel shows the current plan and verified steps automatically.
- Use the navigation rail or ⌘1–⌘7 for Home, Assistant, Workspace, Automation, Memory, Learning and Settings. Use the top-right controls for Mini and Immersive. Escape exits Immersive.
- Reduce Motion honors macOS and the app setting. Mini uses a lower frame budget. Hidden windows stop drawing independently of microphone permission.

## Build and verify

Run `scripts/setup.sh` for initial dependencies. To build from an existing setup and run tests, use the following commands.

```sh
MITRA_RELEASE=1 scripts/build.sh
scripts/test.sh --offline
scripts/test.sh --voice-actions
build/suite v3-graphics voice-render
```

The voice-actions tests bring Safari and WhatsApp to the foreground. Keep the Mac unlocked. Message approvals use a test adapter. The combined rendering test uses local fixtures created by the voice tests. Development builds are ad hoc signed, so rebuilding can prompt for microphone access again. The app checks for a compiled Metal library and otherwise compiles the embedded shader source locally.

See [V6 verification](docs/Verification6.md) and the [historical V4.5 report](docs/Verification45.md).
