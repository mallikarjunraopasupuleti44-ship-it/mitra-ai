import SwiftUI
import AVFoundation

// Main-thread envelopes have a narrow observation scope. Updating the 18 bars
// must not rebuild the persistent window, page hierarchy, menus or backdrop.
@MainActor final class VoiceMeter: ObservableObject {
    var input: Float = 0
    var output: Float = 0
    @Published var history = Array(repeating:Float.zero,count:18)
}

@MainActor final class Voice: MitraConversationManager, AVSpeechSynthesizerDelegate, AVAudioPlayerDelegate {
    enum Mode {
        case wake, command, pushToTalk, meter, probe, followUp, confirmation
        var request: Bool { [.command, .pushToTalk, .followUp, .confirmation].contains(self) }
        var phase: VoicePhase {
            switch self {
            case .wake: return .wake
            case .probe, .meter: return .test
            case .command, .pushToTalk: return .command
            case .followUp: return .followUp
            case .confirmation: return .awaitingConfirmation
            }
        }
    }
    @Published private var captionPage = 0
    private var captionPages: [String] = []
    var caption: String {
        captionPages.indices.contains(captionPage) ? captionPages[captionPage] : response
    }
    // Split only the display. Playback and the full text remain unchanged.
    static func pages(for text: String) -> [String] {
        var pages = [String]()
        for word in text.split(whereSeparator: { $0.isWhitespace }) {
            if let last = pages.last, last.count + word.count < 96 {
                pages[pages.count-1] += " " + word
            } else { pages.append(String(word)) }
        }
        return pages
    }
    private var hasSpeech = false
    private var partialAt = 0
    private var decodingPartial = false
    private var recovery = 0
    private var sleeping = false
    private var bargeEngine: AVAudioEngine?
    private var followDeadline: TimeInterval?
    private var observers = [NSObjectProtocol]()
    @Published private(set) var background = false
    let levels = VoiceMeter()
    private var meterHistory: [Float] {
        get { levels.history }
        set { levels.history = newValue }
    }
    private func meter(_ sample: Float) {
        meterHistory = Array(meterHistory.dropFirst()) + [min(1, max(0, sample))]
    }
    private(set) var level: Float {
        get { levels.input }
        set { levels.input = newValue }
    }
    private(set) var speechLevel: Float {
        get { levels.output }
        set { levels.output = newValue }
    }
    @Published private(set) var wakeTestCaption = ""
    @Published private(set) var live = false
    @Published private(set) var device = InputDevice.current()?.name ?? "No input device"
    @Published private(set) var permission = AVCaptureDevice.authorizationStatus(for: .audio)
    @Published private(set) var wakeLoaded = false
    @Published private(set) var sttLoaded = false
    @Published private(set) var confidence: Float?
    @Published private(set) var transcript = ""
    @Published private(set) var wakeTranscript = ""
    @Published private(set) var issue = ""
    @Published private(set) var testResult = ""
    @Published private(set) var testing: Mode?
    @Published private(set) var wakeModelLoadMs: Int?
    @Published private(set) var sttModelLoadMs: Int?
    @Published private(set) var lastWakeLatencyMs: Int?
    @Published private(set) var lastSTTLatencyMs: Int?
    @Published private(set) var lastTTSStartMs: Int?
    @Published var automationError = ""
    @Published var result = ""

    var wakeLabel: String {
        if phase == .wake && live && wakeLoaded { return "Wake listening" }
        if background { return phase == .error || phase == .permission ? "Wake unavailable" : "Wake paused" }
        return active && live ? "Mute mic" : "Enable wake"
    }
    var state: String { phase.rawValue }
    var speaking: Bool { phase == .speaking }
    var command: Bool { mode?.request == true }
    var active: Bool { mode != nil || background || speaking || phase == .detected }
    var permissionLabel: String { Self.describe(permission) }

    static func describe(_ value: AVAuthorizationStatus) -> String {
        switch value {
        case .authorized: return "Granted"
        case .notDetermined: return "Not requested"
        case .denied: return "Denied"
        case .restricted: return "Restricted"
        @unknown default: return "Unavailable"
        }
    }

    @AppStorage("sensitivity") var threshold = 0.76 { willSet { objectWillChange.send() } }
    @AppStorage("vocab") var vocab = "React, Java, Python, GitHub, Vercel, localhost, TypeScript, VS Code, API" { willSet { objectWillChange.send() } }
    @AppStorage("listenLanguage") var language = "auto" { willSet { objectWillChange.send() } }
    @AppStorage("spoken") var spoken = true { willSet { objectWillChange.send() } }
    @AppStorage("rate") var rate = 0.49 { willSet { objectWillChange.send() } }
    @AppStorage("voiceID") var voiceID = "" { willSet { objectWillChange.send() } }
    @AppStorage("review") var review = false { willSet { objectWillChange.send() } }
    @AppStorage("autoWake") var autoWakeOnLaunch = false { willSet { objectWillChange.send() } }

    let synth = AVSpeechSynthesizer()
    var queue: DispatchQueue { Self.recognition }
    private static let recognition = DispatchQueue(label: "mitra.whisper", qos: .userInitiated)
    var onStop: (() -> Void)?
    var onWake: (() -> Void)?
    var greetingProvider: (() -> String)?

    private(set) var busy = false
    private var work: VoicePhase = .processing
    private var mode: Mode?
    private var engine: AVAudioEngine?
    private var activeTap: InputTap?
    private var token = UUID()
    private var activeSpeechID: UUID?
    private var activeUtterances = [AVSpeechUtterance]()
    private var audioPlayer: AVAudioPlayer?
    private var sayProcess: Process?
    private var sayTempFile: URL?
    private var watch: Task<Void, Never>?
    private var waveTask: Task<Void, Never>?
    private var lastFrame: TimeInterval = 0
    private var peak: Float = 0
    private var afterSpeech: (() -> Void)?
    private var activity: NSObjectProtocol?
    private var lastSpokenNormalized = ""
    private var lastSpeechEndedAt: TimeInterval = 0
    private var speechRequestedAt: TimeInterval = 0
    private var speechStartMeasured = false
    private var playbackFailed = false
    private let uptime = { ProcessInfo.processInfo.systemUptime }

    override init() {
        super.init()
        synth.delegate = self
        let center = NSWorkspace.shared.notificationCenter
        for name in [NSWorkspace.willSleepNotification, NSWorkspace.didWakeNotification] {
            observers.append(center.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                Task { @MainActor in self?.sleepChanged(name == NSWorkspace.willSleepNotification) }
            })
        }
    }

    deinit {
        for observer in observers { NSWorkspace.shared.notificationCenter.removeObserver(observer) }
    }

    private func sleepChanged(_ asleep: Bool) {
        sleeping = asleep
        if asleep {
            interrupt()
            if confirmationID != nil { onExpired?() }
            inConversation = false
        } else {
            recovery = 0
            resume()
        }
    }

    func clearTranscript() {
        transcript = ""
        response = ""
        wakeTestCaption = ""
        wakeTranscript = ""
        confidence = nil
        testResult = ""
        automationError = ""
    }

    func refresh() {
        permission = AVCaptureDevice.authorizationStatus(for: .audio)
        if engine == nil {
            device = InputDevice.current()?.name ?? "No input device"
        }
    }

    func checkPermission() {
        let old = permission
        refresh()
        if old != .authorized, permission == .authorized, background, mode == nil { resume() }
        if permission != .authorized && live { denied() }
    }

    func enable(persist: Bool = true) {
        if persist && !liveCheck { autoWakeOnLaunch = true }
        recovery = 0
        guard !background else { resume(); return }
        background = true
        activity = ProcessInfo.processInfo.beginActivity(
            options: [.userInitiatedAllowingIdleSystemSleep],
            reason: "User enabled offline wake listening"
        )
        if !speaking && !command { resume() }
    }

    private func disable() {
        background = false
        if let activity {
            ProcessInfo.processInfo.endActivity(activity)
            self.activity = nil
        }
    }

    func mute(persist: Bool = true) {
        wakeTestCaption = ""
        if persist && !liveCheck { autoWakeOnLaunch = false }
        disable()
        inConversation = false
        if confirmationID != nil { onExpired?() }
        confirmationID = nil
        testing = nil
        testResult = ""
        interrupt()
    }

    private func closeInput() {
        watch?.cancel(); watch = nil
        if let engine {
            engine.stop()
            engine.inputNode.removeTap(onBus: 0)
            self.engine = nil
        }
        activeTap = nil
        mode = nil
        level = 0
        meterHistory = Array(repeating: 0, count: 18)
        live = false
    }

    func stopMic() {
        token = UUID()
        cancelUtterance()
        closeInput()
        phase = busy ? work : .off
    }

    func interrupt() {
        testing = nil
        if activeSpeechID != nil { mark("Speech interrupted") }
        activeSpeechID = nil
        activeUtterances.removeAll()
        afterSpeech = nil
        waveTask?.cancel(); waveTask = nil
        speechLevel = 0
        synth.stopSpeaking(at: .immediate)
        stopBarge()
        if sayProcess?.isRunning == true { sayProcess?.terminate() }
        sayProcess = nil
        audioPlayer?.stop(); audioPlayer = nil
        if let tmp = sayTempFile { try? FileManager.default.removeItem(at: tmp); sayTempFile = nil }
        stopMic()
    }

    private func fail(_ message: String, permissionRequired: Bool = false) {
        testing = nil
        interrupt()
        issue = message
        phase = permissionRequired ? .permission : .error
        if confirmationID != nil { onExpired?(); return }
        guard background, !sleeping else { return }
        guard !permissionRequired, recovery < 3 else { return }
        recovery += 1
        let generation = token
        watch = Task { [weak self] in
            try? await Task.sleep(nanoseconds: 1_000_000_000 << (self?.recovery ?? 1))
            guard let self, token == generation, !Task.isCancelled else { return }
            resume()
        }
    }

    func followUp() {
        guard inConversation, !sleeping else { resume(); return }
        followDeadline = nil
        start(.followUp)
    }

    func awaitConfirmation(_ id: UUID) {
        confirmationID = id
        start(.confirmation)
    }

    func endSession() {
        inConversation = false
        confirmationID = nil
        interrupt()
        resume()
    }

    func resume() {
        guard background && !sleeping && !busy && !speaking && mode == nil && testing == nil else { return }
        inConversation = false
        start(.wake)
    }

    func setWork(_ next: VoicePhase?) {
        busy = next != nil
        work = next ?? .processing
        if !speaking && phase != .error && phase != .permission {
            if let next { phase = next }
            else if mode == nil { phase = .off }
        }

    }

    func listen(request: Bool) {
        testing = nil
        inConversation = request
        start(request ? .command : .wake)
    }

    func beginPushToTalk() {
        testing = nil
        inConversation = true
        start(.pushToTalk)
    }

    func finishPushToTalk() {
        guard mode == .pushToTalk else { return }
        if let samples = activeTap?.flush() {
            recognize(samples, capture: .command)
        } else {
            stopMic()
            issue = "No speech captured. Hold slightly longer while speaking."
            resume()
        }
    }

    func test(_ type: Mode) {
        testResult = type == .meter
            ? "Speak for five seconds. No audio is saved."
            : "Say “Hey Mitra” or “Mitra” within 12 seconds. No action will run."
        start(type)
    }

    func endTest(_ message: String) {
        stopMic()
        testing = nil
        testResult = message
        resume()
    }

    #if MITRA_TESTS
    var fileInput: ((Mode) throws -> [Float]?)?
    #endif

    private func start(_ capture: Mode, retry: Bool = true) {
        guard !sleeping else { return }
        interrupt()
        hasSpeech = false
        decodingPartial = false
        partialAt = 0
        issue = ""
        refresh()
        let id = token
        mode = capture
        testing = (capture == .meter || capture == .probe) ? capture : nil

        #if MITRA_TESTS
        if let fileInput {
            do {
                phase = capture.phase
                if let samples = try fileInput(capture) { recognize(samples, capture: capture) }
            } catch { fail(error.localizedDescription) }
            return
        }
        #endif

        if permission == .notDetermined {
            mark("Requested microphone access")
            phase = .permission
            AVCaptureDevice.requestAccess(for: .audio) { _ in
                Task { @MainActor in
                    guard self.token == id else { return }
                    self.refresh()
                    if self.permission == .authorized { self.mark("Microphone authorized"); self.start(capture) }
                    else { self.denied() }
                }
            }
            return
        }
        guard permission == .authorized else { denied(); return }
        guard let input = InputDevice.current() else {
            fail("No microphone found. Connect a device and choose it in System Settings → Sound → Input.")
            return
        }

        phase = .starting
        let prepareWake = (capture == .wake || capture == .probe) && !wakeLoaded
        let prepareCommand = capture.request && !sttLoaded
        if prepareWake || prepareCommand {
            let loadStart = uptime()
            queue.async {
                let result = Result { try Transcript.prepare(wake: prepareWake) }
                let ms = Int((ProcessInfo.processInfo.systemUptime - loadStart) * 1000)
                DispatchQueue.main.async {
                    guard self.token == id else { return }
                    switch result {
                    case .failure(let error):
                        self.fail(error.localizedDescription)
                    case .success:
                        if prepareWake {
                            self.wakeLoaded = true
                            self.wakeModelLoadMs = ms
                        } else {
                            self.sttLoaded = true
                            self.sttModelLoadMs = ms
                        }
                        self.openInput(capture, input: input, id: id, retry: retry)
                    }
                }
            }
        } else {
            openInput(capture, input: input, id: id, retry: retry)
        }
    }

    private func denied() {
        fail("Microphone \(permissionLabel.lowercased()). Allow Mitra in System Settings → Privacy & Security → Microphone, then retry.", permissionRequired: true)
    }

    private func openInput(_ capture: Mode, input: InputDevice, id: UUID, retry: Bool) {
        let audio = AVAudioEngine()
        let node = audio.inputNode
        let fmt = node.outputFormat(forBus: 0)
        do {
            let maxSeconds = capture == .meter ? 0 : 20
            let tap = try InputTap(format: fmt, duration: maxSeconds, endpointMS: endpointMS, extendedMS: extendedMS)
            device = "\(input.name) · \(Int(fmt.sampleRate)) Hz"
            try tap.install(node) { event in
                DispatchQueue.main.async {
                    guard self.token == id, self.engine != nil else { return }
                    switch event {
                    case .failure(let error): self.fail(error.localizedDescription)
                    case .success(let (power, samples)):
                        self.lastFrame = self.uptime()
                        if !self.live {
                            self.live = true
                            self.phase = capture.phase
                            if self.liveCheck {
                                let route = input.name.lowercased()
                                let label = route.contains("earpods") ? "EarPods" : (route.contains("macbook") ? "MacBook" : "Other")
                                self.mark("Input " + label + " " + String(Int(fmt.sampleRate)) + " Hz")
                            }
                            if capture == .followUp && self.followDeadline == nil {
                                self.followDeadline = self.uptime() + Double(min(60, max(5, self.followUpSeconds)))
                            }
                        }
                        self.updateCaption(capture, id: id)
                        self.peak = max(self.peak, power)
                        self.level = min(power * 16, 1)
                        self.meter(self.level)
                        if let samples { self.recognize(samples, capture: capture) }
                    }
                }
            }
            activeTap = tap
            engine = audio
            peak = 0
            audio.prepare()
            try audio.start()
        } catch {
            fail("Couldn’t start \(input.name). \(error.localizedDescription) Check Sound → Input.")
            return
        }

        monitor(capture, input: input, id: id, retry: retry)
    }

    private func monitor(_ capture: Mode, input: InputDevice, id: UUID, retry: Bool) {
        let startTime = uptime()
        lastFrame = startTime
        watch = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(nanoseconds: 250_000_000)
                guard let self, self.token == id, let stream = self.engine else { return }
                let now = self.uptime(), elapsed = now - startTime
                let updated = AVCaptureDevice.authorizationStatus(for: .audio)
                if updated != self.permission { self.permission = updated }
                if self.permission != .authorized { self.denied(); return }
                let deviceChanged = InputDevice.current()?.id != input.id
                if elapsed > 10 && self.live { self.recovery = 0 }
                if deviceChanged || !stream.isRunning || now - self.lastFrame > 2.5 {
                    if capture == .confirmation { self.onExpired?(); return }
                    if retry || elapsed > 10 { self.start(capture, retry: false) }
                    else { self.fail("No audio frames from \(input.name). Check Sound → Input and retry.") }
                    return
                }
                if capture == .meter && elapsed >= 5 {
                    self.endTest(self.peak >= 0.0035 ? "Audio received from \(input.name)." : "Stream active but too quiet. Check the input volume and mute switch.")
                    return
                }
                if capture == .probe && elapsed >= 12 {
                    self.endTest("No wake phrase detected. Check input level or adjust the threshold.")
                    return
                }
                guard !self.hasSpeech else { continue }
                if capture == .followUp && !self.continuous, let deadline = self.followDeadline {
                    let seconds = max(0, Int(ceil(deadline - now)))
                    if self.remaining != seconds { self.remaining = seconds }
                    if now >= deadline { self.endSession(); return }
                }
                if capture == .confirmation && elapsed >= 12 { self.onExpired?(); return }
                if capture == .command && elapsed >= 8 {
                    self.endSession()
                    return
                }
            }
        }
    }

    private func updateCaption(_ capture: Mode, id: UUID) {
        guard let tap = activeTap, capture != .meter else { return }
        let status = tap.status
        guard status.active else { return }
        if !hasSpeech { speechStarted(); hasSpeech = true; remaining = nil }
        pauseFraction = status.pause
        if capture == .wake, !decodingPartial, status.count >= 40000,
           status.count - partialAt >= 21500 {
            partialAt = status.count
            decodingPartial = true
            let recent = Array(tap.snapshot().suffix(40000))
            let turn = utteranceID, cutoff = Float(threshold)
            queue.async {
                let hit = try? OfflineWakeDetector.probe(recent, threshold: cutoff)
                DispatchQueue.main.async {
                    guard self.token == id, self.utteranceID == turn, self.phase == .wake else { return }
                    self.decodingPartial = false
                    guard let hit, let tap = self.activeTap, tap.status.pause > 0.28, !self.isAcousticEcho(hit.text) else { return }
                    self.mark("Wake probe matched")
                    self.accept(.wake(hit), capture: .wake, rearmLiveEngine: false)
                }
            }
            return
        }
        guard capture.request, status.pause < 0.45, !decodingPartial,
              status.count - partialAt >= 14400 else { return }
        partialAt = status.count
        decodingPartial = true
        let audio = tap.snapshot(), turn = utteranceID
        queue.async {
            let caption = try? Transcript.decode(audio, wake: true, language: "en", vocabulary: "")
            DispatchQueue.main.async {
                guard self.token == id, self.utteranceID == turn, self.mode == capture else { return }
                self.decodingPartial = false
                self.partial = caption?.text ?? ""
            }
        }
    }

    private func recognize(_ samples: [Float], capture: Mode) {
        let isRequest = capture.request
        guard mode != nil, phase != .finalizing else { return }
        if !hasSpeech { speechStarted(); hasSpeech = true }
        mark("Speech finalized")
        phase = .finalizing
        partial = ""
        let keepLiveEngine = capture == .wake && engine != nil
        if keepLiveEngine {
            activeTap?.paused = true
            live = false
            level = 0
            watch?.cancel(); watch = nil
        } else {
            closeInput()
        }
        let id = token, lang = capture == .confirmation ? "en" : language, hint = capture == .confirmation ? "" : vocab, cutoff = Float(threshold)
        let decodeStart = uptime()
        queue.async {
            let decoded = Result { try Recognition.recognize(samples, request: isRequest, language: lang, vocabulary: hint, threshold: cutoff) }
            let ms = Int((ProcessInfo.processInfo.systemUptime - decodeStart) * 1000)
            let ready = speech_loaded(0) != 0
            DispatchQueue.main.async {
                guard id == self.token else { return }
                self.sttLoaded = ready
                if isRequest { self.lastSTTLatencyMs = ms } else { self.lastWakeLatencyMs = ms }
                switch decoded {
                case .failure(let error):
                    self.fail(error.localizedDescription)
                case .success(let event):
                    self.accept(event, capture: capture, rearmLiveEngine: keepLiveEngine)
                }
            }
        }
    }

    private func isAcousticEcho(_ text: String) -> Bool {
        let sinceSpeech = uptime() - lastSpeechEndedAt
        guard sinceSpeech >= 0, sinceSpeech < 2.8, !lastSpokenNormalized.isEmpty else { return false }
        let words = text.words
        guard !words.isEmpty else { return false }
        if ["continue", "next", "stop", "stop mitra", "no"].contains(words) { return false }
        if (" " + lastSpokenNormalized + " ").contains(" " + words + " ") || words.contains(lastSpokenNormalized) { return true }
        let spokenTokens = Set(lastSpokenNormalized.split(separator: " "))
        let heardTokens = Set(words.split(separator: " "))
        let overlap = spokenTokens.intersection(heardTokens).count
        return heardTokens.count >= 2 && Double(overlap) / Double(heardTokens.count) >= 0.75
    }

    private func accept(_ event: Recognition, capture: Mode, rearmLiveEngine: Bool) {
        let t = event.transcript
        let isRequest = capture.request
        if !isRequest {
            confidence = t.wakeScore
        }
        if capture == .probe {
            wakeTranscript = t.text
            switch event {
            case .wake, .command:
                endTest("Wake phrase recognized · \(Int(t.wakeScore * 100))% confidence (\(lastWakeLatencyMs ?? 0) ms)")
            default:
                endTest("No match. Heard “\(t.text)”. Try again or adjust the threshold.")
            }
            return
        }
        if liveCheck { mark("Decode score " + String(Int(t.score * 100)) + " wake " + String(Int(t.wakeScore * 100))) }
        if isAcousticEcho(t.text) {
            if capture == .confirmation { onExpired?(); return }
            if isRequest { start(capture); return }
            rearmOrResume(rearmLiveEngine: rearmLiveEngine)
            return
        }
        if liveCheck && capture == .wake {
            if case .ignored = event {
                wakeTestCaption = t.text.isEmpty ? "No clear words heard." : "Heard “" + String(t.text.prefix(55)) + "”"
            } else { wakeTestCaption = "" }
        }
        if case .stop = event {
            closeInput()
            onStop?()
            return
        }
        if busy && capture != .confirmation {
            phase = work
            rearmOrResume(rearmLiveEngine: rearmLiveEngine)
            return
        }
        switch event {
        case .ignored, .stop:
            rearmOrResume(rearmLiveEngine: rearmLiveEngine)
        case .wake:
            closeInput()
            wakeTranscript = t.text
            transcript = ""
            activate { [weak self] in self?.listen(request: true) }
        case .command:
            closeInput()
            if capture == .wake {
                wakeTranscript = t.text
                activate(greet: false) { [weak self] in self?.deliver(t) }
            } else {
                deliver(t)
            }
        }
    }

    private func rearmOrResume(rearmLiveEngine: Bool) {
        if rearmLiveEngine, background, !speaking, let tap = activeTap, let stream = engine, stream.isRunning {
            guard let input = InputDevice.current(), device.hasPrefix(input.name) else { start(.wake); return }
            cancelUtterance()
            hasSpeech = false
            decodingPartial = false
            partialAt = 0
            tap.resetGate()
            tap.paused = false
            live = true
            phase = .wake
            monitor(.wake, input: input, id: token, retry: true)
        } else {
            stopMic()
            resume()
        }
    }

    private func deliver(_ t: Transcript) {
        transcript = t.text
        result = "\(t.language) • \(Int(t.score * 100))% confidence"
        dispatchFinal(t, id: utteranceID)
    }

    private func activate(greet: Bool = true, then: @escaping () -> Void) {
        phase = .detected
        wakePulse = Date()
        inConversation = true
        onWake?()
        if greet {
            say(greetingProvider?() ?? "Cheppu, em kavali?", then: then)
        } else { then() }
    }

    func say(_ text: String, then: (() -> Void)? = nil) {
        interrupt()
        captionPages = Self.pages(for:text)
        captionPage = 0
        response = text
        playbackFailed = false
        guard spoken else {
            if let then { then() } else { resume() }
            return
        }
        let segments = SpeechPronunciation.segment(text)
        guard !segments.isEmpty else {
            if let then { then() } else { resume() }
            return
        }

        lastSpokenNormalized = segments.map(\.text).joined(separator: " ").words
        let hasTeluguScript = segments.contains { $0.isTeluguScript }
        let resolved = VoiceCatalog.resolvePreferredEnglish(selectedID: voiceID)

        if case .systemSay(let voiceName, _) = resolved, !hasTeluguScript {
            speakWithSystemEnhancedVoice(voiceName: voiceName, segments: segments, then: then)
            return
        }

        if case .avSpeech(let av) = resolved, !hasTeluguScript, let profile = VoiceCatalog.cachedSayVoices.first(where: {
            $0.rawName == av.name && $0.language == av.language
        }) {
            speakWithSystemEnhancedVoice(voiceName: profile.rawName, segments: segments, then: then)
            return
        }
        let chosenEnglish = VoiceCatalog.preferredEnglishVoice(selectedID: voiceID)
        let chosenTelugu = VoiceCatalog.preferredTeluguVoice()

        var utterances = [AVSpeechUtterance]()
        for seg in segments {
            let u = AVSpeechUtterance(string: seg.text)
            u.voice = seg.isTeluguScript ? (chosenTelugu ?? chosenEnglish) : chosenEnglish
            u.rate = Float(rate)
            u.pitchMultiplier = seg.isQuestion ? 1.03 : 1.0
            u.postUtteranceDelay = seg.pauseAfter
            #if MITRA_TESTS
            u.volume = 0
            #endif
            utterances.append(u)
        }

        phase = .speaking
        let speechID = UUID()
        activeSpeechID = speechID
        activeUtterances = utterances
        afterSpeech = then
        lastTTSStartMs = nil
        speechRequestedAt = uptime()
        speechStartMeasured = false


        for u in utterances {
            synth.speak(u)
        }

        let totalChars = segments.reduce(0) { $0 + $1.text.count }
        watch = Task {
            try? await Task.sleep(nanoseconds: UInt64(max(12, totalChars / 4 + 10)) * 1_000_000_000)
            if self.activeSpeechID == speechID && !self.activeUtterances.isEmpty {
                playbackFailed = true
                issue = "Speech timed out. Check the selected voice in Settings."
                synth.stopSpeaking(at: .immediate)
                if let last = activeUtterances.last {
                    finished(last, speechID: speechID, force: true)
                }
            }
        }
    }

    private func speakWithSystemEnhancedVoice(voiceName: String, segments: [SpeechSegment], then: (() -> Void)?) {
        let speechID = UUID()
        activeSpeechID = speechID
        afterSpeech = then
        phase = .speaking
        lastTTSStartMs = nil
        speechRequestedAt = uptime()
        speechStartMeasured = false

        let combined = segments.map { seg in
            seg.text + (seg.pauseAfter > 0.1 ? " [[slnc \(Int(seg.pauseAfter * 1000))]]" : "")
        }.joined(separator: " ")

        // Map slider rate (0.36...0.62, default 0.49) -> ~130...225 WPM (default ~175 WPM)
        let wpm = Int(130 + ((rate - 0.36) / 0.26) * 95)
        let tmp = FileManager.default.temporaryDirectory.appendingPathComponent("mitra_tts_\(speechID.uuidString).wav")
        sayTempFile = tmp

        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/bin/say")
        proc.arguments = ["-v", voiceName, "-r", String(wpm), "-o", tmp.path, "--file-format=WAVE", "--data-format=LEF32@22050", combined]
        proc.standardError = FileHandle.nullDevice
        proc.standardOutput = FileHandle.nullDevice
        sayProcess = proc
        watch = Task { [weak self] in
            try? await Task.sleep(nanoseconds: UInt64(max(12, combined.count / 4 + 10)) * 1_000_000_000)
            guard !Task.isCancelled, let self, activeSpeechID == speechID else { return }
            playbackFailed = true
            issue = "Speech timed out. Check the output device."
            if proc.isRunning { proc.terminate() }
            audioPlayer?.stop()
            finishSystemSay(speechID: speechID, tmp: tmp)
        }

        DispatchQueue.global(qos: .userInitiated).async {
            do {
                try proc.run()
                proc.waitUntilExit()
                DispatchQueue.main.async {
                    guard self.activeSpeechID == speechID else {
                        try? FileManager.default.removeItem(at: tmp)
                        return
                    }
                    self.sayProcess = nil
                    guard proc.terminationStatus == 0, FileManager.default.fileExists(atPath: tmp.path) else {
                        self.finishSystemSay(speechID: speechID, tmp: tmp)
                        return
                    }
                    do {
                        let player = try AVAudioPlayer(contentsOf: tmp)
                        player.delegate = self
                        player.isMeteringEnabled = true
                        #if MITRA_TESTS
                        player.volume = 0
                        #endif
                        self.audioPlayer = player
                        if player.play() {
                            self.lastTTSStartMs = max(1, Int((self.uptime() - self.speechRequestedAt) * 1000))
                            self.startMeteredSpeakingWaveform()
                            self.playbackStarted()
                        } else {
                            self.finishSystemSay(speechID: speechID, tmp: tmp)
                        }
                    } catch {
                        self.finishSystemSay(speechID: speechID, tmp: tmp)
                    }
                }
            } catch {
                DispatchQueue.main.async {
                    self.finishSystemSay(speechID: speechID, tmp: tmp)
                }
            }
        }
    }

    private func startMeteredSpeakingWaveform() {
        waveTask?.cancel()
        waveTask = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(nanoseconds: 55_000_000)
                guard let self, self.phase == .speaking, let player = self.audioPlayer, player.isPlaying else { return }
                if self.captionPages.count > 1 && player.duration > 0 {
                    let index = min(self.captionPages.count-1,Int(player.currentTime/player.duration*Double(self.captionPages.count)))
                    if self.captionPage != index { self.captionPage = index }
                }
                player.updateMeters()
                let power = player.averagePower(forChannel: 0)
                let normalized = max(0, min(1.0, (power + 45.0) / 45.0))
                self.speechLevel = normalized
                self.meter(normalized)
            }
        }
    }

    private func finishSystemSay(speechID: UUID, tmp: URL?) {
        guard activeSpeechID == speechID else { return }
        if let tmp { try? FileManager.default.removeItem(at: tmp) }
        if audioPlayer == nil || lastTTSStartMs == nil { playbackFailed = true; issue = "Local speech could not play. Check the selected voice and audio output." }
        watch?.cancel(); watch = nil
        sayTempFile = nil
        audioPlayer = nil
        sayProcess = nil
        let next = afterSpeech
        activeSpeechID = nil
        afterSpeech = nil
        waveTask?.cancel(); waveTask = nil
        speechLevel = 0
        stopBarge()
        mark(playbackFailed ? "TTS failed" : "TTS completed")
        lastSpeechEndedAt = uptime()
        let micToken = token
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.18) {
            guard self.token == micToken, self.activeSpeechID == nil, self.mode == nil else { return }
            self.phase = .off
            self.meterHistory = Array(repeating:0,count:18)
            if self.playbackFailed && self.confirmationID != nil { self.onExpired?(); return }
            if let next { next() } else { self.resume() }
        }
    }

    nonisolated func audioPlayerDidFinishPlaying(_ player: AVAudioPlayer, successfully flag: Bool) {
        Task { @MainActor in
            if player === self.audioPlayer, let id = self.activeSpeechID {
                if !flag { self.playbackFailed = true; self.issue = "Audio playback was interrupted." }
                self.finishSystemSay(speechID: id, tmp: self.sayTempFile)
            }
        }
    }

    private func stopBarge() {
        if let bargeEngine {
            bargeEngine.stop()
            bargeEngine.inputNode.removeTap(onBus: 0)
            self.bargeEngine = nil
            live = false
        }
    }

    private func playbackStarted() {
        mark("TTS started")
        #if !MITRA_TESTS
        // Isolated output only. The normal command detector never sees playback.
        guard inConversation, confirmationID == nil, !busy, let id = activeSpeechID,
              permission == .authorized, let output = InputDevice.current(output: true),
              output.name.lowercased().matches("earpods|airpods|headphones|headset") else { return }
        let stream = AVAudioEngine()
        let node = stream.inputNode
        do {
            let tap = try InputTap(format: node.outputFormat(forBus: 0), duration: 5, endpointMS: 700)
            try tap.install(node) { [weak self, weak tap] event in
                DispatchQueue.main.async {
                    guard let self, let tap, self.activeSpeechID == id, self.bargeEngine != nil else { return }
                    guard case .success(let (_, samples)) = event else { self.stopBarge(); return }
                    if !self.live { self.live = true }
                    guard let samples else { return }
                    self.queue.async {
                        let decoded = try? Transcript.decode(samples, wake: true, language: "en", vocabulary: "")
                        DispatchQueue.main.async {
                            guard self.activeSpeechID == id, self.bargeEngine != nil else { return }
                            defer { tap.resetGate() }
                            guard let t = decoded, t.score >= 0.82, InputDevice.current(output: true) == output,
                                  !self.lastSpokenNormalized.contains(t.text.words) else { return }
                            if t.isStop || t.text.words == "stop" { self.onStop?(); return }
                            guard t.addressed, !t.isWake, t.wakeScore >= 0.90 else { return }
                            self.interrupt()
                            self.speechStarted()
                            self.mark("Speech finalized")
                            self.activate(greet: false) { self.deliver(t) }
                        }
                    }
                }
            }
            bargeEngine = stream
            try stream.start()
        } catch { stopBarge(); mark("Interruption input unavailable") }
        #endif
    }

    private func finished(_ u: AVSpeechUtterance, speechID: UUID? = nil, force: Bool = false) {
        let currentID = speechID ?? activeSpeechID
        guard let currentID, currentID == activeSpeechID, activeUtterances.contains(where: { $0 === u }) else { return }
        if force {
            playbackFailed = true
            activeUtterances.removeAll()
        } else {
            activeUtterances.removeAll { $0 === u }
        }
        guard activeUtterances.isEmpty else { return }
        let next = afterSpeech
        activeSpeechID = nil
        afterSpeech = nil
        watch?.cancel(); watch = nil
        waveTask?.cancel(); waveTask = nil
        speechLevel = 0
        stopBarge()
        mark(playbackFailed ? "TTS failed" : "TTS completed")
        lastSpeechEndedAt = uptime()
        let micToken = token
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.18) {
            guard self.token == micToken, self.activeSpeechID == nil, self.mode == nil else { return }
            self.phase = .off
            self.meterHistory = Array(repeating:0,count:18)
            if self.playbackFailed && self.confirmationID != nil { self.onExpired?(); return }
            if let next { next() } else { self.resume() }
        }
    }

    nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didStart utterance: AVSpeechUtterance) {
        Task { @MainActor in
            guard self.activeUtterances.contains(where: { $0 === utterance }) else { return }
            if self.response.count > 96 { self.captionPages = [utterance.speechString]; self.captionPage = 0 }
            if !self.speechStartMeasured {
                self.playbackStarted()
                self.speechStartMeasured = true
                self.lastTTSStartMs = max(1, Int((self.uptime() - self.speechRequestedAt) * 1000))
            }
        }
    }

    nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didFinish utterance: AVSpeechUtterance) {
        Task { @MainActor in self.finished(utterance) }
    }

    nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didCancel utterance: AVSpeechUtterance) {
        Task { @MainActor in self.finished(utterance, force: true) }
    }
}
