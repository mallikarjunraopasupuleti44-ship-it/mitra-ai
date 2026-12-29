import Foundation

struct Transcript {
    let text: String
    let score: Float
    let language: String
    let prefixScore: Float
    var studyCorroborated = false

    var wakeScore: Float { addressed ? (isWake ? score : prefixScore) : 0 }

    static let wakePrefix = #"^(?:(?:hey |hi |ok |okay |హే )?(?:mith?raa?|మిత్రా?)(?: |$))+"#

    var addressed: Bool { text.words.matches(Self.wakePrefix) }
    var isWake: Bool {
        addressed && text.words.replacingOccurrences(of: Self.wakePrefix, with: "", options: .regularExpression).isEmpty
    }
    var needsReview: Bool { score < 0.78 || !["te", "en"].contains(language) }
    var isStop: Bool {
        ["stop mitra", "mitra stop", "cancel mitra", "mitra aapu"].contains(text.words)
    }

    static func prepare(wake: Bool) throws {
        let model = wake ? "ggml-tiny.en.bin" : "ggml-small.bin"
        let path = SpeechAssets.modelPath(model).path
        guard FileManager.default.isReadableFile(atPath: path), prepare_speech(path) == 0 else {
            throw Problem("Cannot load \(model). Run scripts/setup.sh and reopen Mitra.")
        }
    }

    static func deduplicateRepetitions(_ raw: String) -> String {
        let trimmed = raw.clean
        guard !trimmed.isEmpty else { return trimmed }
        // Collapse repeated sentence/phrase loops produced by Whisper greedy decoding (e.g. "Mitra. Mitra. Mitra.")
        let sentences = trimmed.components(separatedBy: CharacterSet(charactersIn: ".!?"))
            .map(\.clean)
            .filter { !$0.isEmpty }
        if sentences.count >= 2 {
            var unique = [String]()
            for s in sentences {
                if unique.last?.lowercased() != s.lowercased() {
                    unique.append(s)
                }
            }
            if unique.count == 1 && sentences.count >= 2 {
                return unique[0] + "."
            }
            if unique.count < sentences.count {
                return unique.joined(separator: ". ") + "."
            }
        }
        // Collapse identical consecutive 1-3 word phrase loops without punctuation (e.g. "Open Safari Open Safari Open Safari")
        let tokens = trimmed.split(separator: " ").map(String.init)
        if tokens.count >= 4 {
            for span in 1...3 where tokens.count >= span * 2 {
                let first = tokens[0..<span].map { $0.lowercased() }
                var idx = span
                var repeats = 1
                while idx + span <= tokens.count {
                    let slice = tokens[idx..<(idx + span)].map { $0.lowercased() }
                    if slice == first {
                        repeats += 1
                        idx += span
                    } else {
                        break
                    }
                }
                if repeats >= 2 && idx == tokens.count {
                    return tokens[0..<span].joined(separator: " ")
                }
            }
        }
        return trimmed
    }

    static func normalizeIndianEnglishTranscript(_ raw: String) -> String {
        var value = deduplicateRepetitions(raw.clean)
        let substitutions: [(String, String)] = [
            (#"(?i)^(?:hey|hi)[,\s]+(?:meeth?raa?|mith?rah)\b"#, "Hey Mitra"),
            (#"(?i)^(?:he|here|a)\s*[- ]?\s*mith?raa?\b"#, "Hey Mitra"),
            (#"(?i)^(?:hey|hi)\s+mithraa?\b"#, "Hey Mitra"),
            (#"(?i)\bv\.?\s*s\.?\s*code\b"#, "VS Code"),
            (#"(?i)\btype\s*script\b"#, "TypeScript"),
            (#"(?i)\bgit\s*hub\b"#, "GitHub"),
            (#"(?i)\blocal\s*host\b"#, "localhost"),
            (#"(?i)\b(whatsapp|safari|chrome|vs code|finder|terminal|notes|calculator|calendar|folder|project|downloads|volume|reminder)\s+open\s+(?:g|chi|jay)\b"#, "$1 open chey"),
            (#"(?i)\bexplain\s+(?:g|chi)\b"#, "explain chey")
        ]
        for (pattern, replacement) in substitutions {
            value = value.replacingOccurrences(of: pattern, with: replacement, options: .regularExpression)
        }
        return value
    }

    // All decoding and model preparation run on the same serial queue.
    static func decode(_ input: [Float], wake: Bool, language: String, vocabulary: String) throws -> Transcript {
        let url = SpeechAssets.modelPath(wake ? "ggml-tiny.en.bin" : "ggml-small.bin")
        guard FileManager.default.fileExists(atPath: url.path) else {
            throw Problem("Speech model missing. Run scripts/setup.sh and rebuild.")
        }
        var text = [CChar](repeating: 0, count: 8192)
        var lang = [CChar](repeating: 0, count: 16)
        var score: Float = 0, prefixScore: Float = 0
        // Bound gain for quiet headset input. Do not amplify silence.
        let peak = input.reduce(Float.zero) { max($0, abs($1)) }
        let gain = peak >= 0.008 && peak < 0.18 ? min(6, 0.18 / peak) : 1
        let samples = (gain == 1 ? input : input.map { $0 * gain }) + [Float](repeating: 0, count: max(0, 16000 - input.count))
        let count = transcribe(
            url.path, samples, Int32(samples.count), wake ? "en" : language,
            wake ? "Hey Mitra. Mitra. Stop Mitra." : String(vocabulary.prefix(250)),
            &text, 8192, &score, &lang, &prefixScore
        )
        guard count >= 0 else { throw Problem("Whisper could not process this recording.") }
        let value = normalizeIndianEnglishTranscript(String(cString: text))
        return Transcript(text: value, score: score, language: String(cString: lang), prefixScore: prefixScore)
    }
}

enum Recognition {
    case ignored(Transcript)
    case stop(Transcript)
    case wake(Transcript)
    case command(Transcript)

    var transcript: Transcript {
        switch self {
        case .ignored(let t), .stop(let t), .wake(let t), .command(let t): return t
        }
    }

    static func classify(_ t: Transcript, request: Bool, threshold: Float) -> Recognition {
        if t.isStop && t.score >= 0.65 { return .stop(t) }
        if request { return .command(t) }
        guard OfflineWakeDetector.accepts(t, threshold: threshold) else { return .ignored(t) }
        return t.isWake ? .wake(t) : .command(t)
    }

    // Restrict recovery to local curriculum queries. A second pass never
    // grants permission to run an app, alias, workflow or confirmation.
    static func recoverStudy(_ first: Transcript, _ second: Transcript) -> Transcript? {
        let topic = "previous lesson"
        let candidate = IntentEngine.parse(second.text,activeTopic:topic)
        guard candidate.count == 1, case .teach(let name,_) = candidate[0],
              name == topic || Tutor.supportedTopics.contains(name),
              second.language == "en", second.score >= 0.54 else { return nil }
        let source = IntentEngine.parse(first.text,activeTopic:topic)
        guard source == candidate || (source.count == 1 && {
            if case .unsupported = source[0] { return true }
            return false
        }() && name != topic && first.text.words.split(separator:" ").contains(Substring(name)) && second.score >= 0.78) else { return nil }
        var selected = first.score > second.score && source == candidate ? first : second
        selected.studyCorroborated = true
        return selected
    }

    static func recognize(_ samples: [Float], request: Bool, language: String, vocabulary: String, threshold: Float) throws -> Recognition {
        var quickPass: Transcript?
        if !request {
            let quick = try Transcript.decode(samples, wake: true, language: "en", vocabulary: "")
            quickPass = quick
            let event = classify(quick, request: false, threshold: threshold)
            switch event {
            case .wake, .stop: return event
            default: break
            }
            if samples.count <= 44800 && !quick.addressed {
                let clipped = OfflineWakeDetector.speechWindow(samples)
                if clipped.count <= 30400 {
                    let second = try Transcript.decode(clipped,wake:false,language:"en",vocabulary:"Hey Mitra. Mitra.")
                    if let match = OfflineWakeDetector.standalone(quick,second,threshold:threshold) {
                        return .wake(match)
                    }
                    if !second.addressed && !quick.text.words.matches("open|safari|app|code|download|java|whatsapp|volume|remind|project") {
                        return .ignored(second.text.isEmpty ? quick : second)
                    }
                }
            }
            // Tiny English often drops the wake prefix on longer mixed commands.
            // Use the multilingual model only on speech, never on idle frames.
            if !quick.addressed && !quick.text.words.matches("mit(h)?ra|meet|^hey |^hi |open|safari|app|code|download|java|sundari|whatsapp|volume|remind|project") &&
                samples.count < 30000 {
                // A clipped or unfamiliar pronunciation may be missed by tiny.en.
                let second = try Transcript.decode(samples, wake: false, language: "en", vocabulary: "Mitra")
                if second.isWake && OfflineWakeDetector.accepts(second, threshold: threshold) { return .wake(second) }
                return .ignored(quick)
            }
        }
        let hint = "Hey Mitra. Mitra, WhatsApp open chey. Safari open chey. VS Code, Downloads folder, Sundari, Java, cheppu, em chesthunnav?"
        var t = try Transcript.decode(samples, wake: false, language: request ? language : "en",
                                      vocabulary: request ? vocabulary : hint)
        if !request && language != "en" && (language == "te" || !t.addressed || t.score < 0.78) &&
            (quickPass?.addressed == true || t.addressed) {
            let multilingual = try Transcript.decode(samples, wake: false, language: language, vocabulary: vocabulary)
            if multilingual.language == "te" && multilingual.addressed &&
               (language == "te" || multilingual.score > t.score) { t = multilingual }
        }
        if request && language != "te" && t.needsReview {
            let studyHint = "Explain Java. Teach me Python. Swift. Git. Arrays. Java explain chey. Continue. Next lesson. Quiz me."
            let second = try Transcript.decode(OfflineWakeDetector.speechWindow(samples),wake:false,language:"en",vocabulary:studyHint)
            if let lesson = recoverStudy(t,second) { return .command(lesson) }

            // Re-decode the actual audio. Never reinterpret an uncertain app name by substitution.
            let appRequest = t.text.words.matches("^(open|launch) .+") || t.text.lowercased().matches("^open\\s*(varts|varats|whats|what.?s|warts|wats)")
            let alternative = try Transcript.decode(samples, wake: false, language: "en",
                vocabulary: appRequest ? "WhatsApp. Google Chrome. Safari. Open WhatsApp." : hint)
            if alternative.score > t.score && !alternative.needsReview {
                let parsed = IntentEngine.parse(alternative.text)
                if parsed.count == 1 {
                    switch parsed[0] {
                    case .openApp(let name):
                        let agrees = (t.text.words.contains(name.words) && t.text.words.contains("open")) ||
                            (name == "WhatsApp" && t.text.lowercased().matches("^open\\s*(varts|varats|whats|what.?s|warts|wats)\\s*app"))
                        if OpenApplication.known[name] != nil && agrees { t = alternative }
                    case .teach(let topic,_):
                        if !topic.isEmpty && t.text.words.contains(topic.words) && IntentEngine.parse(t.text) == parsed { t = alternative }
                    case .openFolder("downloads"):
                        if t.text.words.contains("download") { t = alternative }
                    default: break
                    }
                }
            }
        }
        if !request, t.isWake, OfflineWakeDetector.accepts(t, threshold: threshold, corroboratedBy: quickPass) {
            return .wake(t)
        }
        return classify(t, request: request, threshold: threshold)
    }
}
