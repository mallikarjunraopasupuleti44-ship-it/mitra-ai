import Foundation

enum RiskLevel: String, Comparable {
    case low
    case medium
    case high
    case blocked

    static func < (lhs: RiskLevel, rhs: RiskLevel) -> Bool {
        let order: [RiskLevel: Int] = [.low: 0, .medium: 1, .high: 2, .blocked: 3]
        return order[lhs, default: 0] < order[rhs, default: 0]
    }
}

enum ActionKind: Equatable {
    case respond(String)
    case wakeGreeting
    case howAreYou
    case help
    case diagnostics
    case stop
    case openYouTube
    case openApp(String)
    case closeApp(String?)
    case switchWindow(String?)
    case openFolder(String)
    case searchFiles(query: String, folderHint: String?)
    case readFile(target: String?)
    case createDocument(name: String?, content: String?, folderHint: String?)
    case organizeFolder(String)
    case undoMoves
    case undoCodeEdit
    case runProjectCommand(String?)
    case navigateMenu(app: String?, path: [String])
    case whatsAppOpenAndPrepare(contact: String, message: String?)
    case whatsAppSendApproved(contact: String, message: String)
    case clarifyWhatsApp
    case reminder(title: String, whenText: String)
    case readScreen
    case takeScreenshot
    case volume(VolumeAction)
    case saveProject(alias: String, path: String)
    case saveAlias(phrase: String, command: String)
    case saveMemory(String)
    case openMemories
    case clearConversation
    case setLanguage(String)
    case setPersonality(String)
    case teach(topic: String, action: TeachAction)
    case refuse(String)
    case unsupported(String)
}

struct PlannedStep: Identifiable, Equatable {
    let id = UUID()
    let action: ActionKind
    let title: String
    let detail: String
    let risk: RiskLevel
    let requiresApproval: Bool
    let cancellable: Bool
    let verificationRule: String
}

struct TaskPlan: Equatable {
    let query: String
    let steps: [PlannedStep]
    var maxRisk: RiskLevel { steps.map(\.risk).max() ?? .low }
}

enum TaskPlanner {
    @MainActor static func buildPlan(query: String, intents: [Intent], context: ContextEngine, projectRoot: URL?, store: Store?) -> TaskPlan {
        var steps = [PlannedStep]()
        for rawIntent in intents {
            let intent = context.resolve(intent: rawIntent, projectRoot: projectRoot, store: store)
            steps.append(contentsOf: stepsForIntent(intent, rawQuery: query))
        }
        return TaskPlan(query: query, steps: steps)
    }

    private static func stepsForIntent(_ intent: Intent, rawQuery: String) -> [PlannedStep] {
        switch intent {
        case .wakeGreeting:
            return [PlannedStep(action: .wakeGreeting, title: "Wake response", detail: "Respond to wake greeting", risk: .low, requiresApproval: false, cancellable: true, verificationRule: "Greeting delivered")]
        case .howAreYou:
            return [PlannedStep(action: .howAreYou, title: "Status reply", detail: "Respond with Mitra Core status", risk: .low, requiresApproval: false, cancellable: true, verificationRule: "Status replied")]
        case .help:
            return [PlannedStep(action: .help, title: "List capabilities", detail: "Show supported Mitra Core actions", risk: .low, requiresApproval: false, cancellable: true, verificationRule: "Capabilities listed")]
        case .diagnostics:
            return [PlannedStep(action: .diagnostics, title: "Check system & permissions", detail: "Inspect hardware, voice, and macOS permissions", risk: .low, requiresApproval: false, cancellable: true, verificationRule: "Diagnostics reported")]
        case .stop:
            return [PlannedStep(action: .stop, title: "Stop active workflow", detail: "Cancel current operation", risk: .low, requiresApproval: false, cancellable: false, verificationRule: "Stopped")]
        case .affirm, .deny:
            return [PlannedStep(action: .respond("No action is currently awaiting confirmation."), title: "No pending confirmation", detail: "Inform user", risk: .low, requiresApproval: false, cancellable: false, verificationRule: "Notified")]
        case .negatedInstruction:
            return [PlannedStep(action: .respond("Okay, I won’t run that."), title: "Negative instruction ignored", detail: "No desktop action taken", risk: .low, requiresApproval: false, cancellable: false, verificationRule: "No side effect")]
        case .openYouTube:
            return [PlannedStep(action: .openYouTube, title: "Open YouTube", detail: "Open the YouTube homepage in Safari", risk: .low, requiresApproval: false, cancellable: true, verificationRule: "Safari accepted the URL")]
        case .openApp(let name):
            return [PlannedStep(action: .openApp(name), title: "Open \(name)", detail: "Resolve bundle and bring \(name) to front", risk: .low, requiresApproval: false, cancellable: true, verificationRule: "Frontmost PID confirmed")]
        case .closeApp(let name):
            return [PlannedStep(action: .closeApp(name), title: "Close \(name ?? "active app")", detail: "Terminate or close target app cleanly", risk: .medium, requiresApproval: true, cancellable: true, verificationRule: "Application termination verified")]
        case .switchWindow(let name):
            return [PlannedStep(action: .switchWindow(name), title: "Switch window", detail: "Raise target application window", risk: .low, requiresApproval: false, cancellable: true, verificationRule: "Window focus verified")]
        case .openFolder(let target):
            return [PlannedStep(action: .openFolder(target), title: "Open folder", detail: "Open \(target) in Finder", risk: .low, requiresApproval: false, cancellable: true, verificationRule: "Finder accepted folder")]
        case .searchFiles(let query, let folderHint):
            return [PlannedStep(action: .searchFiles(query: query, folderHint: folderHint), title: "Search files", detail: "Search for \(query)", risk: .low, requiresApproval: false, cancellable: true, verificationRule: "Directory search completed")]
        case .readFile(let target):
            return [PlannedStep(action: .readFile(target: target), title: "Inspect file", detail: "Read permitted file safely", risk: .medium, requiresApproval: true, cancellable: true, verificationRule: "File read verified")]
        case .createDocument(let name, let content, let folderHint):
            return [PlannedStep(action: .createDocument(name: name, content: content, folderHint: folderHint), title: "Create document", detail: "Preview and create document", risk: .high, requiresApproval: true, cancellable: true, verificationRule: "File written and verified")]
        case .organizeFolder(let target):
            return [PlannedStep(action: .organizeFolder(target), title: "Organize \(target)", detail: "Preview and move files by type", risk: .medium, requiresApproval: true, cancellable: true, verificationRule: "Moves verified with undo log")]
        case .undoMoves:
            return [PlannedStep(action: .undoMoves, title: "Undo file moves", detail: "Restore files moved in this session", risk: .medium, requiresApproval: true, cancellable: true, verificationRule: "Files restored")]
        case .undoCodeEdit:
            return [PlannedStep(action: .undoCodeEdit, title: "Undo code edit", detail: "Restore previous file contents", risk: .medium, requiresApproval: true, cancellable: true, verificationRule: "File restored")]
        case .runProjectCommand(let cmd):
            return [PlannedStep(action: .runProjectCommand(cmd), title: "Run project check", detail: cmd ?? "Run syntax or test check in sandbox", risk: .high, requiresApproval: true, cancellable: true, verificationRule: "Subprocess exit status captured")]
        case .navigateMenu(let app, let path):
            return [PlannedStep(action: .navigateMenu(app: app, path: path), title: "Navigate menu", detail: "Inspect or trigger menu path", risk: .medium, requiresApproval: true, cancellable: true, verificationRule: "AX menu action verified")]
        case .whatsAppWorkflow(let contact, let message):
            var list = [
                PlannedStep(action: .openApp("WhatsApp"), title: "Open WhatsApp", detail: "Launch and focus WhatsApp", risk: .low, requiresApproval: false, cancellable: true, verificationRule: "WhatsApp frontmost confirmed"),
                PlannedStep(action: .whatsAppOpenAndPrepare(contact: contact, message: message), title: "Locate \(contact) & prepare", detail: "Locate contact, verify identity, open chat, prepare message", risk: .medium, requiresApproval: false, cancellable: true, verificationRule: "Contact identity and draft verified")
            ]
            if let message, !message.isEmpty {
                list.append(PlannedStep(action: .whatsAppSendApproved(contact: contact, message: message), title: "Confirm & send message", detail: "Send '\(message)' to \(contact)", risk: .high, requiresApproval: true, cancellable: true, verificationRule: "WhatsApp UI reports sent"))
            }
            return list
        case .clarifyWhatsApp:
            return [PlannedStep(action: .clarifyWhatsApp, title: "Clarify WhatsApp recipient & message", detail: "Ask user for exact contact and text", risk: .low, requiresApproval: false, cancellable: false, verificationRule: "Prompted user")]
        case .reminder(let title, let whenText):
            return [PlannedStep(action: .reminder(title: title, whenText: whenText), title: "Create reminder", detail: "Parse time and schedule in Reminders", risk: .high, requiresApproval: true, cancellable: true, verificationRule: "Saved EventKit item verified")]
        case .readScreen:
            return [PlannedStep(action: .readScreen, title: "Read screen text", detail: "One-shot local OCR of main display", risk: .high, requiresApproval: true, cancellable: true, verificationRule: "OCR text extracted")]
        case .takeScreenshot:
            return [PlannedStep(action: .takeScreenshot, title: "Save screenshot", detail: "Capture display and save to Desktop after approval", risk: .high, requiresApproval: true, cancellable: true, verificationRule: "PNG file verified")]
        case .volume(let action):
            return [PlannedStep(action: .volume(action), title: "Adjust volume", detail: "Update macOS output audio level", risk: .low, requiresApproval: false, cancellable: false, verificationRule: "Audio device property verified")]
        case .saveProject(let alias, let path):
            return [PlannedStep(action: .saveProject(alias: alias, path: path), title: "Remember project location", detail: "Verify directory and save '\(alias)'", risk: .high, requiresApproval: true, cancellable: true, verificationRule: "Stored in SQLite")]
        case .saveAlias(let phrase, let command):
            return [PlannedStep(action: .saveAlias(phrase: phrase, command: command), title: "Save command shortcut", detail: "Map '\(phrase)' to '\(command)'", risk: .medium, requiresApproval: true, cancellable: true, verificationRule: "Stored in SQLite")]
        case .saveMemory(let text):
            return [PlannedStep(action: .saveMemory(text), title: "Save memory", detail: "Save non-sensitive note in SQLite", risk: .high, requiresApproval: true, cancellable: true, verificationRule: "Saved to SQLite")]
        case .openMemories:
            return [PlannedStep(action: .openMemories, title: "Open Memory", detail: "Review local SQLite memory", risk: .low, requiresApproval: false, cancellable: false, verificationRule: "Memory view displayed")]
        case .clearConversation:
            return [PlannedStep(action: .clearConversation, title: "Clear conversation", detail: "Reset temporary session context", risk: .low, requiresApproval: false, cancellable: false, verificationRule: "Session cleared")]
        case .setLanguage(let lang):
            return [PlannedStep(action: .setLanguage(lang), title: "Switch language to \(lang)", detail: "Update reply language preference", risk: .low, requiresApproval: false, cancellable: false, verificationRule: "Preference saved")]
        case .setPersonality(let mode):
            return [PlannedStep(action: .setPersonality(mode), title: "Switch style to \(mode)", detail: "Update Mitra personality mode", risk: .low, requiresApproval: false, cancellable: false, verificationRule: "Preference saved")]
        case .teach(let topic, let action):
            return [PlannedStep(action: .teach(topic: topic, action: action), title: "Teach \(topic)", detail: "Local study curriculum step", risk: .low, requiresApproval: false, cancellable: true, verificationRule: "Lesson delivered")]
        case .prohibited(let reason):
            return [PlannedStep(action: .refuse(reason), title: "Blocked action", detail: reason, risk: .blocked, requiresApproval: false, cancellable: false, verificationRule: "Refused safely")]
        case .unsupported(let query):
            return [PlannedStep(action: .unsupported(query), title: "Outside local capabilities", detail: "Respond transparently without fabricating", risk: .low, requiresApproval: false, cancellable: false, verificationRule: "Limitation stated")]
        }
    }
}
