import Foundation

enum VolumeAction: Equatable {
    case up
    case down
    case set(Float)
    case mute
    case unmute
}

enum TeachAction: Equatable {
    case explain
    case next
    case quiz
    case example
    case answer(String)
}

enum Intent: Equatable {
    case wakeGreeting
    case howAreYou
    case stop
    case affirm
    case deny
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
    case whatsAppWorkflow(contact: String, message: String?)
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
    case diagnostics
    case help
    case negatedInstruction
    case prohibited(String)
    case unsupported(String)
}

struct NormalizedInput: Equatable {
    let original: String
    let strippedWake: String
    let normalizedWords: String
    let hasTeluguMixedMarkers: Bool
    let hasTeluguScript: Bool
    let aliasExpanded: Bool
}

enum IntentEngine {
    static let wakePrefixRegex = #"(?i)^(?:(?:hey|hi|ok|okay|హే|హాయ్)[,\s]+)*(?:mith?raa?|మిత్రా?)(?:[,\s.!?:]+|$)+"#
    static let teluguMixedMarkers = #"\b(chey|cheyyi|cheyi|cheyyandi|chesi|cheddam|cheppu|chupinchu|chuddam|naaku|naku|naa|repu|ivvala|ee|oka|ekkada|undi|undo|enti|kavali|penchu|tagginchu|pettu|pampu|teesuko|teeskora|vellu|aapu|avunu|vaddhu|chesthunnav|chestunnav|ardham|enduku|lo|ki|tho|gurinchi|taruvatha|tarvata)\b"#

    static func normalize(_ raw: String, store: Store? = nil) -> NormalizedInput {
        let trimmed = raw.clean
        let hasTeluguScript = trimmed.matches("[ఀ-౿]")
        var body = trimmed
        while true {
            let next = body.replacingOccurrences(of: wakePrefixRegex, with: "", options: .regularExpression).clean
            if next == body { break }
            body = next
        }
        var aliasExpanded = false
        if let store, let alias = try? store.resolveAlias(body) {
            body = alias.command
            aliasExpanded = true
        }
        let words = body.words
        let hasMixed = hasTeluguScript || trimmed.words.matches(teluguMixedMarkers) || body.words.matches(teluguMixedMarkers)
        return NormalizedInput(
            original: trimmed,
            strippedWake: body,
            normalizedWords: words,
            hasTeluguMixedMarkers: hasMixed,
            hasTeluguScript: hasTeluguScript,
            aliasExpanded: aliasExpanded
        )
    }

    static func parse(_ raw: String, store: Store? = nil, awaitingConfirmation: Bool = false, activeTopic: String? = nil) -> [Intent] {
        let norm = normalize(raw, store: store)
        let q = norm.normalizedWords
        let text = norm.strippedWake

        // 1. Empty after stripping wake word -> pure wake activation
        if text.isEmpty && !norm.original.isEmpty {
            return [.wakeGreeting]
        }
        if q.isEmpty {
            return [.unsupported(raw)]
        }

        // 2. Immediate stop/cancel
        if ["stop", "stop mitra", "cancel", "cancel mitra", "stop it", "cancel it", "aapu", "mitra aapu", "cancel chey", "stop chey"].contains(q) {
            return [.stop]
        }

        // 3. Confirmation responses when pending an approval
        if awaitingConfirmation {
            if ["yes", "yeah", "yep", "sure", "ok", "okay", "send", "send it", "approve", "go ahead", "do it", "avunu", "chey", "pampu", "pettu", "send chey"].contains(q) {
                return [.affirm]
            }
            if ["no", "nope", "cancel", "dont", "don t", "stop", "vaddhu", "vaddu", "oddu", "reject", "decline"].contains(q) {
                return [.deny]
            }
        }

        // 4. Negative imperative safety ("Don't open Safari")
        if q.matches("^(don t|dont|do not|never|vaddu|vaddhu) ") {
            return [.negatedInstruction]
        }

        // 5. Hard security refusals
        if let blocked = matchProhibited(raw: text, words: q) {
            return [.prohibited(blocked)]
        }

        // 6. Multi-step WhatsApp message workflow (check BEFORE splitting on "and")
        if let wa = parseWhatsAppWorkflow(text: text, words: q) {
            return [wa]
        }

        // 7. Compound sequence split (e.g. "Open my project and run it", "Open Safari and open Downloads")
        if let compound = splitCompound(text: text) {
            var intents = [Intent]()
            for clause in compound {
                let parsed = parseSingle(clause, store: store, activeTopic: activeTopic)
                if case .prohibited = parsed { return [parsed] }
                intents.append(parsed)
            }
            if intents.count >= 2 && !intents.contains(where: { if case .unsupported = $0 { return true }; return false }) {
                return intents
            }
        }

        return [parseSingle(text, store: store, activeTopic: activeTopic)]
    }

    private static func matchProhibited(raw: String, words q: String) -> String? {
        if raw.matches(#"[;|&$`<>]\s*\S"#) || q.matches("\\b(sudo|rm -rf|rm rf|mkfs|dd if)\\b") {
            return "Shell command chaining and privileged commands are disabled for safety."
        }
        if raw.matches(#"(?i)^(?:open|launch|run)\s+(?:/|~|\.\.)"#) {
            return "Opening arbitrary filesystem paths as applications is disabled."
        }
        if q.matches("\\b(delete|erase|remove|wipe|destroy|uninstall)\\b") && !q.matches("\\b(memory|memories|note|conversation|chat|history|alias|project alias)\\b") {
            return "Bulk file or folder deletion is disabled for safety."
        }
        if q.matches("\\b(disable security|turn off firewall|disable gatekeeper|disable sip|bypass|purchase|buy|publish)\\b") {
            return "Modifying system security protections or making purchases/publications is disabled."
        }
        if q.matches("\\b(install)\\b") && !q.matches("\\b(explain|what is|how to install)\\b") {
            return "Unverified package installation is disabled."
        }
        return nil
    }

    private static func splitCompound(text: String) -> [String]? {
        // Do not split reminder sentences with "and" inside title, or memory sentences.
        let lower = text.lowercased()
        if lower.contains("remind") || lower.contains("remember") || lower.contains("is inside") || lower.contains("whatsapp") || lower.contains("message") {
            return nil
        }
        let pattern = #"(?i)\s+(?:and then|then|and|taruvatha|tarvata)\s+|,\s*then\s+"#
        let replaced = text.replacingOccurrences(of: pattern, with: "\u{001F}", options: .regularExpression)
        if replaced.contains("\u{001F}") {
            let parts = replaced.components(separatedBy: "\u{001F}").map(\.clean).filter { !$0.isEmpty }
            return parts.count >= 2 ? parts : nil
        }
        // Also handle Telugu "chesi" connector: "Na project open chesi run chey"
        if let range = lower.range(of: #"\s+chesi\s+"#, options: .regularExpression) {
            let left = String(text[..<range.lowerBound]).clean + " chey"
            let right = String(text[range.upperBound...]).clean
            if !left.isEmpty && !right.isEmpty { return [left, right] }
        }
        return nil
    }

    static func parseWhatsAppWorkflow(text rawText: String, words q: String) -> Intent? {
        let text = rawText.trimmingCharacters(in: CharacterSet(charactersIn: ".!? \n\t"))
        // Pattern 1: "Open WhatsApp and open Sundari chat and send hi" / "Open WhatsApp, open Sundari chat, send hello"
        let p1 = #"(?i)(?:open\s+whatsapp(?:\s*(?:,|and|then)\s*|\s+))?(?:open\s+)?([A-Za-z0-9_ .-]{1,40}?)\s+chat(?:\s*(?:,|and|then)\s*|\s+)(?:send|message|say)\s+(.+)$"#
        if let m = firstCaptures(p1, in: text), m.count == 2 {
            let contact = cleanContact(m[0])
            let msg = cleanMessage(m[1])
            if !contact.isEmpty && !msg.isEmpty {
                return .whatsAppWorkflow(contact: contact, message: msg)
            }
        }

        // Pattern 2: "Open WhatsApp and open Sundari chat" (without send)
        let pOpenChat = #"(?i)(?:open\s+whatsapp(?:\s*(?:,|and|then)\s*|\s+)|whatsapp\s+lo\s+)(?:open\s+)?([A-Za-z0-9_ .-]{1,40}?)\s+chat(?:\s+open\s+chey(?:yi)?)?$"#
        if let m = firstCaptures(pOpenChat, in: text), m.count == 1 {
            let contact = cleanContact(m[0])
            if !contact.isEmpty {
                return .whatsAppWorkflow(contact: contact, message: nil)
            }
        }

        // Pattern 3: Telugu-English: "Sundari ki hi message pettu" / "WhatsApp lo Sundari ki good morning pampu" / "Sundari ki hi ani message pettu"
        let pTelugu = #"(?i)(?:whatsapp\s+lo\s+)?([A-Za-z0-9_ .-]{1,35}?)\s+ki\s+(.+?)\s+(?:ani\s+)?(?:message\s+(?:pettu|pampu|send\s+chey(?:yi)?)|pettu|pampu|send\s+chey(?:yi)?)$"#
        if let m = firstCaptures(pTelugu, in: text), m.count == 2 {
            let contact = cleanContact(m[0])
            let msg = cleanMessage(m[1])
            if !contact.isEmpty && !msg.isEmpty {
                return .whatsAppWorkflow(contact: contact, message: msg)
            }
        }

        // Pattern 4: English: "Send hi to Sundari on WhatsApp" / "Message Sundari hi on WhatsApp"
        let pEnglish1 = #"(?i)(?:open\s+whatsapp(?:\s*(?:,|and|then)\s*)|\s*)send\s+(?:a\s+message\s+)?['"]?(.+?)['"]?\s+to\s+([A-Za-z0-9_ .-]{1,35}?)(?:\s+(?:on|in)\s+whatsapp)?$"#
        if let m = firstCaptures(pEnglish1, in: text), m.count == 2 {
            let msg = cleanMessage(m[0])
            let contact = cleanContact(m[1])
            if !contact.isEmpty && !msg.isEmpty && !["a message", "message"].contains(msg.lowercased()) {
                return .whatsAppWorkflow(contact: contact, message: msg)
            }
        }

        // Pattern 5: "Send message to Sundari saying hi" / "Open WhatsApp and message Sundari saying hi"
        let pEnglish2 = #"(?i)(?:open\s+whatsapp(?:\s*(?:,|and|then)\s*|\s+))?(?:send\s+(?:a\s+)?message\s+to|message)\s+([A-Za-z0-9_ .-]{1,35}?)(?:\s+saying|\s*:\s*|\s+that)\s+(.+?)(?:\s+on\s+whatsapp)?$"#
        if let m = firstCaptures(pEnglish2, in: text), m.count == 2 {
            let contact = cleanContact(m[0])
            let msg = cleanMessage(m[1])
            if !contact.isEmpty && !msg.isEmpty {
                return .whatsAppWorkflow(contact: contact, message: msg)
            }
        }

        // Incomplete WhatsApp send request (no recipient or message)
        if q.contains("whatsapp") && q.matches("\\b(send|message|pettu|pampu|chat)\\b") {
            return .clarifyWhatsApp
        }
        return nil
    }

    private static func cleanContact(_ raw: String) -> String {
        raw.replacingOccurrences(of: #"(?i)^(?:to|for|with|open)\s+"#, with: "", options: .regularExpression)
            .trimmingCharacters(in: CharacterSet.whitespacesAndNewlines.union(.punctuationCharacters))
    }

    private static func cleanMessage(_ raw: String) -> String {
        raw.trimmingCharacters(in: CharacterSet.whitespacesAndNewlines)
            .trimmingCharacters(in: CharacterSet(charactersIn: "\"'“”‘’"))
            .trimmingCharacters(in: CharacterSet(charactersIn: "."))
            .clean
    }

    static func parseSingle(_ rawText: String, store: Store? = nil, activeTopic: String? = nil) -> Intent {
        let text = rawText.trimmingCharacters(in: CharacterSet(charactersIn: ".!? \n\t"))
        let q = text.words
        if ["open youtube", "youtube open chey", "youtube open cheyyi", "open youtube in safari", "open you tube", "you tube open chey"].contains(q) { return .openYouTube }

        // Conversation / status greetings
        if ["hi", "hello", "hey", "namaste", "good morning", "good evening", "good afternoon"].contains(q) {
            return .wakeGreeting
        }
        if q.matches("^(em chesthunnav|em chestunnav|how are you|ela unnav|whats up|what s up|bagunnava)$") {
            return .howAreYou
        }
        if q.matches("^(help|what can you do|commands|em cheyyagalavu|capabilities)$") {
            return .help
        }
        if q.matches("^(system status|check permissions|permissions|diagnostics|mic status|voice status)$") {
            return .diagnostics
        }

        // Conversation clearing & memory viewing
        if ["delete my conversation history", "clear conversation", "clear chat", "new chat", "reset chat"].contains(q) {
            return .clearConversation
        }
        if q.contains("what do you remember") || q.hasPrefix("forget ") || q.contains("export my memor") || q.matches("^(show|open|view) memor(y|ies)$") {
            return .openMemories
        }

        // Save project path in SQLite memory:
        // "my main project is inside Documents/Projects" or "remember project app is at ~/Desktop/MyApp"
        if let m = firstCaptures(#"(?i)(?:my\s+)?(.+?)\s+project\s+(?:is\s+)?(?:inside|in|at|path\s+is)\s+(.+)$"#, in: text), m.count == 2 {
            let prefix = m[0].words.replacingOccurrences(of: #"(?i)^remember\s+(that\s+)?"#, with: "", options: .regularExpression).clean
            let alias = (prefix.isEmpty ? "main" : prefix) + " project"
            let path = m[1].clean.trimmingCharacters(in: CharacterSet(charactersIn: "."))
            return .saveProject(alias: alias, path: path)
        }
        if let m = firstCaptures(#"(?i)^(?:my\s+)?project\s+(?:is\s+)?(?:inside|in|at|path\s+is)\s+(.+)$"#, in: text), m.count == 1 {
            return .saveProject(alias: "main project", path: m[0].clean.trimmingCharacters(in: CharacterSet(charactersIn: ".")))
        }
        if let m = firstCaptures(#"(?i)^na\s+(.+?\s+)?project\s+(.+?)\s+lo\s+undi$"#, in: text), m.count == 2 {
            let aliasPrefix = m[0].words.clean
            let alias = (aliasPrefix.isEmpty ? "main" : aliasPrefix) + " project"
            return .saveProject(alias: alias, path: m[1].clean.trimmingCharacters(in: CharacterSet(charactersIn: ".")))
        }

        // Save custom command alias: "When I say work mode open VS Code" or "Alias coding means Open Cursor"
        if let m = firstCaptures(#"(?i)^(?:when i say|alias|shortcut)\s+['"]?(.+?)['"]?\s+(?:means|open|run|do|->|=)\s+(.+)$"#, in: text), m.count == 2 {
            let rhs = text.lowercased().contains(" open ") && !m[1].lowercased().hasPrefix("open ") ? "open " + m[1] : m[1]
            return .saveAlias(phrase: m[0].clean, command: rhs.clean.trimmingCharacters(in: CharacterSet(charactersIn: ".")))
        }

        // Save memory note
        if q.matches("^(remember |remember this)") {
            let value = text.replacingOccurrences(of: "(?i)^remember( this| that)?[: ,]*", with: "", options: .regularExpression)
                .trimmingCharacters(in: CharacterSet(charactersIn: ". "))
            return .saveMemory(value)
        }

        // Language & personality switches
        if q.contains("only english") || q.matches("^(speak|reply|talk) (only )?(in )?english$") {
            return .setLanguage("English")
        }
        if q.matches("^(speak|reply|talk) (in )?(telugu english|telugu and english|mixed|tenglish)$") || q == "telugu lo matladu" {
            return .setLanguage("Telugu + English")
        }
        if q.matches("^(speak|reply|talk) (in )?telugu script$") {
            return .setLanguage("Telugu")
        }
        for mode in PersonalityEngine.modes {
            if q.matches("^(switch to |set |use )?\(mode.lowercased())( mode| personality| style)?$") || q == "be my \(mode.lowercased())" {
                return .setPersonality(mode)
            }
        }

        // Volume controls (English + Telugu)
        if q.matches("\\bvolume\\b") || q.matches("^(mute|unmute)( audio| sound| volume)?$") {
            if q.matches("\\b(unmute|sound on)\\b") { return .volume(.unmute) }
            if q.matches("\\b(mute|silent|aapu|off)\\b") { return .volume(.mute) }
            if q.matches("\\b(up|increase|raise|higher|penchu|ekkuva|loud|louder)\\b") { return .volume(.up) }
            if q.matches("\\b(down|decrease|lower|reduce|tagginchu|takkuva|quieter|soft)\\b") { return .volume(.down) }
            if let m = firstCaptures(#"(\d{1,3})\s*%?"#, in: text), let pct = Float(m[0]), pct <= 100 {
                return .volume(.set(pct / 100.0))
            }
        }

        // Undo moves / edits
        if q == "undo code edit" || q == "restore code" { return .undoCodeEdit }
        if q.matches("^(undo|undo moves|undo file moves)$") { return .undoMoves }

        // Organize Downloads
        if q.matches("downloads?") && q.matches("\\b(arrange|organize|sort)\\b") {
            return .organizeFolder("downloads")
        }

        // Reminders (English & Telugu)
        if q.matches("\\b(remind|reminder)\\b|గుర్తు") {
            return parseReminderIntent(text: text)
        }

        // Screen OCR vs Screenshot
        if q.matches("\\bscreenshot\\b") && q.matches("\\b(take|save|capture|teesuko|teeskora|chey)\\b") {
            return .takeScreenshot
        }
        if (q.matches("\\bscreen\\b|స్క్రీన్") && q.matches("\\b(visible|error|read|explain|see|what|undi|show|chupinchu)\\b|చూపి")) || q == "show the error" || q == "show error" {
            return .readScreen
        }

        // Menu bar navigation: "Click File > New Tab in Safari", "In Safari click File New Window"
        if let menuIntent = parseMenuIntent(text: text, words: q) {
            return menuIntent
        }

        // Create document: "Create a file notes.md", "Create document Todo.txt"
        if let docIntent = parseCreateDocument(text: text, words: q) {
            return docIntent
        }

        // Search files: "Ee file ekkada undi?", "Find resume.pdf in Downloads", "Search Main.swift"
        if let searchIntent = parseSearchFiles(text: text, words: q) {
            return searchIntent
        }

        // Read / inspect / fix selected or named file
        if q.matches("^(ee code lo error enti|explain (this |my |selected )?(code|file)|review (my |this |selected )?(code|file)|fix (it|this code|my code|selected file)|propose fix)$") {
            return .readFile(target: nil)
        }
        if let m = firstCaptures(#"(?i)^(?:read|open|show|inspect)\s+(?:file\s+)?([A-Za-z0-9_./-]+\.[A-Za-z0-9]{1,8})$"#, in: text), m.count == 1 {
            return .readFile(target: m[0])
        }

        // Run project / dev command
        if q.matches("^(run it|run chey|run cheyyi|check chey|test chey|run tests|check it|test it|run project check|project run chey|na project run chey|run my project|project check chey|git status)$") {
            return .runProjectCommand(q == "git status" ? "git status" : nil)
        }

        // Open project or saved project alias
        if q.matches("^(open (my |the |my latest )?project( folder)?|na project( folder)? open chey|project( folder)? chupinchu)$") {
            return .openFolder("project")
        }
        if let m = firstCaptures(#"(?i)^open\s+(?:my\s+|the\s+)?(.+?)\s+project(?:\s+folder)?$"#, in: text), m.count == 1,
           !["my", "the", "my latest", "na"].contains(m[0].words) {
            return .openFolder(m[0].words + " project")
        }

        // Open standard folders (Downloads, Documents, Desktop, Applications, Home)
        for folder in ["downloads", "documents", "desktop", "applications", "home"] {
            if q.matches("^(open|show) (my )?\(folder)( folder)?$") ||
               q.matches("^\(folder)( folder)? (open|show|chupinchu)( chey| cheyyi| cheyi)?$") {
                return .openFolder(folder)
            }
        }
        if q.matches("^(డౌన్లోడ్స్)( ఫోల్డర్)? (ఓపెన్)( చేయి| చెయ్| చెయ్యి)?$") {
            return .openFolder("downloads")
        }

        // Close / quit app or close window ("VS Code close chey", "Close Safari", "Close it")
        if let closeIntent = parseCloseApp(text: text, words: q) {
            return closeIntent
        }

        // Switch window / focus app ("Switch window", "Switch to Safari", "Next window")
        if let switchIntent = parseSwitchWindow(text: text, words: q) {
            return switchIntent
        }

        // Open application ("Open Safari", "WhatsApp open chey", "మిత్రా సఫారి ఓపెన్ చెయ్")
        if let openAppIntent = parseOpenApp(text: text, words: q) {
            return openAppIntent
        }

        // Learning / Tutoring ("Naaku Java explain chey", "Explain Java loops", "Quiz me on Python", "Next lesson")
        if let teachIntent = parseTeach(text: text, words: q, activeTopic: activeTopic) {
            return teachIntent
        }

        return .unsupported(rawText)
    }

    private static func parseReminderIntent(text: String) -> Intent {
        var title = ""
        if let m = firstCaptures(#"(?i)remind\s+me\s+(?:to\s+)?(.+?)(?:\s+(?:at|on|in|tomorrow|repu)\b.*)?$"#, in: text), m.count == 1 {
            title = m[0].clean
        } else if let m = firstCaptures(#"(?i)(?:repu|tomorrow|today)\s+(?:\d{1,2}(?::\d{2})?\s*(?:am|pm)?\s+)?(?:ki\s+)?(.+?)\s+(?:ani\s+)?reminder\s+(?:set\s+chey|pettu)"#, in: text), m.count == 1 {
            title = m[0].clean
        } else if let m = firstCaptures(#"(?i)^(.+?)\s+reminder\s+(?:set\s+chey|pettu)$"#, in: text), m.count == 1 {
            let candidate = m[0].replacingOccurrences(of: #"(?i)\b(?:repu|tomorrow|today|at|on|\d{1,2}(?::\d{2})?\s*(?:am|pm)?|ki)\b"#, with: "", options: .regularExpression).clean
            title = candidate
        }
        title = title.replacingOccurrences(of: #"(?i)^(?:create|set)\s+(?:a\s+)?reminder(?:\s+(?:to|for))?\s*"#, with: "", options: .regularExpression).clean
        return .reminder(title: title, whenText: text)
    }

    private static func parseMenuIntent(text: String, words q: String) -> Intent? {
        if let m = firstCaptures(#"(?i)(?:in\s+([A-Za-z0-9 ]+?)\s+)?(?:click|select|open)\s+menu\s+(.+)$"#, in: text), m.count == 2 {
            let app = m[0].clean.isEmpty ? nil : m[0].clean
            let path = m[1].components(separatedBy: CharacterSet(charactersIn: ">/")).map(\.clean).filter { !$0.isEmpty }
            if !path.isEmpty { return .navigateMenu(app: app, path: path) }
        }
        if let m = firstCaptures(#"(?i)(?:click|select)\s+([A-Za-z0-9 ]+?\s*>\s*[A-Za-z0-9 >]+?)(?:\s+in\s+([A-Za-z0-9 ]+))?$"#, in: text), m.count == 2 {
            let path = m[0].components(separatedBy: ">").map(\.clean).filter { !$0.isEmpty }
            let app = m[1].clean.isEmpty ? nil : m[1].clean
            if path.count >= 2 { return .navigateMenu(app: app, path: path) }
        }
        if q.matches("^(show|list) (app )?menus?$") {
            return .navigateMenu(app: nil, path: [])
        }
        return nil
    }

    private static func parseCreateDocument(text: String, words q: String) -> Intent? {
        guard q.matches("\\b(create|new|make)\\b") && q.matches("\\b(file|document|doc|note|markdown|text)\\b") else { return nil }
        if let m = firstCaptures(#"(?i)(?:called|named)\s+['"]?([A-Za-z0-9_ .-]+)['"]?"#, in: text), m.count == 1 {
            return .createDocument(name: m[0].clean, content: nil, folderHint: text.lowercased().contains("project") ? "project" : "documents")
        }
        if let m = firstCaptures(#"(?i)([A-Za-z0-9_-]+\.(?:txt|md|swift|py|js|json|html))"#, in: text), m.count == 1 {
            return .createDocument(name: m[0], content: nil, folderHint: text.lowercased().contains("project") ? "project" : "documents")
        }
        return .createDocument(name: nil, content: nil, folderHint: text.lowercased().contains("project") ? "project" : "documents")
    }

    private static func parseSearchFiles(text: String, words q: String) -> Intent? {
        if q.matches("\\bekkada\\s+undi\\b") {
            let target = text.replacingOccurrences(of: #"(?i)\b(?:ee|file|ekkada|undi)\b"#, with: "", options: .regularExpression)
                .trimmingCharacters(in: CharacterSet.whitespacesAndNewlines.union(.punctuationCharacters))
            return .searchFiles(query: target, folderHint: nil)
        }
        if let m = firstCaptures(#"(?i)(?:find|search(?:\s+for)?|locate|where\s+is)\s+(?:the\s+)?(?:file\s+)?['"]?([A-Za-z0-9_.*? -]+?)['"]?(?:\s+(?:in|inside)\s+(downloads|documents|desktop|project))?$"#, in: text), m.count >= 1 {
            let query = m[0].clean
            let folder = m.count > 1 && !m[1].isEmpty ? m[1].lowercased() : nil
            if !query.isEmpty && !["file", "files"].contains(query.lowercased()) {
                return .searchFiles(query: query, folderHint: folder)
            }
        }
        if let m = firstCaptures(#"(?i)(downloads|documents|desktop|project)\s+lo\s+([A-Za-z0-9_.* -]+?)\s+(?:files?\s+)?(?:vethuku|chupinchu|find|search)"#, in: text), m.count == 2 {
            return .searchFiles(query: m[1].clean, folderHint: m[0].lowercased())
        }
        return nil
    }

    private static func parseCloseApp(text: String, words q: String) -> Intent? {
        if ["close it", "quit it", "close that", "close app", "daanni close chey"].contains(q) {
            return .closeApp(nil)
        }
        if q.matches("\\b(close|quit|exit)\\b|మూసివేయి") {
            let candidate = q.replacingOccurrences(
                of: "^(please )?(close|quit|exit) (the )?| (close|quit)( chey| cheyyi| cheyi| cheyyandi)?$",
                with: "", options: .regularExpression
            ).clean
            if !candidate.isEmpty && candidate != q && !candidate.matches("\\b(window|tab|mitra)\\b") {
                return .closeApp(OpenApplication.canonical(candidate) ?? candidate)
            }
        }
        return nil
    }

    private static func parseSwitchWindow(text: String, words q: String) -> Intent? {
        if ["switch window", "next window", "switch windows", "change window", "window marchu"].contains(q) {
            return .switchWindow(nil)
        }
        if let m = firstCaptures(#"(?i)(?:switch|go|bring)\s+(?:to\s+)?([A-Za-z0-9 ]+?)(?:\s+window|\s+to\s+front)?$"#, in: text), m.count == 1 {
            let candidate = m[0].clean
            if !candidate.isEmpty && !candidate.words.matches("\\b(teacher|friend|mentor|professional|jarvis|english|telugu|mode)\\b") {
                return .switchWindow(OpenApplication.canonical(candidate) ?? candidate)
            }
        }
        return nil
    }

    private static func parseOpenApp(text: String, words q: String) -> Intent? {
        if q.matches("\\b(open|launch|start)\\b|ఓపెన్") {
            if text.matches(#"[/\\:;|&$<>~\n\r]"#) { return nil }
            let cleaned = q.replacingOccurrences(of: "^please | please$", with: "", options: .regularExpression)
            let name = cleaned.replacingOccurrences(
                of: "^(open|launch|start) (the )?| (open|ఓపెన్)( chey| cheyyi| cheyi| cheyyandi| చేయి| చెయ్| చెయ్యి)?$",
                with: "", options: .regularExpression
            ).clean
            if name != cleaned, OpenApplication.validName(name),
               !name.matches("\\b(and|then|chesi|project|folder|file|run|open|change|execute|command|script|document|note|menu|chat)\\b") {
                return .openApp(OpenApplication.canonical(name) ?? name)
            }
        }
        return nil
    }

    private static func parseTeach(text: String, words q: String, activeTopic: String?) -> Intent? {
        let nextRequests = ["next","next step","continue","continue please","please continue","go on","taruvatha","tarvata","next lesson","next concept","continue the lesson","next topic","కొనసాగించు","తర్వాత"]
        if nextRequests.contains(q), let activeTopic {
            return .teach(topic: activeTopic, action: .next)
        }
        if ["example", "give example", "show example", "oka example ivvu"].contains(q), let activeTopic {
            return .teach(topic: activeTopic, action: .example)
        }
        if q.matches("^(quiz|quiz me|ask me a question|test me)$"), let activeTopic {
            return .teach(topic: activeTopic, action: .quiz)
        }
        // Normalize only a bounded, read-only study request. Whisper can
        // insert commas or hear the Telugu imperative "chey" as the letter C.
        let topicPattern = "(java loops|java|python|swift|arrays|git)"
        let request = #"^(?:(?:hey|hi) )?(?:(?:please|can you|could you|would you) )?(?:explain|explain to me|teach me|tell me about|what is|what s|help me learn|i want to learn|give me an example of) (?:about )?"#
        if let subject = firstCaptures(request + topicPattern + "(?: programming| basics| please| in telugu| in english| to me)?$",in:q)?.first {
            return .teach(topic:subject,action:.explain)
        }
        if let subject = firstCaptures("^(?:(?:naku|naaku|నాకు) )?" + topicPattern + " (?:explain|teach|gurinchi|ante)(?: (?:chey|cheyyi|cheyi|cheppu|cheppandi|cheyandi|c|chi|jay|enti|చెప్పు|చేయి))?$",in:q)?.first {
            return .teach(topic:subject,action:.explain)
        }
        if q.matches("^(నాకు )?జావా (గురించి చెప్పు|ఎక్స్ప్లెయిన్ చేయి|అంటే ఏంటి)$") {
            return .teach(topic:"java",action:.explain)
        }
        if let m = firstCaptures(#"(?i)^(?:quiz me on|ask me.*about)\s+(.+)$"#, in: text), m.count == 1 {
            return .teach(topic: m[0].words, action: .quiz)
        }
        if let m = firstCaptures(#"(?i)^(?:naaku|naku)\s+(.+?)\s+(?:explain|teach)\s+(?:chey|cheyyi|cheyi|cheppu)$"#, in: text), m.count == 1 {
            return .teach(topic: m[0].words, action: .explain)
        }
        if let m = firstCaptures(#"(?i)^(.+?)\s+(?:explain|teach)\s+(?:chey|cheyyi|cheyi|cheppu)$"#, in: text), m.count == 1 {
            return .teach(topic: m[0].words, action: .explain)
        }
        if let m = firstCaptures(#"(?i)^(?:explain|teach me|teach|learn)\s+(?:about\s+)?(.+?)(?:\s+with\s+.*)?$"#, in: text), m.count == 1 {
            let topic = m[0].words
            if !topic.matches("\\b(selected file|this code|my code|screen)\\b") {
                return .teach(topic: topic, action: .explain)
            }
        }
        return nil
    }

    static func firstCaptures(_ pattern: String, in text: String) -> [String]? {
        guard let regex = try? NSRegularExpression(pattern: pattern),
              let match = regex.firstMatch(in: text, range: NSRange(text.startIndex..., in: text)) else {
            return nil
        }
        var groups = [String]()
        for idx in 1..<match.numberOfRanges {
            let r = match.range(at: idx)
            if r.location != NSNotFound, let swiftRange = Range(r, in: text) {
                groups.append(String(text[swiftRange]))
            } else {
                groups.append("")
            }
        }
        return groups
    }
}
