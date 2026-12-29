import AVFoundation
import Foundation

struct SpeechSegment {
    let text: String
    let isTeluguScript: Bool
    let isQuestion: Bool
    let pauseAfter: TimeInterval
}

enum SpeechPronunciation {
    private static let techReplacements: [(String, String)] = [
        (#"(?i)\bmitra\b"#, "Mithra"),
        (#"(?i)\bwhatsapp\b"#, "Whats App"),
        (#"(?i)\bvs\s*code\b"#, "V S Code"),
        (#"(?i)\bgithub\b"#, "Git Hub"),
        (#"(?i)\blocalhost\b"#, "local host"),
        (#"(?i)\bmacos\b"#, "Mac O S"),
        (#"(?i)\bsqlite\b"#, "S Q Lite"),
        (#"(?i)\bjson\b"#, "Jason"),
        (#"(?i)\bapi\b"#, "A P I"),
        (#"(?i)\bcli\b"#, "C L I"),
        (#"(?i)\bocr\b"#, "O C R"),
        (#"(?i)\bpdf\b"#, "P D F"),
        (#"(?i)\bpid\b"#, "P I D"),
        (#"(?i)\bui\b"#, "U I"),
        (#"(?i)\bcpu\b"#, "C P U"),
        (#"(?i)\bram\b"#, "R A M")
    ]

    private static let teluguRomanPhonetics: [(String, String)] = [
        (#"(?i)\bchesthunna\b"#, "ches-thunna"),
        (#"(?i)\bchesthunnav\b"#, "ches-thunnav"),
        (#"(?i)\bchesanu\b"#, "chesaanu"),
        (#"(?i)\bcheddam\b"#, "ched-dam"),
        (#"(?i)\bcheyyala\b"#, "chey-yaala"),
        (#"(?i)\bcheyyandi\b"#, "chey-yandi"),
        (#"(?i)\bcheyyi\b"#, "chey-yi"),
        (#"(?i)\bkavali\b"#, "kaa-vaali"),
        (#"(?i)\bnaaku\b"#, "naa-ku"),
        (#"(?i)\bnaku\b"#, "naa-ku"),
        (#"(?i)\bchupinchu\b"#, "choo-pinchu"),
        (#"(?i)\bchupisthunna\b"#, "choo-pisthunna"),
        (#"(?i)\bchuddam\b"#, "chood-dam"),
        (#"(?i)\bayindi\b"#, "aa-yindi"),
        (#"(?i)\bpenchu\b"#, "pen-chu"),
        (#"(?i)\btagginchu\b"#, "tag-ginchu"),
        (#"(?i)\bavunu\b"#, "a-vunu"),
        (#"(?i)\bvaddhu\b"#, "vad-dhu"),
        (#"(?i)\bcheppu\b"#, "chep-pu")
    ]

    static func prepareForSpeech(_ raw: String) -> String {
        // Skip fenced code blocks cleanly so raw syntax isn't read aloud character-by-character.
        let blocks = raw.replacingOccurrences(of: "[[", with: "").components(separatedBy: "```")
        let proseOnly = blocks.enumerated()
            .filter { $0.offset % 2 == 0 }
            .map { $0.element }
            .joined(separator: " ")
        var text = proseOnly
            .replacingOccurrences(of: #"[*#`•]+"#, with: " ", options: .regularExpression)
            .replacingOccurrences(of: #"\s+"#, with: " ", options: .regularExpression)
            .clean
        text = String(text.prefix(650)).clean
        for (pattern, replacement) in techReplacements {
            text = text.replacingOccurrences(of: pattern, with: replacement, options: .regularExpression)
        }
        return text
    }

    static func tuneRomanizedTelugu(_ text: String) -> String {
        var tuned = text
        for (pattern, replacement) in teluguRomanPhonetics {
            tuned = tuned.replacingOccurrences(of: pattern, with: replacement, options: .regularExpression)
        }
        return tuned
    }

    static func segment(_ raw: String) -> [SpeechSegment] {
        let prepared = prepareForSpeech(raw)
        guard !prepared.isEmpty else { return [] }

        // Split into natural sentences while keeping punctuation.
        var sentences = [String]()
        var current = ""
        for ch in prepared {
            current.append(ch)
            if ".!?".contains(ch) {
                let trimmed = current.clean
                if !trimmed.isEmpty { sentences.append(trimmed) }
                current = ""
            }
        }
        let leftover = current.clean
        if !leftover.isEmpty { sentences.append(leftover) }

        var segments = [SpeechSegment]()
        for (idx, sentence) in sentences.enumerated() {
            let isLast = idx == sentences.count - 1
            let isQuestion = sentence.hasSuffix("?")
            let hasTelugu = sentence.matches("[ఀ-౿]")
            if !hasTelugu {
                let spoken = tuneRomanizedTelugu(sentence)
                segments.append(SpeechSegment(
                    text: spoken,
                    isTeluguScript: false,
                    isQuestion: isQuestion,
                    pauseAfter: isLast ? 0 : (isQuestion ? 0.24 : 0.17)
                ))
            } else {
                // Split Telugu-script runs vs Latin-script runs so each uses the appropriate voice.
                let pattern = #"([ఀ-౿\s,.;!?]+|[^\u0C00-\u0C7F]+)"#
                if let regex = try? NSRegularExpression(pattern: pattern) {
                    let matches = regex.matches(in: sentence, range: NSRange(sentence.startIndex..., in: sentence))
                    for (mIdx, match) in matches.enumerated() {
                        guard let range = Range(match.range, in: sentence) else { continue }
                        let part = String(sentence[range]).clean
                        guard !part.isEmpty else { continue }
                        let partHasTelugu = part.matches("[ఀ-౿]")
                        let isPartLast = isLast && mIdx == matches.count - 1
                        segments.append(SpeechSegment(
                            text: partHasTelugu ? part : tuneRomanizedTelugu(part),
                            isTeluguScript: partHasTelugu,
                            isQuestion: isQuestion && mIdx == matches.count - 1,
                            pauseAfter: isPartLast ? 0 : 0.08
                        ))
                    }
                }
            }
        }
        return segments
    }
}

enum OptionalNeuralTTS {
    static var binaryURL: URL? {
        let candidates = [
            "/opt/homebrew/bin/piper",
            "/usr/local/bin/piper",
            "/opt/homebrew/bin/sherpa-onnx-offline-tts",
            Store.directory.appendingPathComponent("tts/piper").path
        ]
        return candidates.first { FileManager.default.isExecutableFile(atPath: $0) }
            .map { URL(fileURLWithPath: $0) }
    }

    static var modelURL: URL? {
        let dirs = [
            SpeechAssets.folder.appendingPathComponent("tts"),
            Store.directory.appendingPathComponent("tts")
        ]
        for dir in dirs {
            let items = (try? FileManager.default.contentsOfDirectory(at: dir, includingPropertiesForKeys: nil)) ?? []
            if let onnx = items.first(where: { $0.pathExtension == "onnx" }) {
                return onnx
            }
        }
        return nil
    }

    static var isAvailable: Bool { binaryURL != nil && modelURL != nil }

    static var statusDescription: String {
        if isAvailable, let model = modelURL {
            return "Installed (\(model.lastPathComponent))"
        }
        return "Optional module not installed (using macOS Enhanced Indian-English voices)"
    }
}
