import Foundation

final class PersonalityEngine {
    static let modes = ["Automatic", "Friend", "Teacher", "Mentor", "Care", "Professional", "Jarvis"]
    static let languages = ["Match me", "English", "Telugu + English", "Telugu"]

    func spokenSummary(_ text: String, failed: Bool, language: String) -> String {
        if failed && (text.count > 95 || text.contains("/") || text.contains("\n")) {
            return language == "Telugu + English" ? "Complete avvaledu. Details screen meeda unnayi." : "I couldn't finish that. Details are on screen."
        }
        let short = text.components(separatedBy: "```").first ?? text
        guard short.count > 245 else { return short }
        let prefix = short.prefix(220)
        let end = prefix.lastIndex(where: { ".!?".contains($0) }) ?? prefix.lastIndex(of: " ") ?? prefix.endIndex
        return String(prefix[..<end]) + ". More on screen."
    }

    private var recentKeys = [String: Int]()

    func resolvedLanguage(configured: String, input: NormalizedInput) -> String {
        if configured == "Match me" {
            if input.hasTeluguScript { return "Telugu" }
            if input.hasTeluguMixedMarkers { return "Telugu + English" }
            return "English"
        }
        return configured
    }

    private func pick(key: String, options: [String]) -> String {
        guard !options.isEmpty else { return "" }
        let last = recentKeys[key] ?? -1
        let next = (last + 1) % options.count
        recentKeys[key] = next
        return options[next]
    }

    func wakeGreeting(mode: String, language: String) -> String {
        switch language {
        case "Telugu":
            return pick(key: "wake_te", options: ["చెప్పు, ఏం కావాలి?", "నేను వింటున్నాను, చెప్పు.", "హే! ఏం సహాయం చేయాలి?"])
        case "Telugu + English":
            switch mode {
            case "Professional", "Jarvis":
                return pick(key: "wake_te_pro", options: ["Yes, cheppandi — what should I do?", "Ready. Em task cheyyali?"])
            default:
                return pick(key: "wake_te_en", options: ["Cheppu, em kavali?", "Haan cheppu, ready unna!", "Hey! Em help cheyyali?"])
            }
        default:
            switch mode {
            case "Professional", "Jarvis":
                return pick(key: "wake_en_pro", options: ["Yes, how can I assist?", "Listening. What would you like me to run?", "Ready for your command."])
            default:
                return pick(key: "wake_en", options: ["Hey! What do you need?", "I'm listening, go ahead.", "Yes, tell me!"])
            }
        }
    }

    func statusReply(mode: String, language: String) -> String {
        if language == "Telugu + English" || language == "Telugu" {
            return pick(key: "status_te", options: [
                "Ikkaade unna, ready ga unna. Apps open cheyadam, files search cheyadam, reminders, leda Java/Python basics cheppadam — em cheddam?",
                "Mitra Core local ga run avuthundi. Nuvvu cheppina task cheyadaniki ready unna!"
            ])
        }
        return pick(key: "status_en", options: [
            "Running locally with Mitra Core. Ready to open apps, manage files or projects, set reminders, or study together.",
            "All systems local and ready. What task should we take up?"
        ])
    }

    func appOpening(app: String, mode: String, language: String, completed: Bool) -> String {
        if language == "Telugu + English" || language == "Telugu" {
            if completed {
                return pick(key: "app_open_te_\(app)", options: [
                    "Sure, \(app) open chesanu.",
                    "\(app) open ayindi.",
                    "Done! \(app) mundu pettanu."
                ])
            }
            return "Sure, \(app) open chesthunna."
        }
        switch mode {
        case "Professional", "Jarvis":
            return pick(key: "app_pro_\(app)", options: ["\(app) is open and focused.", "Switched to \(app)."])
        default:
            return pick(key: "app_en_\(app)", options: ["Sure, \(app) is open.", "Opened \(app) for you.", "Here is \(app)."])
        }
    }

    func folderOpened(label: String, language: String) -> String {
        if language == "Telugu + English" || language == "Telugu" {
            return pick(key: "folder_te", options: ["Sure, \(label) Finder lo open chesanu.", "\(label) chupisthunna."])
        }
        return pick(key: "folder_en", options: ["Opened \(label) in Finder.", "Showing \(label) in Finder."])
    }

    func whatsAppPrompt(contact: String, message: String, language: String) -> String {
        if language == "Telugu + English" || language == "Telugu" {
            return "\(contact) ki '\(message)' send cheyyala?"
        }
        return "Send '\(message)' to \(contact) on WhatsApp?"
    }

    func whatsAppSent(contact: String, language: String) -> String {
        if language == "Telugu + English" || language == "Telugu" {
            return pick(key: "wa_sent_te", options: ["Message send ayindi.", "Done! \(contact) ki message send ayindi."])
        }
        return pick(key: "wa_sent_en", options: ["Message sent to \(contact).", "Verified — message sent to \(contact)."])
    }

    func tutorStart(topic: String, language: String) -> String {
        if language == "Telugu + English" || language == "Telugu" {
            return pick(key: "tutor_te", options: [
                "Okay, basic concepts nunchi start cheddam.",
                "Sure! \(topic) simple ga step by step chuddam."
            ])
        }
        return pick(key: "tutor_en", options: [
            "Okay, let's start from the basic concepts.",
            "Sure, let's walk through \(topic) step by step."
        ])
    }

    func unsupportedReply(query: String, mode: String, language: String) -> String {
        if language == "Telugu + English" || language == "Telugu" {
            return pick(key: "unsup_te", options: [
                "Ee request Mitra Core deterministic grammar lo ledu. Nenu general-purpose LLM lekunda local ga run avuthanu, kabatti open-ended questions ki answer fabricate cheyanu. Apps open/close cheyadam, WhatsApp draft/send flow, folders/files search, reminders, screen read, volume control, leda Java/Python/Swift lessons adagochu.",
                "Sorry, adi na supported local commands bayata undi. Nenu LLM vadakunda deterministic ga work chesthanu — supported desktop tasks leda built-in coding lessons adugu!"
            ])
        }
        return pick(key: "unsup_en", options: [
            "That request is outside Mitra Core's deterministic capabilities. Mitra runs locally without a general-purpose LLM, so I won't guess or invent an answer. I can open/close apps, automate supported workflows, search/create/organize files, run project checks, set reminders, read screen text, adjust volume, or teach built-in coding lessons (Java, Python, Swift).",
            "I don't have a general-purpose language model for open-ended conversation, and I won't fabricate an answer. Ask me to control apps, manage local projects and files, set reminders, or teach a supported coding topic."
        ])
    }

    func capabilitiesSummary(language: String) -> String {
        if language == "Telugu + English" || language == "Telugu" {
            return """
            Mitra Core local ga work chesthundi (no LLM tokens, no cloud keys):
            • Apps & Windows: "WhatsApp open chey", "VS Code close chey", "Switch to Safari", "Click File > New Tab in Safari"
            • Multi-step WhatsApp: "Open WhatsApp and open Sundari chat and send hi" (preview & confirmation tho)
            • Files & Projects: "My main project is inside Documents/Projects", "Open my main project", "Run it", "Downloads folder chupinchu", "Ee file ekkada undi?", "Create a file notes.md"
            • System & Reminders: "Volume penchu", "Repu 8 PM ki reminder set chey", "What is visible on my screen?", "Screenshot teesuko"
            • Study & Memory: "Naaku Java explain chey", "Remember I prefer dark mode", "What do you remember?"
            """
        }
        return """
        MITRA CORE — Local Task Intelligence (no LLM, no tokens, no cloud APIs):
        • Apps & Menus: Open/close/switch apps, raise windows, navigate app menus
        • WhatsApp Workflow: Open WhatsApp, find & verify contact, preview message, confirm & send
        • Projects & Files: Save project paths in SQLite, search files, create docs, organize Downloads, run sandboxed checks
        • System & Reminders: Natural English/Telugu reminders, CoreAudio volume control, Screen OCR, screenshots
        • Learning & Memory: Interactive local lessons (Java, Python, Swift, Git, Arrays) & editable SQLite memory
        """
    }
}
