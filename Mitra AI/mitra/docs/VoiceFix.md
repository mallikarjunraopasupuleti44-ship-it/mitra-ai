# Voice and application fixes · 0.1.1

Tested on 24 December 2026 on the existing M4 MacBook Air. The new bundle was verified, installed at build/Mitra.app and restarted. The original bundle is retained locally as build/Mitra-0.1.0.backup. The project was edited in place.

## Start here

The [restarted app](evidence/voice-fix/Diagnostics.png) detected **EarPods Microphone** and showed **Not requested** for its own microphone permission. The Mac's default input was 44.1 kHz. Permissions reported by a terminal process do not establish the app's permission.

1. In Settings → Voice Diagnostics, click **Test Microphone**. Accept the macOS prompt if you want to use voice. Speak for five seconds. Look for input level and receiving frames. If needed, change System Settings → Sound → Input, then retry.
2. Click **Test Wake Word**. Say “Hey Mitra” once. Repeat the test with “Mitra”. It tests one utterance at a time without executing commands.
3. Click **Mic off · Enable wake listening** in the header. Wait for the listening status. Say “Hey Mitra”, wait for the chime and greeting, then say “Open WhatsApp”. Alternatively say “Hey Mitra, WhatsApp open chey” in one utterance. For a complete command the response goes directly to the result.
4. Switch to another app and repeat. Use **Mute** to stop, or **Stop and mute** in the menu bar. Wake listening is opt-in on every launch. The global shortcut ⌥⌘M interrupts a reply and starts a manual command.
5. If permission was denied, the panel links to macOS Microphone settings. Enable access there and restart if macOS asks. If output is missing, check Speak replies, sound output and the installed system voice.

## Causes and changes

- Wake listening previously started off and only accepted a few whole-utterance matches. It discarded wake phrases with commands. Tiny English Whisper also dropped the wake prefix on some Indian-English clips. See [baseline recognition](evidence/voice-fix/Before.txt). A second local pass now handles longer mixed speech. Wake name confidence and full transcript confidence are distinct. Weak commands go to review, with edit, retry and discard options. The fallback remains Whisper with local vocabulary hints. It is not a custom-trained keyword model.
- The original stream reported listening immediately after starting the engine and ignored failed conversions. The new controller checks permission, selected Core Audio input, audio format, model initialization, incoming frames, changes of input device and stalled delivery. Meter and wake tests are time-limited. Audio stays in RAM. Unmatched background speech is not stored as chat. The most recent accepted transcript and test result are session-only.
- A wake phrase now leads to a chime and an optional spoken greeting. Input is stopped before speech and waits for the synthesis delegate plus a short settling delay. Completion resumes the appropriate listening mode. Cancellation invalidates outstanding callbacks. The menu bar keeps access to mute and diagnostics when the main window is closed.
- WhatsApp, Calendar and System Settings were absent from the old approved list. Missing names went to model classification and could hit a generic refusal. The dedicated open_application tool resolves aliases and installed bundles, uses NSWorkspace and checks the returned process and foreground PID. Direct launches of listed apps in standard locations default to enabled unless an existing launch preference says otherwise. The Automation page controls this separately from folder access. For other names, only exact matches in standard app folders are considered and the resolved path must be reviewed. No user-supplied arguments, shell commands, paths or links are passed through the tool.
- The original bundle already had a microphone use description. The updated [ad-hoc signature](evidence/voice-fix/Signature.txt) includes the audio-input entitlement. The entitlement does not grant consent. See Apple's [audio input entitlement](https://developer.apple.com/documentation/bundleresources/entitlements/com.apple.security.device.audio-input) and [microphone permission flow](https://developer.apple.com/documentation/avfoundation/requesting-authorization-to-capture-and-save-media).

## Test results

The [regression log](evidence/voice-fix/Regression.txt) contains 102 PASS lines, including individual assertions and grouped checks. The suite exited successfully. The 16 voice cases use 44.1 kHz local speech files from the installed Rishi voice, converted through the same input resampler and speech gate. The two-turn test supplies PCM files instead of microphone input, uses real Whisper inference and muted AVSpeechSynthesizer callbacks, and invokes real app launches. No fake transcript or wake event is supplied. The file input hook is compiled only for the test executable. The app itself does not include it.

| Requested test | Actual evidence | Still requires live verification |
|---|---|---|
| 1. Hey Mitra | Matched a file, triggered synthesis and took the next audio command. | Real voice, room noise and audible greeting |
| 2. Mitra | Matched the shorter phrase in the second turn. | Microphone and accent variability |
| 3. Open WhatsApp | Verified net.whatsapp.WhatsApp, foreground PID 4219, from standalone and combined speech files. | Live capture |
| 4. Safari open chey | Verified com.apple.Safari, foreground PID 4168, from standalone and combined speech files. | Live capture |
| 5. Background listening | The file-based controller resumed after app switches. | Physical microphone while another app is frontmost and with only the menu bar open |
| 6. Offline | The recognizer, assistant controller, muted synthesis and launch tests ran with network access denied to the test process. | Whole-Mac disconnection was not performed. Launched apps can still use the network. |
| 7. Deny permission | The new app reported its actual permission as not requested. No privacy settings were changed. | Denial, recovery and grant need the user's macOS dialog interaction |
| 8. Mute | Mute cleared the session and invalidated in-flight recognition. | Physical input and macOS mic indicator turning off |
| 9. Mixed speech | The requested WhatsApp and Safari commands ran. VS Code and Downloads routed correctly. The Java request was held for review. Five negative controls stayed inactive. | Human pronunciation, longer conversations and false activations over time |
| 10. Restart | The old process quit, the new build launched, and Settings showed the selected device and both installed models. | Enable after restart with permission granted |

[Launch checks](evidence/voice-fix/Applications.txt) also confirmed the installed app IDs, a dynamically resolved TextEdit, missing-app handling and repeated activation. VS Code and Xcode are absent. An app being in front confirms activation, not a new process, an unlocked account, a specific window or message delivery.

## Reproduce

Run `scripts/test.sh --offline` for local fixtures, model and regression checks. Add `--voice-actions` to actually bring WhatsApp and Safari to the foreground from the fixtures. Add `--desktop` for direct launch tests including Finder. These tests do not request microphone access. A fresh launch with `open build/Mitra.app --args --voice-diagnostics` opens Settings. The current SDK still warns that the older audio tap API is deprecated. No idle battery or live microphone reliability claim is made.

## Changed files

| Area | Files |
|---|---|
| Audio and state | voice/Voice.swift, voice/Input.swift, voice/Transcript.swift, voice/Recognition.c, core/Bridge.h |
| Routing and automation | core/Planner.swift, core/Assistant.swift, automation/Desktop.swift, automation/OpenApplication.swift |
| Native UI and permissions | macos-app/Main.swift, macos-app/Pages.swift, macos-app/VoiceDiagnostics.swift, macos-app/Info.plist, macos-app/Mitra.entitlements |
| Build and test | scripts/build.sh, scripts/test.sh, scripts/voice-regression.sh, tests/Suite.swift, tests/VoicePath.swift, tests/audio.c |
| Documentation | README.md, docs/Guide.md, docs/Verification.md, this report and docs/evidence/voice-fix/ |
