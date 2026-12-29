import SwiftUI
import AppKit

enum Page: String, CaseIterable, Identifiable {
    case home = "Home"
    case assistant = "Assistant"
    case workspace = "Workspace"
    case automation = "Automation"
    case memory = "Memory"
    case learning = "Learning"
    case settings = "Settings"

    var id: Self { self }
    var icon: String {
        switch self {
        case .home: return "scope"
        case .assistant: return "bubble.left.and.bubble.right"
        case .workspace: return "folder"
        case .automation: return "bolt"
        case .memory: return "brain"
        case .learning: return "graduationcap"
        case .settings: return "gearshape"
        }
    }
}

struct Turn: Identifiable {
    let id = UUID()
    let author: String
    let text: String
    let timestamp = Date()
    var badge: String? = nil
}

struct Review: Identifiable {
    let id = UUID()
    let title: String
    let detail: String
    var reminder = false
    var whatsAppRecipient: String?
    var whatsAppMessage: String?
    var approveLabel = "Approve once"
}

@MainActor final class Assistant: ObservableObject {
    @Published var page: Page = .home
    @Published var draft = ""
    @Published var turns = [Turn]()
    @Published var timeline = [String]()
    @Published var currentStage: PipelineStage?
    @Published var notes = [Note]()
    @Published var savedProjects = [SavedProject]()
    @Published var savedAliases = [CommandAlias]()
    @Published var learningRecords = [LearningProgress]()
    @Published var audit = [Note]()
    @Published var files = [URL]()
    @Published var selected: URL?
    @Published var running = false
    @Published var paused = false
    @Published var review: Review?
    @Published var warning: String?
    @Published var reminderTitle = ""
    @Published var reminderDate = Date()
    @Published var restore: Revision?
    @Published var undo = [FileChange]()
    @Published var compact = false
    @Published var immersiveFullScreen = false
    @Published var cameraPreset: MitraCameraPreset = .orbit
    @Published var showVoiceDetails = CommandLine.arguments.contains("--voice-diagnostics")
    @Published var showLeftRail = false
    @Published var showTelemetryPanel = false
    @Published var showNavRail = true
    @Published var activePlan: TaskPlan?
    @Published var activeStepIndex = 0
    @Published var activeMissionQuery = ""
    @Published var lastVerifiedEvent = ""
    @Published var outcomeTime: Date?
    var progressFraction: Float {
        guard running, let plan = activePlan, !plan.steps.isEmpty else { return 0 }
        return Float(timeline.filter { $0.hasPrefix("Verified ·") }.count) / Float(plan.steps.count)
    }
    @Published var lastRunFailed = false

    @AppStorage("mode") var mode = "Automatic" { willSet { objectWillChange.send() } }
    @AppStorage("language") var language = "Match me" { willSet { objectWillChange.send() } }
    @AppStorage("project") var project = "" { willSet { objectWillChange.send() } }
    @AppStorage("directApps") var directApps = UserDefaults.standard.object(forKey: "autoOpen") as? Bool ?? true { willSet { objectWillChange.send() } }
    @AppStorage("autoOpen") var autoOpen = false { willSet { objectWillChange.send() } }
    @AppStorage("useNotes") var useNotes = true { willSet { objectWillChange.send() } }

    let voice = Voice()
    let context = ContextEngine()
    let personality = PersonalityEngine()
    var whatsAppAutomator: WhatsAppAutomating = AXWhatsAppAutomator()
    var openAppRunner: @MainActor (OpenApplication.Target) async throws -> String = { try await OpenApplication.run($0) }
    var reopen: (() -> Void)?
    var store: Store?

    var root: URL? { project.isEmpty ? nil : URL(fileURLWithPath: project, isDirectory: true) }

    private var task: Task<Void, Never>?
    private var decision: CheckedContinuation<Bool, Never>?
    private var runID = UUID()
    private var preparedWhatsApp: WhatsAppPreparedResult?

    init(directory: URL = Store.directory) {
        do {
            store = try Store(directory)
            loadPersistedPreferences()
            refresh()
            context.load(from: store)
        } catch {
            warning = error.localizedDescription
        }
        voice.greetingProvider = { [weak self] in
            guard let self else { return "Cheppu, em kavali?" }
            let lang = self.language == "Match me" ? "Telugu + English" : self.language
            return self.personality.wakeGreeting(mode: self.mode, language: lang)
        }
        voice.onFinal = { [weak self] event in self?.consume(event) }
        voice.onWake = { [weak self] in self?.clarifying = false }
        voice.onStop = { [weak self] in self?.stop() }
        voice.onExpired = { [weak self] in
            guard let self else { return }
            if self.review != nil { self.approve(false) }
            else { self.pendingQuery = nil; self.voice.endSession() }
        }
        #if !MITRA_TESTS
        if voice.liveCheck {
            if !CommandLine.arguments.contains("--onboarding") { voice.enable(persist: false) }
            Task { [weak self] in
                try? await Task.sleep(nanoseconds: 300_000_000_000)
                self?.voice.mute(persist: false)
            }
        }
        else if voice.autoWakeOnLaunch && voice.permission == .authorized { voice.enable() }
        #endif
    }

    private var clarifying = false
    private var pendingQuery: (UUID, String)?
    private func consume(_ event: FinalUtterance) {
        let t = event.transcript
        let words = t.text.words
        if let prompt = event.confirmation {
            let approved = !t.needsReview && ["yes", "avunu", "అవును"].contains(words)
            if let review, prompt == review.id, review.whatsAppMessage != nil {
                answer(approved ? "Yes" : "Not approved", author: "You", badge: "VOICE")
                approve(approved)
            } else if let pendingQuery, prompt == pendingQuery.0 {
                self.pendingQuery = nil
                voice.confirmationID = nil
                if approved { send(pendingQuery.1, voiceID: event.id) }
                else { voice.endSession() }
            }
            return
        }
        guard !running, review == nil else { return }
        let intents = context.chatFollowUp(IntentEngine.normalize(t.text)) ?? IntentEngine.parse(t.text, store: store, activeTopic: context.activeLessonTopic)
        if intents == [.stop] || ["no", "vaddu", "vaddhu"].contains(words) { stop(); return }
        let safe = intents.allSatisfy { intent in
            switch intent {
            case .teach, .howAreYou, .help, .wakeGreeting: return true
            case .openApp(let app): return OpenApplication.known[app] != nil
            default: return false
            }
        }
        let studyOnly = intents.count == 1 && intents.allSatisfy {
            if case .teach = $0 { return true }
            return false
        }
        let permittedTest = intents.allSatisfy {
            switch $0 {
            case .teach, .howAreYou, .help, .wakeGreeting, .unsupported: return true
            case .openApp("Safari"), .openApp("WhatsApp"): return !CommandLine.arguments.contains("--study-check")
            default: return false
            }
        }
        guard !words.isEmpty, (!t.needsReview || (safe && t.score >= 0.62) || (studyOnly && t.studyCorroborated)),
              !voice.liveCheck || permittedTest else {
            if clarifying {
                clarifying = false
                let message = "I couldn’t confirm that. Try “Hey Mitra, explain Java” or type a request."
                voice.mark("Unclear input ignored")
                answer(message,author:"Notice")
                voice.say(message) { [weak self] in self?.voice.endSession() }
                return
            }
            clarifying = true
            voice.mark("Clarification")
            let request = voice.liveCheck && !permittedTest ? "This test is for conversation only. Try asking for a lesson." : "I didn’t catch that. Could you say it again?"
            voice.say(request) { [weak self] in self?.voice.listen(request: true) }
            return
        }
        clarifying = false
        if voice.review {
            guard voice.spoken else {
                warning = "Enable spoken replies for voice review or turn off review in Settings."
                voice.endSession()
                return
            }
            pendingQuery = (event.id, t.text)
            voice.confirmationID = event.id
            voice.say("I heard \(t.text.prefix(120)). Is that right?") { [weak self] in self?.voice.awaitConfirmation(event.id) }
        } else {
            send(t.text, voiceID: event.id)
        }
    }

    private func loadPersistedPreferences() {
        guard let prefs = try? store?.allPreferences() else { return }
        if let v = prefs["preferred_voice"], !v.isEmpty { voice.voiceID = v }
        if let l = prefs["preferred_language"], !l.isEmpty { language = l }
        if let m = prefs["personality_mode"], !m.isEmpty { mode = m }
        if let r = prefs["speaking_rate"], let d = Double(r) { voice.rate = d }
        if let p = prefs["active_project"], !p.isEmpty, Store.resolveSafeDirectory(p) != nil { project = p }
    }

    func persistPreference(_ key: String, _ value: String) {
        try? store?.setPreference(key: key, value: value)
    }

    func show() {
        if !NSApp.windows.contains(where: { $0.title == "Mitra" && $0.isVisible }) { reopen?() }
        NSApp.activate(ignoringOtherApps: true)
        NSApp.windows.first(where: { $0.identifier?.rawValue.contains("main") == true || $0.title == "Mitra" })?.makeKeyAndOrderFront(nil)
    }

    func refresh() {
        do {
            notes = try store?.notes() ?? []
            savedProjects = try store?.projects() ?? []
            savedAliases = try store?.aliases() ?? []
            learningRecords = try store?.learningProgress() ?? []
            audit = try store?.history() ?? []
        } catch {
            warning = error.localizedDescription
        }
    }

    func update(_ block: (Store) throws -> Void) {
        guard let store else { warning = "Memory unavailable"; return }
        do { try block(store); refresh() }
        catch { warning = error.localizedDescription }
    }

    func record(_ text: String) {
        timeline.append(text)
        update { try $0.audit(text) }
    }

    func answer(_ text: String, author: String = "Mitra Core", badge: String? = nil) {
        turns.append(Turn(author: author, text: text, badge: badge))
    }

    func clear() {
        voice.endSession()
        turns.removeAll()
        draft = ""
        voice.result = ""
        voice.clearTranscript()
        timeline = []
        currentStage = nil
        activePlan = nil
        activeStepIndex = 0
        activeMissionQuery = ""
        lastVerifiedEvent = ""
        outcomeTime = nil
        lastRunFailed = false
        preparedWhatsApp = nil
        context.clearSession()
    }

    func choose() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.message = "Remember this project and list its source files locally."
        if panel.runModal() == .OK, let path = panel.url?.resolvingSymlinksInPath().path {
            guard path.hasPrefix(NSHomeDirectory() + "/") && path.split(separator: "/").count >= 4 else {
                warning = "Choose a project inside a folder in your home directory."
                return
            }
            project = path
            selected = nil
            persistPreference("active_project", path)
            reload()
        }
    }

    func reload() {
        guard let root else { files = []; return }
        Task {
            let list = await Task.detached { Workspace.files(root) }.value
            if root == self.root { files = list }
        }
    }

    func approve(_ result: Bool) {
        guard review != nil || decision != nil else { return }
        voice.confirmationID = nil
        voice.interrupt()
        review = nil
        context.pendingConfirmation = nil
        decision?.resume(returning: result)
        decision = nil
    }

    func ask(
        _ title: String,
        _ detail: String,
        reminder: Bool = false,
        whatsAppRecipient: String? = nil,
        whatsAppMessage: String? = nil,
        approveLabel: String = "Approve once",
        spokenPrompt: String? = nil
    ) async throws {
        try Task.checkCancellation()
        if !voice.inConversation || spokenPrompt == nil { show() }
        context.pendingConfirmation = whatsAppRecipient != nil && whatsAppMessage != nil
            ? PendingConfirmation(kind: .whatsAppSend(contact: whatsAppRecipient!, message: whatsAppMessage!), summary: detail)
            : PendingConfirmation(kind: .genericStep(title: title), summary: detail)

        let accepted = await withCheckedContinuation { continuation in
            decision = continuation
            review = Review(
                title: title,
                detail: detail,
                reminder: reminder,
                whatsAppRecipient: whatsAppRecipient,
                whatsAppMessage: whatsAppMessage,
                approveLabel: approveLabel
            )
            voice.phase = .awaitingConfirmation
            if let prompt = spokenPrompt, let id = review?.id, voice.spoken {
                let canAnswer = voice.inConversation
                voice.confirmationID = canAnswer ? id : nil
                voice.say(prompt) { [weak self] in
                    guard let self, self.review?.id == id else { return }
                    if canAnswer { self.voice.awaitConfirmation(id) }
                    else { self.voice.phase = .awaitingConfirmation }
                }
            } else { show() }
        }
        try Task.checkCancellation()
        guard accepted else { throw Problem("Declined. This step did not run.") }
    }

    func stop() {
        runID = UUID()
        task?.cancel()
        approve(false)
        paused = false
        preparedWhatsApp = nil
        if running {
            record("Stopped")
            answer("Stopped. Completed steps remain in the timeline.", author: "Notice")
        }
        running = false
        currentStage = nil
        voice.setWork(nil)
        pendingQuery = nil
        voice.endSession()
    }

    func manual() {
        if running { stop() }
        if pendingQuery != nil { pendingQuery = nil; voice.endSession(); return }
        if voice.command { voice.endSession() }
        else { show(); voice.listen(request: true) }
    }

    func send(_ input: String? = nil, voiceID: UUID? = nil) {
        let query = (input ?? draft).clean
        guard !query.isEmpty else { return }

        // If a review sheet is currently open and user types Yes/No
        if review != nil {
            let confirmIntents = IntentEngine.parse(query, awaitingConfirmation: true)
            if confirmIntents == [.affirm] {
                draft = ""
                answer(query, author: "You")
                approve(true)
                return
            } else if confirmIntents == [.deny] {
                draft = ""
                answer(query, author: "You")
                approve(false)
                return
            }
        }

        let normalized = IntentEngine.normalize(query, store: store)
        let intents = context.chatFollowUp(normalized) ?? IntentEngine.parse(
            query,
            store: store,
            awaitingConfirmation: review != nil,
            activeTopic: context.activeLessonTopic
        )
        if intents == [.stop] { stop(); return }
        guard !running else { return }

        voice.interrupt()
        voice.setWork(.processing)
        pendingQuery = nil
        voice.confirmationID = nil
        voice.inConversation = voiceID != nil
        if voiceID == nil { draft = "" }
        if voice.liveCheck {
            for intent in intents {
                switch intent {
                case .openApp(let name): voice.mark("Open " + name)
                case .teach(_, .next): voice.mark("Lesson continued")
                case .teach: voice.mark("Lesson requested")
                default: voice.mark("Other intent")
                }
            }
        }
        timeline = []
        running = true
        paused = false
        preparedWhatsApp = nil
        lastRunFailed = false
        outcomeTime = nil
        lastVerifiedEvent = ""

        let id = UUID()
        runID = id
        let isSensitiveSave = intents.contains { if case .saveMemory = $0 { return true }; return false }
        activeMissionQuery = isSensitiveSave ? "Remember preference" : query
        answer(isSensitiveSave ? "Remember a preference" : query, author: "You", badge: voiceID == nil ? "TEXT" : "VOICE")

        let replyLanguage = personality.resolvedLanguage(configured: language, input: normalized)

        task = Task { [self] in
            guard runID == id, !Task.isCancelled else { return }
            let start = Date()
            var lastSpokenOverride: String?
            var lastExecutedStep: PlannedStep?
            var hadError = false

            do {
                currentStage = .textNormalization
                currentStage = .intentClassification
                currentStage = .contextResolution
                currentStage = .taskPlanning
                let plan = TaskPlanner.buildPlan(
                    query: query,
                    intents: intents,
                    context: context,
                    projectRoot: root,
                    store: store
                )
                activePlan = plan
                activeStepIndex = 0

                for (idx, step) in plan.steps.enumerated() {
                    try await checkpoint()
                    activeStepIndex = idx
                    lastExecutedStep = step
                    currentStage = .securityVerification
                    voice.setWork(.executing)
                    record("Started · " + step.title)

                    currentStage = .nativeExecution
                    let spokenMsg = try await execute(step, query: query, replyLanguage: replyLanguage)
                    if let spokenMsg { lastSpokenOverride = spokenMsg }
                    try Task.checkCancellation()

                    currentStage = .resultVerification
                    record("Verified · " + step.title)
                }
            } catch {
                guard runID == id else { return }
                hadError = true
                lastRunFailed = true
                voice.automationError = error.localizedDescription
                record("Stopped at step")
                context.recordExecution(intent: query, target: lastExecutedStep?.title ?? "", status: "error", detail: error.localizedDescription, store: store)
                answer(error.localizedDescription, author: "Notice", badge: "ERROR")
                lastSpokenOverride = error.localizedDescription
            }

            guard runID == id else { return }
            currentStage = .voiceResponse
            timeline.append(String(format: "%.2f s", Date().timeIntervalSince(start)))
            if !hadError, let latestTurn = turns.last(where: { $0.author != "You" }) {
                lastVerifiedEvent = String(latestTurn.text.prefix(120))
            }
            running = false
            currentStage = nil
            voice.setWork(nil)

            outcomeTime = Date()
            voice.mark(hadError ? "Execution failed" : "Execution completed")
            let summary = personality.spokenSummary(lastSpokenOverride ?? "Done.", failed: hadError, language: replyLanguage)
            voice.say(summary) { [weak self] in
                guard let self, self.runID == id else { return }
                if voiceID != nil { self.voice.followUp() }
                else { self.voice.resume() }
            }
        }
    }

    func checkpoint() async throws {
        try Task.checkCancellation()
        while paused { try await Task.sleep(nanoseconds: 100_000_000) }
    }

    private func execute(_ step: PlannedStep, query: String, replyLanguage: String) async throws -> String? {
        switch step.action {
        case .stop:
            stop()
            return nil

        case .refuse(let reason):
            throw Problem(reason)

        case .respond(let msg):
            answer(msg)
            return msg

        case .wakeGreeting:
            let msg = personality.wakeGreeting(mode: mode, language: replyLanguage)
            answer(msg)
            return msg

        case .howAreYou:
            let msg = personality.statusReply(mode: mode, language: replyLanguage)
            answer(msg)
            return msg

        case .help:
            let msg = personality.capabilitiesSummary(language: replyLanguage)
            answer(msg)
            return replyLanguage == "Telugu + English"
                ? "Supported local commands list screen meeda chupisthunna."
                : "I listed supported Mitra Core local commands."

        case .diagnostics:
            let perms = PermissionEngine.snapshot().summary
            let voiceInfo = VoiceCatalog.capabilityReport(selectedID: voice.voiceID)
            let report = "\(Hardware.report)\n\n\(perms)\nVoice: \(voiceInfo)\nOptional Neural TTS: \(OptionalNeuralTTS.statusDescription)"
            answer(report, author: "Diagnostics")
            return "Permissions and system diagnostics are ready."

        case .openYouTube:
            let safari = try OpenApplication.resolve("Safari")
            if !directApps { try await ask("Open YouTube in Safari?", "https://www.youtube.com/") }
            let opened = try await NSWorkspace.shared.open([URL(string: "https://www.youtube.com/")!],
                withApplicationAt: safari.url, configuration: NSWorkspace.OpenConfiguration())
            guard opened.bundleIdentifier == "com.apple.Safari", !opened.isTerminated else {
                throw Problem("Safari did not accept the YouTube link.")
            }
            context.lastOpenedApp = "Safari"
            answer("Safari accepted the YouTube link. Page loading requires internet.", author: "Result")
            return replyLanguage == "Telugu + English" ? "Safari lo YouTube open chesanu. Inkem kavali?" : "Opened YouTube in Safari."

        case .openApp(let name):
            let app = try OpenApplication.resolve(name)
            if PermissionEngine.needsUserApproval(step: step, directApps: directApps, autoOpen: autoOpen, standardApp: app.standard) {
                try await ask("Open \(app.name)?", app.url.path)
            }
            let receipt = try await openAppRunner(app)
            try Task.checkCancellation()
            context.lastContact = nil
            context.lastOpenedApp = app.name
            context.recordExecution(intent: "openApp", target: app.name, status: "ok", detail: receipt, store: store)
            answer(receipt, author: "Result")
            return personality.appOpening(app: app.name, mode: mode, language: replyLanguage, completed: true)

        case .closeApp(let name):
            guard let targetName = name, !targetName.clean.isEmpty else {
                throw Problem("Which application should I close?")
            }
            try await ask("Close \(targetName)?", "Close the running \(targetName) application cleanly.")
            let receipt = try await OpenApplication.close(targetName)
            context.recordExecution(intent: "closeApp", target: targetName, status: "ok", detail: receipt, store: store)
            answer(receipt, author: "Result")
            return replyLanguage == "Telugu + English" ? "\(targetName) close chesanu." : "Closed \(targetName)."

        case .switchWindow(let name):
            let receipt = try await AccessibilityControl.switchWindow(appName: name)
            context.recordExecution(intent: "switchWindow", target: name ?? "active", status: "ok", detail: receipt, store: store)
            answer(receipt, author: "Result")
            return receipt

        case .openFolder(let target):
            let url = try Desktop.resolveFolder(target)
            if PermissionEngine.needsUserApproval(step: step, directApps: directApps, autoOpen: autoOpen) {
                try await ask("Open folder in Finder?", url.path)
            }
            let receipt = try Desktop.folder(url)
            context.lastFolder = url
            context.recordExecution(intent: "openFolder", target: url.lastPathComponent, status: "ok", detail: receipt, store: store)
            answer(receipt, author: "Result")
            return personality.folderOpened(label: url.lastPathComponent, language: replyLanguage)

        case .searchFiles(let searchQuery, let folderHint):
            var searchRoots = [URL]()
            if let folderHint, let specific = try? Desktop.resolveFolder(folderHint) {
                searchRoots = [specific]
            } else {
                if let root { searchRoots.append(root) }
                searchRoots.append(contentsOf: [Desktop.downloads, Desktop.documents, Desktop.desktop])
            }
            let matches = Desktop.searchFiles(query: searchQuery, in: searchRoots)
            if matches.isEmpty {
                let msg = "No matching files found for '\(searchQuery)' in \(searchRoots.map(\.lastPathComponent).joined(separator: ", "))."
                answer(msg, author: "Result")
                return msg
            }
            let list = matches.prefix(15).map(\.path).joined(separator: "\n")
            context.recordExecution(intent: "searchFiles", target: searchQuery, status: "ok", detail: "Found \(matches.count) matches", store: store)
            answer("Found \(matches.count) match(es):\n\(list)", author: "Result")
            return "Found \(matches.count) matching file\(matches.count == 1 ? "" : "s") for \(searchQuery)."

        case .readFile(let targetName):
            guard let root else { throw Problem("Choose a project in Workspace first.") }
            let targetFile: URL
            if let targetName, let hit = files.first(where: { $0.lastPathComponent.lowercased() == targetName.lowercased() }) {
                targetFile = hit
            } else if let selected {
                targetFile = selected
            } else {
                throw Problem("Paste the code or select a file in Workspace first.")
            }
            try await ask("Inspect \(targetFile.lastPathComponent)?", "Read up to 3,600 characters from \(targetFile.path). Choose a file without credentials.")
            let content = String(try Workspace.read(targetFile, root).prefix(3600))
            context.lastResult = content
            context.recordExecution(intent: "readFile", target: targetFile.lastPathComponent, status: "ok", detail: "Read \(content.count) chars", store: store)
            var output = "Read \(targetFile.lastPathComponent) (\(content.count) characters):\n\n\(content)"
            if ["py", "swift", "js"].contains(targetFile.pathExtension.lowercased()),
               let checker = try? Check(root: root, file: targetFile) {
                do {
                    let checkResult = try await checker.run()
                    output += "\n\nSyntax check: \(checkResult)"
                } catch {
                    output += "\n\nSyntax diagnostic:\n\(error.localizedDescription)"
                    context.lastError = error.localizedDescription
                }
            }
            answer(output, author: "Result")
            return "Read \(targetFile.lastPathComponent)."

        case .createDocument(let name, let content, let folderHint):
            let folder: URL
            if folderHint == "project", let root { folder = root }
            else { folder = Desktop.documents }
            let docName = name ?? "Mitra Note \(Int(Date().timeIntervalSince1970)).txt"
            let docContent = content ?? "Created by MITRA Core on \(Date().formatted()).\n"
            try await ask("Create document?", "Folder: \(folder.path)\nFile: \(docName)\n\nNo existing file will be overwritten.")
            let created = try Desktop.createDocument(name: docName, content: docContent, in: folder)
            if folder == root { reload() }
            context.recordExecution(intent: "createDocument", target: created.lastPathComponent, status: "ok", detail: created.path, store: store)
            answer("Created and verified \(created.path)", author: "Result")
            return "Created \(created.lastPathComponent)."

        case .organizeFolder(let target):
            let folder = try Desktop.resolveFolder(target)
            try await ask("Inspect \(folder.lastPathComponent)?", "List regular files in \(folder.path) and prepare a move preview.")
            let changes = try Workspace.propose(folder)
            guard !changes.isEmpty else {
                answer("No matching files to organize in \(folder.lastPathComponent).", author: "Result")
                return "No matching files to organize."
            }
            try await ask("Move \(changes.count) files?", changes.map { $0.source.lastPathComponent + " → " + $0.target.deletingLastPathComponent().lastPathComponent }.joined(separator: "\n"))
            for change in changes {
                try await checkpoint()
                undo.append(try change.apply())
                record("Moved file \(undo.count)")
                await Task.yield()
            }
            let msg = "Moved \(changes.count) files. Undo is available in Workspace."
            answer(msg, author: "Result")
            return msg

        case .undoMoves:
            guard !undo.isEmpty else { throw Problem("Nothing to undo in this session.") }
            try await ask("Undo moves?", undo.map { $0.source.lastPathComponent }.joined(separator: "\n"))
            while let change = undo.last {
                try await checkpoint()
                _ = try change.apply()
                undo.removeLast()
                await Task.yield()
            }
            let msg = "Restored files. Empty category folders were kept."
            answer(msg, author: "Result")
            return msg

        case .undoCodeEdit:
            guard let edit = restore else { throw Problem("No previous edit available.") }
            try await ask("Restore \(edit.file.lastPathComponent)?", edit.file.path + "\n" + edit.summary)
            _ = try edit.apply()
            restore = nil
            reload()
            let msg = "Verified restored file contents."
            answer(msg, author: "Result")
            return msg

        case .runProjectCommand(let cmdHint):
            guard let root else { throw Problem("Choose a project in Workspace first.") }
            let check = try Check(root: root, file: selected, commandHint: cmdHint)
            var description = root.path + "\n" + check.label
            if check.executable.hasSuffix("npm") {
                description += "\nThis executes project code. Approve only trusted dependencies. Network and project writes are restricted.\n" + String(try Workspace.read(root.appendingPathComponent("package.json"), root).prefix(3000))
            }
            try await ask("Run this check?", description)
            do {
                let result = try await check.run()
                context.recordExecution(intent: "runProjectCommand", target: root.lastPathComponent, status: "ok", detail: result, store: store)
                answer(result, author: "Result")
                return result.hasPrefix("Exit 0") ? "Check finished with exit code zero." : "Check completed."
            } catch {
                context.recordExecution(intent: "runProjectCommand", target: root.lastPathComponent, status: "error", detail: error.localizedDescription, store: store)
                throw error
            }

        case .navigateMenu(let app, let path):
            let desc = path.isEmpty ? "Inspect menu bar of \(app ?? "active app")" : "Trigger menu '\(path.joined(separator: " > "))' in \(app ?? "active app")"
            try await ask("Menu bar action", desc)
            let result = try AccessibilityControl.navigateMenu(appName: app, path: path)
            context.recordExecution(intent: "navigateMenu", target: app ?? "active", status: "ok", detail: result, store: store)
            answer(result, author: "Result")
            return result

        case .whatsAppOpenAndPrepare(let contact, let message):
            let prepared = try await whatsAppAutomator.locateAndPrepare(contact: contact, message: message)
            preparedWhatsApp = prepared
            context.lastContact = prepared.verifiedContactName
            if let message, !message.isEmpty {
                answer("Prepared WhatsApp chat for \(prepared.verifiedContactName) with draft: \"\(message)\". Waiting for your confirmation before sending.", author: "Result")
                return nil
            } else {
                let msg = "Opened verified WhatsApp chat with \(prepared.verifiedContactName)."
                answer(msg, author: "Result")
                return msg
            }

        case .whatsAppSendApproved(let contact, let message):
            guard let draftToSend = preparedWhatsApp, draftToSend.chatOpened, draftToSend.messagePrepared,
                  draftToSend.contactQuery == contact, draftToSend.messageText == message,
                  !draftToSend.verifiedContactName.clean.isEmpty else { throw Problem("WhatsApp draft could not be verified.") }
            let verifiedName = draftToSend.verifiedContactName
            let previewDetail = """
            Application: WhatsApp (net.whatsapp.WhatsApp)
            Verified Recipient: \(verifiedName)
            Exact Message: "\(message)"

            MITRA will only send this message after your explicit confirmation.
            """
            let spokenAsk = personality.whatsAppPrompt(contact: verifiedName, message: message, language: replyLanguage)
            try await ask(
                "Confirm WhatsApp message?",
                previewDetail,
                whatsAppRecipient: verifiedName,
                whatsAppMessage: message,
                approveLabel: "Approve & Send",
                spokenPrompt: spokenAsk
            )
            voice.setWork(.executing)
            let sendResult = try await whatsAppAutomator.sendPrepared(draftToSend)
            guard sendResult.verifiedSent else {
                throw Problem(sendResult.detail)
            }
            context.recordExecution(intent: "whatsAppSend", target: verifiedName, status: "ok", detail: sendResult.detail, store: store)
            answer(sendResult.detail, author: "Result")
            return personality.whatsAppSent(contact: verifiedName, language: replyLanguage)

        case .clarifyWhatsApp:
            let msg = replyLanguage == "Telugu + English"
                ? "Evariki message send cheyyali, mariyu exact message text emi pettali? Example: 'Sundari ki hi message pettu'."
                : "Please specify both the recipient name and exact message text (for example: 'Open WhatsApp and open Sundari chat and send hi')."
            answer(msg)
            return msg

        case .reminder(let title, let whenText):
            let parsed = Desktop.parseReminder(whenText, explicitTitle: title)
            reminderTitle = parsed.title
            reminderDate = parsed.date
            try await ask(
                "Schedule in Reminders",
                "Check the title and time. Your default list may sync through your account. Requires Reminders access.",
                reminder: true
            )
            let receipt = try await Desktop.remind(reminderTitle, reminderDate)
            context.recordExecution(intent: "reminder", target: reminderTitle, status: "ok", detail: receipt, store: store)
            answer(receipt, author: "Result")
            return receipt

        case .readScreen:
            try await ask(
                "Read screen text",
                "Hide private information first. Capture the main display once for local OCR? macOS may request Screen Recording. No image is saved."
            )
            let text = try await Screen.read()
            try Task.checkCancellation()
            context.lastResult = text
            answer(text, author: "Screen text")
            return "Screen text captured."

        case .takeScreenshot:
            try await ask(
                "Save screenshot to Desktop?",
                "Capture the main display (excluding Mitra) and save a PNG file to your Desktop."
            )
            let url = try await Screen.saveScreenshot()
            answer("Saved screenshot: \(url.path)", author: "Result")
            return "Screenshot saved to Desktop."

        case .volume(let action):
            let receipt = try Desktop.adjustVolume(action)
            answer(receipt, author: "Result")
            if replyLanguage == "Telugu + English" && action == .up { return "Volume penchanu." }
            return receipt

        case .saveProject(let alias, let rawPath):
            guard let resolved = Store.resolveSafeDirectory(rawPath) else {
                throw Problem("Directory '\(rawPath)' does not exist inside your home folder. Create it or check the path.")
            }
            try await ask("Remember project path?", "Alias: \(alias)\nResolved folder: \(resolved.path)")
            try store?.saveProject(alias: alias, path: resolved.path)
            if project.isEmpty { project = resolved.path; persistPreference("active_project", resolved.path); reload() }
            refresh()
            let msg = "Saved project '\(alias)' → \(resolved.path)"
            answer(msg, author: "Result")
            return replyLanguage == "Telugu + English" ? "Okay, \(alias) path save chesanu." : "Saved \(alias) path."

        case .saveAlias(let phrase, let command):
            try await ask("Save command shortcut?", "When you say: \"\(phrase)\"\nRun command: \"\(command)\"")
            try store?.saveAlias(phrase: phrase, command: command, language: replyLanguage)
            refresh()
            let msg = "Saved command shortcut '\(phrase)' → '\(command)'."
            answer(msg, author: "Result")
            return msg

        case .saveMemory(let value):
            let text = value.isEmpty ? (turns.dropLast().last?.text ?? "") : value
            guard Store.allowed(text), let store else {
                throw Problem("Use Memory to save a short, non-sensitive note.")
            }
            try await ask("Save to local memory?", text + "\n\nNever save credentials.")
            try store.save(text)
            refresh()
            answer("Saved to Memory.", author: "Result")
            return "Saved to Memory."

        case .openMemories:
            refresh()
            page = .memory
            let msg = "Showing \(notes.count) notes, \(savedProjects.count) projects, and \(savedAliases.count) shortcuts in Memory."
            answer(msg, author: "Result")
            return msg

        case .clearConversation:
            clear()
            return "Cleared temporary conversation."

        case .setLanguage(let lang):
            language = lang
            persistPreference("preferred_language", lang)
            let msg = "Language preference updated to \(lang)."
            answer(msg, author: "Result")
            return msg

        case .setPersonality(let nextMode):
            mode = nextMode
            persistPreference("personality_mode", nextMode)
            let msg = "Switched personality style to \(nextMode)."
            answer(msg, author: "Result")
            return msg

        case .teach(let topic, let action):
            let currentIdx = (context.activeLessonTopic == topic) ? context.activeLessonStep : 0
            let outcome = Tutor.deliver(
                topic: topic,
                action: action,
                currentStep: currentIdx,
                mode: mode,
                language: replyLanguage,
                personality: personality
            )
            if outcome.supported {
                context.activeLessonTopic = outcome.resolvedTopic
                context.activeLessonStep = outcome.nextStep
                try? store?.saveLearningProgress(topic: outcome.resolvedTopic, stepIndex: outcome.nextStep, completed: false)
                refresh()
            }
            answer(outcome.reply, author: "Mitra Study")
            if outcome.supported && action != .quiz {
                // Speak the explanation. Keep the example, question and code on screen.
                let body = outcome.reply.components(separatedBy:"```").first ?? outcome.reply
                if let explanation = body.split(separator:"\n").last { return String(explanation) }
            }
            return outcome.reply

        case .unsupported(let unsupportedQuery):
            if ["continue","next","next lesson","go on"].contains(unsupportedQuery.words), context.activeLessonTopic == nil {
                let message = "Which lesson should I start? Try “Explain Java” or “Teach me Python”."
                answer(message)
                return message
            }
            let msg = personality.unsupportedReply(query: unsupportedQuery, mode: mode, language: replyLanguage)
            answer(msg, author: "Mitra Core")
            return msg
        }
    }
}
