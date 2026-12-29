import AppKit
import Foundation

struct PendingConfirmation: Equatable {
    enum Kind: Equatable {
        case whatsAppSend(contact: String, message: String)
        case genericStep(title: String)
    }
    let kind: Kind
    let summary: String
}

@MainActor final class ContextEngine: ObservableObject {
    @Published var frontmostExternalApp: String?
    @Published var frontmostExternalBundleID: String?
    @Published var lastOpenedApp: String?
    @Published var lastFolder: URL?
    @Published var lastContact: String?
    @Published var lastCommand: String = ""
    @Published var lastResult: String = ""
    @Published var lastError: String = ""
    @Published var activeLessonTopic: String?
    @Published var activeLessonStep: Int = 0
    @Published var pendingConfirmation: PendingConfirmation?
    @Published var recentContext: [TaskContextEntry] = []

    private var workspaceObserver: NSObjectProtocol?

    init() {
        refreshFrontmost()
        workspaceObserver = NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.didActivateApplicationNotification,
            object: nil,
            queue: .main
        ) { [weak self] note in
            guard let app = note.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication else { return }
            Task { @MainActor [weak self] in
                guard let self else { return }
                if app.bundleIdentifier != Bundle.main.bundleIdentifier {
                    self.frontmostExternalApp = app.localizedName
                    self.frontmostExternalBundleID = app.bundleIdentifier
                }
            }
        }
    }

    deinit {
        if let workspaceObserver {
            NSWorkspace.shared.notificationCenter.removeObserver(workspaceObserver)
        }
    }

    func refreshFrontmost() {
        if let app = NSWorkspace.shared.frontmostApplication,
           app.bundleIdentifier != Bundle.main.bundleIdentifier {
            frontmostExternalApp = app.localizedName
            frontmostExternalBundleID = app.bundleIdentifier
        }
    }

    func load(from store: Store?) {
        guard let store else { return }
        recentContext = (try? store.recentTaskContext()) ?? []
        if let latest = recentContext.first {
            lastCommand = latest.intent
            if latest.intent.hasPrefix("openApp"), !latest.target.isEmpty {
                lastOpenedApp = latest.target
            }
        }
        if let progress = try? store.learningProgress().first {
            activeLessonTopic = progress.topic
            activeLessonStep = progress.stepIndex
        }
    }

    func recordExecution(intent: String, target: String, status: String, detail: String, store: Store?) {
        lastCommand = intent
        if status == "error" {
            lastError = detail
        } else {
            lastResult = detail
        }
        if let store {
            try? store.recordTaskContext(intent: intent, target: target, status: status, detail: detail)
            recentContext = (try? store.recentTaskContext()) ?? []
        }
    }

    func resolve(intent: Intent, projectRoot: URL?, store: Store?) -> Intent {
        switch intent {
        case .closeApp(nil):
            return .closeApp(lastOpenedApp ?? frontmostExternalApp)
        case .switchWindow(nil):
            return .switchWindow(lastOpenedApp ?? frontmostExternalApp)
        case .openFolder(let key) where key != "downloads" && key != "documents" && key != "desktop" && key != "applications" && key != "home" && key != "project":
            if let store, let saved = try? store.project(alias: key) {
                return .openFolder(saved.path)
            }
            return intent
        case .openFolder("project"):
            if let projectRoot {
                return .openFolder(projectRoot.path)
            }
            if let store, let main = (try? store.project(alias: "main project")) ?? (try? store.projects().first) {
                return .openFolder(main.path)
            }
            return intent
        case .navigateMenu(nil, let path):
            return .navigateMenu(app: lastOpenedApp ?? frontmostExternalApp, path: path)
        case .readScreen where !lastError.isEmpty && lastCommand == "runProjectCommand":
            return .readScreen
        default:
            return intent
        }
    }

    func chatFollowUp(_ input: NormalizedInput) -> [Intent]? {
        guard lastOpenedApp == "WhatsApp", !input.aliasExpanded else { return nil }
        let text = input.strippedWake.trimmingCharacters(in: .punctuationCharacters)
        if let name = IntentEngine.firstCaptures(#"(?i)^([a-z0-9 .-]{1,40}) chat open chey(?:yi)?$"#, in: text)?.first {
            return [.whatsAppWorkflow(contact: name.clean, message: nil)]
        }
        if let lastContact, let message = IntentEngine.firstCaptures(#"(?i)^(.{1,300}) ani type chey(?:yi)?$"#, in: text)?.first {
            return [.whatsAppWorkflow(contact: lastContact, message: message.clean)]
        }
        return nil
    }

    func clearSession() {
        lastContact = nil
        lastResult = ""
        lastError = ""
        pendingConfirmation = nil
    }
}
