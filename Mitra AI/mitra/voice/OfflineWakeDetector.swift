import Foundation

// Independent of the command parser. A rolling probe can only produce a
// standalone wake event. One-shot commands still need a full VAD endpoint.
enum OfflineWakeDetector {
    static func accepts(_ t: Transcript, threshold: Float, corroboratedBy other: Transcript? = nil) -> Bool {
        guard t.addressed else { return false }
        if t.wakeScore >= threshold { return true }
        guard t.isWake, let other, other.isWake else { return false }
        return t.score >= max(0.65, threshold - 0.07) && other.score >= 0.60
    }

    // A near pronunciation can trigger only a greeting. Never turn a
    // phonetic match into a command prefix or discard following words.
    static func standalone(_ a: Transcript, _ b: Transcript, threshold: Float) -> Transcript? {
        func near(_ t: Transcript) -> Bool {
            t.isWake || t.text.words.matches(#"^(?:(?:hey|hi|he|హే) )?(?:m[iɛe]e? ?th? ?r[ao]h?|meeth?raa?|మిత్ర|మిత్రా)$"#)
                || t.text.words.matches(#"^(?:hey|hi) (?:metra|mitrah|meetra|mitro|mitraa|mithra|mitra|me tra|mitha|mitt? ra|మిత్రా?)$"#)
        }
        let strong = [a,b].first { $0.isWake && accepts($0,threshold:threshold) }
        if let strong { return strong }
        guard near(a), near(b), max(a.score,b.score) >= threshold, min(a.score,b.score) >= 0.55 else { return nil }
        let best = a.score >= b.score ? a : b
        return Transcript(text:"Mitra",score:best.score,language:best.language,prefixScore:best.prefixScore)
    }

    // Remove the VAD's long closing pause on a second decode only. Keep
    // enough context around the initial consonant and the last syllable.
    static func speechWindow(_ samples:[Float]) -> [Float] {
        let peak = samples.reduce(Float.zero) { max($0,abs($1)) }
        let gate = max(0.003,peak*0.055)
        guard let start = samples.firstIndex(where:{abs($0)>gate}),
              let end = samples.lastIndex(where:{abs($0)>gate}) else { return samples }
        return Array(samples[max(0,start-1920)..<min(samples.count,end+3840)])
    }

    static func probe(_ samples: [Float], threshold: Float) throws -> Transcript? {
        let t = try Transcript.decode(samples, wake: true, language: "en", vocabulary: "")
        guard t.isWake, accepts(t, threshold: max(0.80, threshold)) else { return nil }
        return t
    }
}
