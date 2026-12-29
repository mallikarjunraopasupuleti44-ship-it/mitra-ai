import SwiftUI
import AVFoundation

struct VoiceDiagnostics: View {
    @ObservedObject var v: Voice
    @Environment(\.scenePhase) private var scene

    var body: some View {
        SmokedGlassPanel(title: "Voice & Wake Diagnostics", subtitle: v.live ? "LIVE" : "STANDBY", highlighted: v.testing != nil) {
            VStack(alignment: .leading, spacing: 10) {
                diagRow("Microphone permission", value: v.permissionLabel, accent: v.permission == .denied ? MitraColors.errorRed : MitraColors.whiteText)
                if v.permission == .denied || v.permission == .restricted {
                    Button("Open macOS Microphone Settings…") {
                        PermissionEngine.openPrivacyPane("Privacy_Microphone")
                    }
                    .buttonStyle(.borderedProminent)
                }
                diagRow("Audio input", value: v.device)
                InputLevel(levels:v.levels)
                diagRow("Audio stream", value: v.live ? "Receiving frames" : v.phase == .starting ? "Awaiting frames" : "Stopped")
                diagRow("Wake engine", value: wakeStatus, accent: v.background ? MitraColors.primaryCyan : MitraColors.secondaryText)
                diagRow("Wake model (tiny.en)", value: status(v.wakeLoaded, "ggml-tiny.en.bin"))
                diagRow("Speech recognition (small)", value: status(v.sttLoaded, "ggml-small.bin"))
                diagRow("Last wake confidence", value: v.confidence.map { "\(Int($0 * 100))%" } ?? "No sample")
                diagRow("Last wake phrase (isolated diag)", value: v.wakeTranscript.isEmpty ? "None" : v.wakeTranscript)
                diagRow("Last command transcript", value: v.transcript.isEmpty ? "None" : v.transcript)
                diagRow("Text to speech", value: !v.spoken ? "Muted" : v.speaking ? "Speaking" : "macOS · Ready")
                diagRow("Voice capability", value: VoiceCatalog.capabilityReport(selectedID: v.voiceID))
                diagRow("Optional neural TTS", value: OptionalNeuralTTS.statusDescription)
                diagRow("Latency diagnostics", value: latencySummary)
                DisclosureGroup("Conversation events · last \(v.marks.count)") {
                    ForEach(v.marks.reversed()) { mark in
                        HStack {
                            Text(mark.time.formatted(.dateTime.hour().minute().second().secondFraction(.fractional(3))))
                            Text(String(mark.utterance.uuidString.prefix(6))).foregroundStyle(.secondary)
                            Spacer()
                            Text(mark.event)
                        }.font(.system(size: 12).monospacedDigit())
                    }
                }
                if !v.automationError.isEmpty {
                    diagRow("Last automation notice", value: v.automationError, accent: MitraColors.amberWarning)
                }

                Divider().overlay(MitraColors.primaryCyan.opacity(0.15))

                HStack(spacing: 10) {
                    if v.testing != nil {
                        Button("End test") { v.endTest("Test cancelled.") }
                            .buttonStyle(.bordered)
                    } else {
                        Button("Test Microphone") { v.test(.meter) }
                            .buttonStyle(.bordered)
                        Button("Test Wake Word") { v.test(.probe) }
                            .buttonStyle(.bordered)
                        Button("Test Voice") {
                            v.say("Namaste! I am Mitra Core, running locally on your Mac.")
                        }
                        .buttonStyle(.bordered)
                    }
                    Button("Refresh") { v.checkPermission(); if v.background && v.phase == .error { v.enable() } }
                        .buttonStyle(.bordered)
                    Spacer()
                    if v.active {
                        Button("Mute", role: .destructive) { v.mute() }
                            .buttonStyle(.bordered)
                    }
                }

                if !v.testResult.isEmpty {
                    Text(v.testResult)
                        .font(.system(size: 12))
                        .foregroundStyle(MitraColors.primaryCyan)
                }

                Text("Tests use the current input device. Audio remains in RAM only. Wake phrase recognition diagnostics are isolated from the main command header.")
                    .font(.system(size: 11.5))
                    .foregroundStyle(MitraColors.secondaryText)
            }
        }
        .onAppear { v.refresh() }
        .onChange(of: scene) { _, new in if new == .active { v.refresh() } }
    }

    private func diagRow(_ label: String, value: String, accent: Color = MitraColors.whiteText) -> some View {
        HStack(alignment: .top, spacing: 12) {
            Text(label)
                .font(.system(size: 12.5))
                .foregroundStyle(MitraColors.secondaryText)
            Spacer()
            Text(value)
                .font(.system(size: 12.5, weight: .medium))
                .foregroundStyle(accent)
                .multilineTextAlignment(.trailing)
                .textSelection(.enabled)
        }
    }

    private var wakeStatus: String {
        if v.testing == .probe { return "Testing" }
        if v.phase == .error || (v.phase == .permission && v.permission != .notDetermined) { return v.phase.rawValue }
        if !v.background { return "Off" }
        if v.live && v.phase == .wake { return v.busy ? "Stop phrase only" : "Active" }
        return "Paused · " + v.state
    }

    private var latencySummary: String {
        let wakeLoad = v.wakeModelLoadMs.map { "\($0)ms" } ?? "-"
        let sttLoad = v.sttModelLoadMs.map { "\($0)ms" } ?? "-"
        let wakeDec = v.lastWakeLatencyMs.map { "\($0)ms" } ?? "-"
        let sttDec = v.lastSTTLatencyMs.map { "\($0)ms" } ?? "-"
        let tts = v.lastTTSStartMs.map { "\($0)ms" } ?? "-"
        return "Load(wake/stt): \(wakeLoad)/\(sttLoad) • Decode: \(wakeDec)/\(sttDec) • TTS start: \(tts)"
    }

    private func status(_ loaded: Bool, _ filename: String) -> String {
        if loaded { return "Loaded" }
        let path = SpeechAssets.modelPath(filename).path
        return FileManager.default.isReadableFile(atPath: path) ? "Installed · Not loaded" : "Missing · Run setup"
    }
}

private struct InputLevel: View {
    @ObservedObject var levels: VoiceMeter
    var body: some View {
        HStack {
            Text("Input level").foregroundStyle(MitraColors.secondaryText)
            Spacer()
            ProgressView(value:Double(levels.input),total:1).frame(width:150)
            Text("\(Int(levels.input*100))%").monospacedDigit().frame(width:42,alignment:.trailing)
        }
    }
}
