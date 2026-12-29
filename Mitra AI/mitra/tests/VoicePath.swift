import AVFoundation
import AppKit

extension Suite {
    // The same converter, speech gate, recognizer and planner as the live tap.
    static func captureFixture(_ index: Int) throws -> [Float] {
        let file = try AVAudioFile(forReading: URL(fileURLWithPath: "build/voice-fixtures/\(index).wav"))
        let format = file.processingFormat
        guard format.sampleRate == 44100, format.channelCount == 1 else { throw Problem("Unexpected fixture format") }
        let tap = try InputTap(format: format, duration: 8)
        let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: 2048)!
        var remainingSilence = 38
        for i in 0..<250 {
            buffer.frameLength = 2048
            memset(buffer.floatChannelData![0], 0, 2048 * 4)
            if i >= 6 && file.framePosition < file.length {
                try file.read(into: buffer, frameCount: 2048)
            } else if i >= 6 {
                remainingSilence -= 1
                if remainingSilence == 0 { break }
            }
            if let samples = try tap.process(buffer)?.1 { return samples }
        }
        throw Problem("No speech segment for fixture \(index)")
    }

    @MainActor static func voices(launch: Bool) async throws {
        defer { unload_speech() }
        _ = NSApplication.shared
        let expected: [Intent?] = [
            nil, nil, .openApp("WhatsApp"), .openApp("Safari"), .openApp("WhatsApp"), .openApp("Safari"),
            .openApp("VS Code"), .openFolder("downloads"), .teach(topic: "java", action: .explain), .howAreYou,
            nil, nil, nil, nil, nil, .openApp("Calendar")
        ]
        let dir = URL(fileURLWithPath: "build/voice-test-db", isDirectory: true)
        let a = Assistant(directory: dir)
        a.voice.spoken = false
        a.directApps = true
        print("Default audio input", InputDevice.current()?.name ?? "Unavailable")
        var failures = [Int]()
        for index in expected.indices {
            let audio = try captureFixture(index)
            let cmd = [2, 3, 15].contains(index)
            let event = try Recognition.recognize(audio, request: cmd, language: "auto", vocabulary: a.voice.vocab, threshold: 0.76)
            let t = event.transcript
            var ok = false
            switch event {
            case .wake: ok = index < 2
            case .ignored: ok = (10...14).contains(index)
            case .stop: break
            case .command:
                if let wanted = expected[index], IntentEngine.parse(t.text) == [wanted] {
                    ok = true
                    if launch && [2, 3, 4, 5].contains(index), case .openApp(let name) = wanted {
                        guard !t.needsReview else { throw Problem("Uncertain audio \(index) held for review: \(t.text)") }
                        a.voice.fileInput = { _ in nil }
                        a.voice.speechStarted()
                        a.voice.dispatchFinal(t, id: a.voice.utteranceID)
                        for _ in 0..<150 where a.running && a.review == nil { try await Task.sleep(nanoseconds: 50_000_000) }
                        print("Controller", a.turns.last?.text ?? "No result")
                        try expect(
                            a.turns.last?.text.hasPrefix("Opened \(name) · PID ") == true &&
                            NSWorkspace.shared.frontmostApplication?.bundleIdentifier == OpenApplication.known[name],
                            "foreground \(name) from audio \(index)"
                        )
                    }
                }
            }
            print(ok ? "PASS" : "FAIL", index, event, t.needsReview ? "review" : "")
            if !ok { failures.append(index) }
        }
        guard failures.isEmpty else { throw Problem("Audio path failures \(failures)") }
        print("PASS all 16 audio fixtures")
    }
}

extension Suite {
    @MainActor static func conversation() async throws {
        _ = NSApplication.shared
        let a = Assistant(directory: URL(fileURLWithPath: "build/voice-test-db"))
        let v = a.voice
        defer { v.mute(); v.queue.sync { unload_speech() } }
        v.spoken = true
        v.review = false
        a.directApps = true
        var samples = [0, 2, 3]
        var resumed = false
        v.fileInput = { mode in
            if v.busy { return nil }
            if samples.isEmpty { resumed = mode == .followUp; return nil }
            let index = samples.removeFirst()
            guard mode == (index == 0 ? .wake : index == 2 ? .command : .followUp) else { throw Problem("Unexpected input mode \(mode)") }
            print("Reading 44.1 kHz fixture", index, mode)
            return try captureFixture(index)
        }
        let events = v.$phase.removeDuplicates().sink { print("Phase", $0.rawValue) }
        defer { events.cancel() }
        v.enable()
        for _ in 0..<650 where !resumed && v.issue.isEmpty && a.review == nil {
            try await Task.sleep(nanoseconds: 100_000_000)
        }
        print(a.turns.map(\.text), v.issue)
        try expect(v.issue.isEmpty && resumed, "resumed follow-up mode after actual speech callbacks")
        try expect(
            a.turns.count == 4 && a.turns[1].text.contains("Opened WhatsApp") &&
            a.turns[3].text.contains("Opened Safari"),
            "two consecutive voice workflows from files"
        )
        v.mute()
        try expect(!v.active && !v.live && v.phase == .off, "mute clears pending input and background state")
        v.fileInput = { _ in try captureFixture(0) }
        v.enable()
        v.mute()
        try await Task.sleep(nanoseconds: 1_000_000_000)
        try expect(!v.background && v.phase == .off && !v.speaking, "mute invalidates in-flight recognition")
    }
}

extension Suite {
    @MainActor static func handsFree() async throws {
        _ = NSApplication.shared
        let a = Assistant(directory: URL(fileURLWithPath: "build/hands-free-db"))
        let v = a.voice
        defer { v.mute(); v.queue.sync { unload_speech() } }
        v.review = false
        v.spoken = false
        a.draft = "Keyboard work in progress"
        try expect(IntentEngine.parse("Safari open chesi YouTube open chey.") == [.openApp("Safari"), .openYouTube], "Safari and YouTube compound command")
        try expect(IntentEngine.parse("Volume konchem penchu") == [.volume(.up)], "mixed language volume")
        for phrase in ["HEY, MITRA!", "Mithra.", "మిత్రా", "Hey, Meethra"] {
            let t = Transcript(text: Transcript.normalizeIndianEnglishTranscript(phrase), score: 0.9, language: "en", prefixScore: 0.9)
            try expect(t.isWake && OfflineWakeDetector.accepts(t, threshold: 0.76), "wake variation \(phrase)")
        }
        let gate = Gate()
        func feed(_ power: Float, _ count: Int) -> Bool {
            gate.feed(Array(repeating: power, count: count), maxDuration: 20).1 != nil
        }
        try expect(!feed(0.05, 3000) && !feed(0, 16000), "short noise rejected")
        try expect(!feed(0.05, 5000) && !feed(0, 9600) && !feed(0.05, 5000) && !feed(0, 16000), "internal pauses preserved")
        try expect(feed(0, 5000) && gate.flushIfVoiced() == nil, "one extended endpoint")
        gate.reset()
        try expect(feed(0.05, 320000), "20 second bound")
        var chain = [8,17] + Array(repeating: 16, count: 18)
        var done = false
        var delivered = Set<UUID>()
        let next = v.onFinal
        v.onFinal = { event in
            delivered.insert(event.id)
            v.dispatchFinal(event.transcript, id: event.id)
            next?(event)
        }
        v.fileInput = { mode in
            if chain.isEmpty { done = mode == .followUp; return nil }
            let i = chain.removeFirst()
            guard mode == (i == 8 ? .wake : .followUp) else { throw Problem("Unexpected mode \(mode)") }
            return try captureFixture(i)
        }
        v.enable()
        for _ in 0..<1800 where !done && v.issue.isEmpty { try await Task.sleep(nanoseconds: 100_000_000) }
        print("Turns", a.turns.count, "dispatched", delivered.count, "phase", v.phase, v.issue)
        try expect(done && delivered.count == 20 && a.turns.count == 40, "20 consecutive audio commands with duplicate final callbacks suppressed")
        try expect(a.turns[1].author == "Mitra Study" && a.turns[3].author == "Mitra Study", "Java then Continue via speech")
        try expect(a.draft == "Keyboard work in progress", "voice never changes draft")
        v.mute()
        let mock = MockWhatsAppAutomator()
        a.whatsAppAutomator = mock
        a.directApps = true
        a.openAppRunner = { _ in "Test launch only" }
        a.context.lastOpenedApp = "WhatsApp"
        a.send("Sundari chat open chey")
        for _ in 0..<100 where a.running { try await Task.sleep(nanoseconds: 20_000_000) }
        try expect(a.context.lastContact == "Sundari", "verified contact retained for follow-up")
        v.spoken = true
        for i in [19, 18] {
            var returned = false
            v.fileInput = { mode in
                if mode == .confirmation { return try captureFixture(i) }
                returned = mode == .followUp
                return nil
            }
            a.send("Hi ani type chey", voiceID: UUID())
            for _ in 0..<240 where !returned { try await Task.sleep(nanoseconds: 100_000_000) }
            print("Confirmation", v.transcript, v.result, "mock calls", mock.sendCalls)
            try expect(returned && mock.sendCalls == (i == 19 ? 0 : 1), "spoken confirmation fixture \(i) bound to prepared draft in test double")
        }
        v.mute()
    }
}
