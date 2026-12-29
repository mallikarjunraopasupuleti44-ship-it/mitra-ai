import SwiftUI

enum VoicePhase: String {
    case off = "Disabled", wake = "Wake listening", detected = "Wake detected"
    case command = "Listening", finalizing = "Finalizing speech"
    case processing = "Processing", executing = "Executing", speaking = "Speaking"
    case followUp = "Listening for follow-up", awaitingConfirmation = "Awaiting confirmation"
    case error = "Recoverable error", permission = "Microphone permission required"
    case starting = "Starting microphone…", test = "Testing microphone", success = "Completed"
}

struct FinalUtterance {
    let id: UUID
    let transcript: Transcript
    let confirmation: UUID?
}

struct VoiceMark: Identifiable {
    let id = UUID()
    let time = Date()
    let utterance: UUID
    let event: String
}

// Voice owns the devices. All inputs share one main-actor transition and delivery gate.
@MainActor class MitraConversationManager: NSObject, ObservableObject {
    @Published var phase: VoicePhase = .off {
        didSet { if phase != oldValue { mark(phase.rawValue) } }
    }
    @Published private(set) var marks: [VoiceMark] = []
    @Published var partial = ""
    @Published var response = ""
    @Published var pauseFraction = 0.0
    @Published var remaining: Int?
    @Published var wakePulse: Date?
    @AppStorage("continuousConversation") var continuous = false { willSet { objectWillChange.send() } }
    @AppStorage("followUpSeconds") var followUpSeconds = 15 { willSet { objectWillChange.send() } }
    @AppStorage("endpointMS") var endpointMS = 800 { willSet { objectWillChange.send() } }
    @AppStorage("extendedMS") var extendedMS = 1300 { willSet { objectWillChange.send() } }
    private(set) var utteranceID = UUID()
    private var pendingFinal: UUID?
    var confirmationID: UUID?
    var onFinal: ((FinalUtterance) -> Void)?
    var onExpired: (() -> Void)?
    var inConversation = false
    let liveCheck = CommandLine.arguments.contains("--live-check")
    private let traceQueue = DispatchQueue(label: "mitra.live.check")

    func mark(_ event: String) {
        let mark = VoiceMark(utterance: utteranceID, event: event)
        marks.append(mark)
        if marks.count > 96 { marks.removeFirst() }
        guard liveCheck else { return }
        // Opt-in validation build invocation. No samples or user text in this trace.
        let url = Bundle.main.bundleURL.deletingLastPathComponent().appendingPathComponent("live-check.log")
        traceQueue.async {
            let line = "\(mark.time.timeIntervalSince1970) \(mark.utterance.uuidString.prefix(8)) \(mark.event)\n"
            if !FileManager.default.fileExists(atPath: url.path) {
                FileManager.default.createFile(atPath: url.path, contents: nil, attributes: [.posixPermissions: 0o600])
            }
            guard let file = try? FileHandle(forWritingTo: url) else { return }
            defer { try? file.close() }
            _ = try? file.seekToEnd()
            try? file.write(contentsOf: Data(line.utf8))
        }
    }

    func speechStarted() {
        utteranceID = UUID()
        pendingFinal = utteranceID
        mark("Speech started")
    }

    func cancelUtterance() {
        pendingFinal = nil
        partial = ""
        pauseFraction = 0
        remaining = nil
    }

    func dispatchFinal(_ transcript: Transcript, id: UUID) {
        guard id == pendingFinal else { return }
        pendingFinal = nil
        partial = ""
        phase = .processing
        mark("Command dispatched")
        onFinal?(FinalUtterance(id: id, transcript: transcript, confirmation: confirmationID))
    }
}
