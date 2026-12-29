import AVFoundation
import Foundation

struct VoiceProfile: Identifiable, Equatable {
    let id: String
    let displayName: String
    let rawName: String
    let language: String
    let qualityLabel: String
    let qualityRank: Int
    let isNaturalOrEnhanced: Bool
    let usesSystemSay: Bool

    var pickerLabel: String {
        "\(displayName) · \(language) (\(qualityLabel))"
    }
}

enum VoiceCatalog {
    private static let friendlyNames: [String: String] = [
        "com.apple.siri.natural.Riya": "Riya (Siri Natural)",
        "com.apple.voice.Aman.premium": "Aman (Premium)",
        "com.apple.voice.Aman": "Aman",
        "com.apple.voice.Tara": "Tara",
        "com.apple.voice.compact.en-IN.Rishi": "Rishi",
        "com.apple.voice.super-compact.en-IN.Rishi": "Rishi (Compact)",
        "com.apple.siri.natural.Martha": "Martha (Siri Natural)",
        "com.apple.voice.compact.te-IN.Geeta": "Geeta (Telugu)"
    ]

    private static let sayCacheLock = NSLock()
    private static var _cachedSayVoices: [VoiceProfile]?

    static var cachedSayVoices: [VoiceProfile] {
        sayCacheLock.lock()
        if let cached = _cachedSayVoices {
            sayCacheLock.unlock()
            return cached
        }
        sayCacheLock.unlock()

        let discovered = discoverSayIndianVoices()
        sayCacheLock.lock()
        if _cachedSayVoices == nil {
            _cachedSayVoices = discovered
        }
        let result = _cachedSayVoices ?? discovered
        sayCacheLock.unlock()
        return result
    }

    private static func discoverSayIndianVoices() -> [VoiceProfile] {
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/bin/say")
        proc.arguments = ["-v", "?"]
        let pipe = Pipe()
        proc.standardOutput = pipe
        proc.standardError = FileHandle.nullDevice
        do {
            try proc.run()
            let data = pipe.fileHandleForReading.readDataToEndOfFile()
            DispatchQueue.global(qos: .utility).async {
                proc.waitUntilExit()
            }
            let text = String(decoding: data, as: UTF8.self)
            var seen = Set<String>()
            var profiles = [VoiceProfile]()
            for line in text.components(separatedBy: .newlines) {
                guard line.contains("en_IN") || line.contains("te_IN") else { continue }
                let parts = line.components(separatedBy: "en_IN")
                let isIN = parts.count >= 2
                let nameRaw: String
                let lang: String
                if isIN {
                    nameRaw = parts[0].clean
                    lang = "en-IN"
                } else {
                    let teParts = line.components(separatedBy: "te_IN")
                    nameRaw = teParts[0].clean
                    lang = "te-IN"
                }
                guard !nameRaw.isEmpty, seen.insert("\(nameRaw)|\(lang)").inserted else { continue }
                let isAman = nameRaw.lowercased().contains("aman")
                let isTara = nameRaw.lowercased().contains("tara")
                let isEnhanced = isAman || isTara
                profiles.append(VoiceProfile(
                    id: "say:\(nameRaw)",
                    displayName: "\(nameRaw) (macOS System)",
                    rawName: nameRaw,
                    language: lang,
                    qualityLabel: isEnhanced ? "Enhanced System" : "System",
                    qualityRank: isAman ? 4 : (isTara ? 3 : 1),
                    isNaturalOrEnhanced: isEnhanced,
                    usesSystemSay: true
                ))
            }
            return profiles
        } catch {
            return []
        }
    }

    static func qualityInfo(_ quality: AVSpeechSynthesisVoiceQuality) -> (String, Int) {
        switch quality {
        case .premium: return ("Premium", 3)
        case .enhanced: return ("Enhanced", 2)
        default: return ("Standard", 1)
        }
    }

    static func profile(for voice: AVSpeechSynthesisVoice) -> VoiceProfile {
        let (qLabel, qRank) = qualityInfo(voice.quality)
        let display = friendlyNames[voice.identifier] ?? (voice.name == "Voice 1" ? "Siri Natural (\(voice.language))" : voice.name)
        return VoiceProfile(
            id: voice.identifier,
            displayName: display,
            rawName: voice.name,
            language: voice.language,
            qualityLabel: qLabel,
            qualityRank: qRank,
            isNaturalOrEnhanced: qRank >= 2 || voice.identifier.contains("natural") || voice.identifier.contains("premium"),
            usesSystemSay: false
        )
    }

    static func availableEnglishVoices() -> [VoiceProfile] {
        let avVoices = AVSpeechSynthesisVoice.speechVoices()
            .filter { $0.language.hasPrefix("en-") }
            .map(profile(for:))
            .sorted { lhs, rhs in
                let lIN = lhs.language == "en-IN" ? 1 : 0
                let rIN = rhs.language == "en-IN" ? 1 : 0
                if lIN != rIN { return lIN > rIN }
                if lhs.qualityRank != rhs.qualityRank { return lhs.qualityRank > rhs.qualityRank }
                return lhs.displayName < rhs.displayName
            }
        let sayIN = cachedSayVoices
            .filter { $0.language == "en-IN" && $0.isNaturalOrEnhanced }
            .sorted { $0.qualityRank > $1.qualityRank }
        return sayIN + avVoices
    }

    static func availableTeluguVoices() -> [VoiceProfile] {
        AVSpeechSynthesisVoice.speechVoices()
            .filter { $0.language.hasPrefix("te") }
            .map(profile(for:))
            .sorted { $0.qualityRank > $1.qualityRank }
    }

    enum ResolvedVoice {
        case avSpeech(AVSpeechSynthesisVoice)
        case systemSay(voiceName: String, profile: VoiceProfile)
    }

    static func resolvePreferredEnglish(selectedID: String) -> ResolvedVoice? {
        if !selectedID.isEmpty {
            if selectedID.hasPrefix("say:") {
                let name = String(selectedID.dropFirst(4))
                if let profile = cachedSayVoices.first(where: { $0.rawName == name }) {
                    return .systemSay(voiceName: name, profile: profile)
                }
            } else if let av = AVSpeechSynthesisVoice(identifier: selectedID) {
                return .avSpeech(av)
            }
        }
        // Prefer the local output path with AVAudioPlayer metering.
        if let aman = cachedSayVoices.first(where: { $0.language == "en-IN" && $0.rawName.lowercased().contains("aman") }) {
            return .systemSay(voiceName: aman.rawName, profile: aman)
        }
        if let tara = cachedSayVoices.first(where: { $0.language == "en-IN" && $0.rawName.lowercased().contains("tara") }) {
            return .systemSay(voiceName: tara.rawName, profile: tara)
        }
        if let directEnhanced = AVSpeechSynthesisVoice.speechVoices().first(where: {
            $0.language == "en-IN" && ($0.quality == .premium || $0.quality == .enhanced)
        }) {
            return .avSpeech(directEnhanced)
        }
        // 3. Fallback to installed AVSpeechSynthesisVoice en-IN
        if let av = preferredEnglishVoice(selectedID: "") {
            return .avSpeech(av)
        }
        return nil
    }

    static func preferredEnglishVoice(selectedID: String) -> AVSpeechSynthesisVoice? {
        if !selectedID.isEmpty, !selectedID.hasPrefix("say:"), let chosen = AVSpeechSynthesisVoice(identifier: selectedID) {
            return chosen
        }
        let preferredOrder = [
            "com.apple.siri.natural.Riya",
            "com.apple.voice.Aman.premium",
            "com.apple.voice.Aman",
            "com.apple.voice.Tara"
        ]
        for id in preferredOrder {
            if let v = AVSpeechSynthesisVoice(identifier: id) { return v }
        }
        if let bestIN = AVSpeechSynthesisVoice.speechVoices()
            .filter({ $0.language == "en-IN" })
            .sorted(by: { $0.quality.rawValue > $1.quality.rawValue }).first {
            return bestIN
        }
        return AVSpeechSynthesisVoice(language: "en-IN") ?? AVSpeechSynthesisVoice(language: "en-US")
    }

    static func preferredTeluguVoice() -> AVSpeechSynthesisVoice? {
        if let best = availableTeluguVoices().first, let v = AVSpeechSynthesisVoice(identifier: best.id) {
            return v
        }
        return AVSpeechSynthesisVoice(language: "te-IN")
    }

    static func capabilityReport(selectedID: String) -> String {
        let activeDesc: String
        switch resolvePreferredEnglish(selectedID: selectedID) {
        case .systemSay(_, let p):
            activeDesc = "\(p.displayName) [\(p.language), \(p.qualityLabel)]"
        case .avSpeech(let v):
            let p = profile(for: v)
            activeDesc = "\(p.displayName) [\(p.language), \(p.qualityLabel)]"
        case nil:
            activeDesc = "Unavailable"
        }
        let te = preferredTeluguVoice().map(profile(for:))
        let teText = te.map { "\($0.displayName) [\($0.language), \($0.qualityLabel)]" } ?? "Not installed"
        return "Active EN-IN: \(activeDesc) • Telugu script: \(teText). Note: macOS limits direct AVSpeechSynthesisVoice enumeration for some Siri/Premium assets in unsigned builds; Mitra uses macOS enhanced system voices offline where installed, and Geeta (te-IN) for Telugu script."
    }
}
