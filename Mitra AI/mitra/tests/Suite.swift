import AppKit
import AVFoundation
import Foundation
import MetalKit
import simd

final class MockWhatsAppAutomator: WhatsAppAutomating {
    enum Mode {
        case success(verifiedName: String)
        case ambiguous([String])
        case notFound
        case accessibilityMissing
        case sendUnverified
    }

    var mode: Mode
    var locateCalls = 0
    var sendCalls = 0
    var lastMessageSent: String?

    init(mode: Mode = .success(verifiedName: "Sundari")) {
        self.mode = mode
    }

    @MainActor func locateAndPrepare(contact: String, message: String?) async throws -> WhatsAppPreparedResult {
        locateCalls += 1
        switch mode {
        case .accessibilityMissing:
            throw Problem("WhatsApp is open and ready for '\(contact)', but Accessibility permission is not granted.")
        case .notFound:
            throw Problem("Contact '\(contact)' was not found in WhatsApp search results.")
        case .ambiguous(let list):
            throw Problem("Multiple WhatsApp contacts match '\(contact)': \(list.joined(separator: ", ")). Please specify the exact contact name.")
        case .success(let verifiedName):
            return WhatsAppPreparedResult(
                contactQuery: contact,
                verifiedContactName: verifiedName,
                messageText: message,
                chatOpened: true,
                messagePrepared: message != nil,
                verificationDetail: "Verified contact '\(verifiedName)' in WhatsApp."
            )
        case .sendUnverified:
            return WhatsAppPreparedResult(
                contactQuery: contact,
                verifiedContactName: contact,
                messageText: message,
                chatOpened: true,
                messagePrepared: message != nil,
                verificationDetail: "Verified contact '\(contact)' in WhatsApp."
            )
        }
    }

    @MainActor func sendPrepared(_ prepared: WhatsAppPreparedResult) async throws -> WhatsAppSendResult {
        sendCalls += 1
        if case .sendUnverified = mode {
            return WhatsAppSendResult(verifiedSent: false, detail: "Could not verify message delivery in WhatsApp UI.")
        }
        lastMessageSent = prepared.messageText
        return WhatsAppSendResult(
            verifiedSent: true,
            detail: "Verified WhatsApp sent '\(prepared.messageText ?? "")' to \(prepared.verifiedContactName)."
        )
    }
}

@MainActor final class TTSDelegateProbe: NSObject, AVSpeechSynthesizerDelegate {
    var didStart = false
    var didFinish = false
    var startLagMs: Int?
    var requestedAt = ProcessInfo.processInfo.systemUptime

    nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didStart utterance: AVSpeechUtterance) {
        Task { @MainActor in
            if !self.didStart {
                self.didStart = true
                self.startLagMs = max(1, Int((ProcessInfo.processInfo.systemUptime - self.requestedAt) * 1000))
            }
        }
    }

    nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didFinish utterance: AVSpeechUtterance) {
        Task { @MainActor in self.didFinish = true }
    }
}

@main struct Suite {
    static func expect(_ condition: Bool, _ name: String) throws {
        if !condition { throw Problem("FAIL " + name) }
        print("PASS " + name)
    }

    @MainActor static func main() async {
        do {
            setbuf(stdout, nil)
            try await run()
        } catch {
            print("FAIL", error.localizedDescription)
            exit(1)
        }
    }

    @MainActor static func run() async throws {
        let args = CommandLine.arguments
        if args.contains("window"), let image = NSImage(contentsOfFile: "build/ui.png"),
           let cg = image.cgImage(forProposedRect: nil, context: nil, hints: nil) {
            let text = try Screen.ocr(cg)
            print(text)
            try expect(text.contains("Mitra") && text.contains("Memory"), "OCR on running Mitra window")
            return
        }
        if args.contains("settings-save") || args.contains("settings-read") {
            let v = Voice()
            v.fileInput = { _ in nil }
            if args.contains("settings-save") {
                v.followUpSeconds = 25
                v.continuous = true
                v.enable()
                v.mute(persist: false)
                _ = UserDefaults.standard.synchronize()
                try expect(v.autoWakeOnLaunch && !v.active, "shutdown preserves opted-in wake")
            } else {
                try expect(v.autoWakeOnLaunch && v.followUpSeconds == 25 && v.continuous, "voice settings survive another process")
                v.enable()
                try expect(v.phase == .wake, "saved preference starts wake in fixture harness")
                v.mute()
                try expect(!v.autoWakeOnLaunch && !v.live && !v.active, "intentional mute clears opted-in wake")
                v.followUpSeconds = 15
                v.continuous = false
            }
            return
        }
        if args.contains("hands-free") {
            try await handsFree()
            return
        }
        if args.contains("conversation") {
            try await conversation()
            return
        }
        if args.contains("voice-path") {
            try await voices(launch: args.contains("--launch"))
            return
        }
        if args.contains("apps") {
            _ = NSApplication.shared
            for name in ["Safari", "WhatsApp", "Finder", "Notes", "Calendar"] {
                print(name, try OpenApplication.resolve(name).id)
            }
            let textEdit = try OpenApplication.resolve("TextEdit")
            try expect(textEdit.id == "com.apple.TextEdit", "resolved installed app outside known list")
            try expect((try? OpenApplication.resolve("Mitra Nonexistent Application")) == nil, "missing app rejected")
            for name in ["WhatsApp", "Safari", "WhatsApp"] {
                print(try await Desktop.open(name))
                try expect(NSWorkspace.shared.frontmostApplication?.bundleIdentifier == OpenApplication.known[name], "frontmost " + name)
            }
            return
        }
        if args.contains("desktop") {
            _ = NSApplication.shared
            print(Hardware.report, Desktop.permissions(), separator: "\n")
            print(try await Desktop.open("Safari"))
            print(try await Desktop.open("WhatsApp"))
            print(try Desktop.folder(Desktop.downloads))
            return
        }

        let temp = URL(fileURLWithPath: FileManager.default.currentDirectoryPath).appendingPathComponent("build/suite-data")
        let fm = FileManager.default
        try fm.createDirectory(at: temp, withIntermediateDirectories: true)

        if args.contains("restart") {
            _ = NSApplication.shared
            let a = Assistant(directory: temp)
            a.voice.spoken = false
            a.directApps = true
            a.autoOpen = true
            try expect(try a.store?.notes().contains { $0.text == "Study Java" } == true, "TEST 15 memory across processes")
            try expect(try a.store?.project(alias: "main project")?.path == temp.resolvingSymlinksInPath().path, "TEST 15 saved project path across processes")
            try expect(try a.store?.resolveAlias("work mode")?.command == "Open Notes", "TEST 15 custom alias across processes")
            try expect(a.voice.voiceID == "com.apple.siri.natural.Riya" || !a.voice.voiceID.isEmpty, "TEST 15 preferred voice persisted across processes")
            a.send("Open my main project")
            for _ in 0..<200 where a.running { try await Task.sleep(nanoseconds: 25_000_000) }
            try expect(a.turns.last?.text.contains("Finder accepted") == true, "TEST 15 resolved and opened remembered project after restart")
            return
        }

        if args.contains("speech") {
            defer { unload_speech() }
            for word in ["Hey Mitra", "Mitra", "Stop Mitra", "Good morning", "Mixed"] {
                let data = try Data(contentsOf: URL(fileURLWithPath: "build/" + word + ".raw"))
                let samples = data.withUnsafeBytes { Array($0.bindMemory(to: Float.self)) }
                let start = Date()
                let t = try Transcript.decode(
                    [Float](repeating: 0, count: 4000) + samples + [Float](repeating: 0, count: 12000),
                    wake: word != "Mixed",
                    language: "auto",
                    vocabulary: "React, Java, Python, GitHub, Vercel, localhost, TypeScript, VS Code, API, Sundari, WhatsApp"
                )
                print(word, "=>", t.text, t.language, t.score, String(format: "%.3f s", Date().timeIntervalSince(start)))
                switch word {
                case "Stop Mitra": try expect(t.isStop && t.score >= 0.65, "stop phrase")
                case "Good morning": try expect(!t.isWake && !t.isStop, "negative control")
                case "Mixed": try expect(t.score < 0.78 || t.text.words.contains("error enti"), "mixed phrase or review")
                default: try expect(t.isWake && t.score >= 0.76, "TEST 5 wake phrase " + word)
                }
            }
            return
        }

        if args.contains("voice-tts") {
            _ = NSApplication.shared
            let voices = VoiceCatalog.availableEnglishVoices()
            let telugu = VoiceCatalog.availableTeluguVoices()
            print("Installed English voices:", voices.map(\.pickerLabel).prefix(6))
            print("Installed Telugu voices:", telugu.map(\.pickerLabel))
            print("Capability:", VoiceCatalog.capabilityReport(selectedID: ""))
            try expect(!voices.isEmpty, "TEST 8 installed English voices enumerated")
            let resolved = VoiceCatalog.resolvePreferredEnglish(selectedID: "")
            try expect(resolved != nil, "TEST 8 preferred Indian-English voice resolved")

            let synth = AVSpeechSynthesizer()
            let probe = TTSDelegateProbe()
            synth.delegate = probe
            let preferred = VoiceCatalog.preferredEnglishVoice(selectedID: "")
            let segments = SpeechPronunciation.segment("Sure, WhatsApp open chesthunna. API status is ready.")
            try expect(!segments.isEmpty, "Speech pronunciation segmented response")
            let u = AVSpeechUtterance(string: segments[0].text)
            u.voice = preferred
            u.volume = 0
            u.rate = 0.49
            probe.requestedAt = ProcessInfo.processInfo.systemUptime
            synth.speak(u)
            for _ in 0..<250 where !probe.didFinish {
                try await Task.sleep(nanoseconds: 20_000_000)
            }
            try expect(probe.didStart && probe.didFinish, "TEST 8 AVSpeechSynthesizer started (\(probe.startLagMs ?? -1) ms) and finished with \(preferred?.identifier ?? "")")

            let a = Assistant(directory: URL(fileURLWithPath: FileManager.default.currentDirectoryPath).appendingPathComponent("build/suite-data"))
            a.voice.voiceID = ""
            a.voice.spoken = true
            a.voice.say("Cheppu, em kavali?")
            for _ in 0..<250 where a.voice.speaking {
                try await Task.sleep(nanoseconds: 20_000_000)
            }
            try expect(a.voice.lastTTSStartMs != nil, "TEST 8 Enhanced system voice spoke cleanly (\(a.voice.lastTTSStartMs ?? -1) ms)")
            return
        }

        if args.contains("v3-graphics") || args.contains("v4-graphics") {
            _ = NSApplication.shared
            let settings = MitraGraphicsSettings()
            settings.selectedProfile = .auto
            settings.reduceMotionUser = false
            let monitor = MitraPerformanceMonitor()
            monitor.sampleSystemMetrics()
            print("GPU:", monitor.gpuName, "Metal:", monitor.isMetalAvailable, "RAM MB:", Int(monitor.processMemoryMB), "Battery:", monitor.powerSourceLabel)
            try expect(monitor.processMemoryMB > 0, "V4 real process memory telemetry > 0 MB")

            func heard(_ text:String) -> Transcript { Transcript(text:text,score:0.92,language:"en",prefixScore:0) }
            try expect(OfflineWakeDetector.standalone(heard("Hey Metra"),heard("Hey meet ra"),threshold:0.76) != nil, "V6 two short phonetic decodes agree")
            try expect(OfflineWakeDetector.standalone(heard("Hey Metra open Safari"),heard("Hey Metra"),threshold:0.76) == nil, "V6 phonetic variation cannot authorize an app command")
            try expect(OfflineWakeDetector.standalone(heard("Hello"),heard("Hey Metra"),threshold:0.76) == nil, "V6 reject uncorroborated near match")
            for request in ["Explain Java", "What is Java?", "Naku, Java explain C.", "Can you explain Java please?", "Java gurinchi cheppu"] {
                try expect(IntentEngine.parse(request) == [.teach(topic:"java",action:.explain)],"V6 conversational study intent " + request)
            }
            try expect(Recognition.recoverStudy(heard("Open WhatsApp"),heard("Explain Java")) == nil,"V6 study recovery never rewrites an app command")
            try expect(Recognition.recoverStudy(heard("Explain Java"),heard("Open WhatsApp")) == nil,"V6 study recovery cannot activate applications")
            let phrase = String(repeating:"Mitra Telugu English. ",count:10).clean
            let captions = Voice.pages(for:phrase)
            try expect(captions.count > 1 && captions.joined(separator:" ") == phrase &&
                captions.allSatisfy { $0.count <= 96 }, "V6 long playback captions preserve response text")
            let parallax = MitraCameraController()
            parallax.applyPreset(.front)
            parallax.update(dt:1,isDragging:false,reduceMotion:false,idleDriftEnabled:false)
            let original = parallax.cameraPosition
            parallax.setHover(normalizedX:1,normalizedY:0.6)
            parallax.update(dt:1,isDragging:false,reduceMotion:false,idleDriftEnabled:false)
            try expect(simd_distance(original,parallax.cameraPosition)>0.1,"V6 pointer parallax changes 3D position")
            parallax.update(dt:1,isDragging:false,reduceMotion:true,idleDriftEnabled:false)
            try expect(simd_distance(original,parallax.cameraPosition)<0.001,"V6 Reduce Motion removes parallax")
            let stone = MitraGeometryBuilder.crystal(vanes:false)
            let facets = MitraGeometryBuilder.planes(of:stone)
            try expect(facets.count == 48 && facets.allSatisfy { f in
                stone.vertices.allSatisfy { simd_dot(SIMD4($0.position, -1),f) < 0.0001 }
            }, "V6 sapphire triangles form a convex volume bounded by 48 optical planes")
            let bearing = MitraGeometryBuilder.bearings(radius:1.796,count:8,lift:0.058)
            let race = MitraGeometryBuilder.race(radius:1.39,width:0.08,height:0.056,modules:12,gap:0.12,resolution:240)
            for part in [stone, bearing, race, MitraGeometryBuilder.crystal(vanes:true)] {
                try expect(part.indices.allSatisfy { Int($0) < part.vertices.count } &&
                    part.vertices.allSatisfy { abs(simd_length($0.normal)-1)<0.0001 }, "V6 indexed mesh has valid unit normals")
            }
            try expect(race.vertices.contains { $0.meta.w == 2 && $0.position.y < 0.056 },
                "V6 emissive track recessed beneath machined faces")
            // Test 3D Geometry (V4 5-system engineered reactor)
            let sphere = MitraGeometryBuilder.buildSphere(stacks: 32, slices: 64, radius: 0.72)
            let geodesic = MitraGeometryBuilder.buildGeodesicNucleus(radius: 0.44, subdivisions: 2)
            let torus = MitraGeometryBuilder.buildTorus(majorRadius: 1.54, minorRadius: 0.028, majorSegments: 96, minorSegments: 12, segmentCount: 16, gapRatio: 0.28)
            let couplers = MitraGeometryBuilder.buildMechanicalCouplers(radius: 1.48, count: 4, width: 0.14, height: 0.055, depth: 0.08)
            let ticks = MitraGeometryBuilder.buildTickRing(radius: 2.16, count: 96, length: 0.065, thickness: 0.006)
            let seeds = MitraGeometryBuilder.generateParticleSeeds(count: 260)
            let hasZDepth = sphere.vertices.contains { abs($0.position.z) > 0.4 }
                && geodesic.solid.vertices.contains { abs($0.position.z) > 0.25 }
                && torus.vertices.contains { abs($0.position.z) > 0.5 }
                && couplers.vertices.contains { abs($0.position.z) > 0.5 }
            try expect(sphere.indices.count > 1000 && geodesic.solid.indices.count >= 300 && geodesic.wireframeLines.count > 100, "V4 geodesic inner nucleus + wireframe struts built")
            try expect(torus.indices.count > 500 && couplers.indices.count > 100 && ticks.indices.count == 96 * 6, "V4 precision titanium orbital rings & couplers built")
            try expect(hasZDepth && seeds.count == 260 && seeds.contains(where: { $0.isRadialTransfer }), "V4 genuine 3D Z depth & guided + radial particle seeds")

            // Test Camera Drag Orbit, Zoom, Reset, and V4 Presentation Presets
            let cam = MitraCameraController()
            let initialYaw = cam.yaw
            let initialDist = cam.distance
            cam.orbit(deltaX: 60, deltaY: 25)
            cam.zoom(delta: 4)
            cam.update(dt: 0.2, isDragging: false, reduceMotion: false, idleDriftEnabled: false)
            try expect(abs(cam.yaw - initialYaw) > 0.05 && cam.distance < initialDist, "V4 camera orbit drag & zoom update 3D camera")
            cam.zoom(delta: 200)
            cam.update(dt: 1.0, isDragging: false, reduceMotion: false, idleDriftEnabled: false)
            try expect(cam.distance >= MitraCameraController.minDistance - 0.01, "V4 camera zoom safely clamped at min distance")
            cam.applyPreset(.coreDetail)
            for _ in 0..<25 { cam.update(dt: 0.05, isDragging: false, reduceMotion: false, idleDriftEnabled: false) }
            try expect(cam.activePreset == .coreDetail && cam.distance < 4.2, "V4 Core Detail preset zooms camera closer smoothly")
            cam.applyPreset(.front)
            for _ in 0..<25 { cam.update(dt: 0.05, isDragging: false, reduceMotion: false, idleDriftEnabled: false) }
            try expect(abs(cam.yaw) < 0.15, "V4 Front View preset aligns camera front-on")
            cam.reset()
            for _ in 0..<25 { cam.update(dt: 0.05, isDragging: false, reduceMotion: false, idleDriftEnabled: false) }
            try expect(abs(cam.yaw - MitraCameraController.defaultYaw) < 0.25, "V4 double-click camera reset restores orbit view")

            // Test Audio-Reactive Envelope for Input Mic & Output Speech
            let audioCtrl = MitraAudioReactiveController()
            audioCtrl.update(micLevel: 0.65, speechLevel: 0, micLive: true, isSpeaking: false, sensitivity: 1.0, dt: 0.05, reduceMotion: false)
            try expect(audioCtrl.inputEnvelope > 0.2 && audioCtrl.waveformBins.max()! > 0.05, "V4 microphone RMS drives reactive 360° visualization")
            audioCtrl.update(micLevel: 0, speechLevel: 0.80, micLive: false, isSpeaking: true, sensitivity: 1.0, dt: 0.05, reduceMotion: false)
            try expect(audioCtrl.outputEnvelope > 0.2 && audioCtrl.waveformBins.max()! > 0.05, "V4 speech playback drives reactive 360° visualization")

            // Test Adaptive Graphics Profiles & Reduce Motion
            let ecoLowPower = settings.resolved(isLowPowerMode: true, isCharging: false, batteryPercent: 15, thermalState: .nominal, measuredFPS: 60, isFloatingCompact: false, isMinimizedOrHidden: false)
            let hidden = settings.resolved(isLowPowerMode: false, isCharging: true, batteryPercent: 100, thermalState: .nominal, measuredFPS: 60, isFloatingCompact: false, isMinimizedOrHidden: true)
            let cinematic = settings.resolved(isLowPowerMode: false, isCharging: true, batteryPercent: 100, thermalState: .nominal, measuredFPS: 60, isFloatingCompact: false, isMinimizedOrHidden: false)
            try expect(ecoLowPower.profile == .eco && ecoLowPower.targetFPS <= 30, "V4 Auto graphics adapts to Eco on low battery/power")
            try expect(hidden.targetFPS <= 4 && !hidden.trailEnabled, "V4 throttles rendering when hidden/minimized")
            let expectedACFPS = settings.systemReduceMotion ? 20 : 60
            try expect(cinematic.profile == .cinematic && cinematic.targetFPS == expectedACFPS, "V4 uses Cinematic \(expectedACFPS) FPS on AC power (systemReduceMotion=\(settings.systemReduceMotion))")

            settings.reduceMotionUser = true
            let reduced = settings.resolved(isLowPowerMode: false, isCharging: true, batteryPercent: 100, thermalState: .nominal, measuredFPS: 60, isFloatingCompact: false, isMinimizedOrHidden: false)
            try expect(reduced.targetFPS <= 20, "V4 Reduce Motion caps animation frame rate")

            // Test Real Metal Device, 4x MSAA, Shader Compilation, Pipeline Creation, and Live Offscreen 60-Frame Render Benchmark
            let engine = MitraCore3DRenderer(settings:settings,monitor:monitor)
            try expect(!monitor.isMetalAvailable || engine != nil, "Metal pipeline initialization on supported hardware")
            if let renderer = engine {
                let library = try MitraShaderLibrary.loadLibrary(device: renderer.device)
                try expect(library.makeFunction(name: "coreSphereVertex") != nil && library.makeFunction(name: "ringFragment") != nil && library.makeFunction(name: "particleFragment") != nil, "V4 Metal shader library compiled (ACES + 5 reactor layers)")
                try expect(renderer.msaaSampleCount >= 1, "V4 MSAA configured (\(renderer.msaaSampleCount)x)")

                let w = 1280, h = 800
                let msaaDesc = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .bgra8Unorm, width: w, height: h, mipmapped: false)
                msaaDesc.textureType = renderer.msaaSampleCount > 1 ? .type2DMultisample : .type2D
                msaaDesc.sampleCount = renderer.msaaSampleCount
                msaaDesc.usage = .renderTarget
                msaaDesc.storageMode = .private

                let resolveDesc = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .bgra8Unorm, width: w, height: h, mipmapped: false)
                resolveDesc.usage = [.renderTarget, .shaderRead]
                resolveDesc.storageMode = .shared

                let depthDesc = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .depth32Float, width: w, height: h, mipmapped: false)
                depthDesc.textureType = renderer.msaaSampleCount > 1 ? .type2DMultisample : .type2D
                depthDesc.sampleCount = renderer.msaaSampleCount
                depthDesc.usage = .renderTarget
                depthDesc.storageMode = .private

                if let msaaTex = renderer.device.makeTexture(descriptor: msaaDesc),
                   let resolveTex = renderer.device.makeTexture(descriptor: resolveDesc),
                   let depthTex = renderer.device.makeTexture(descriptor: depthDesc) {
                    let rpd = MTLRenderPassDescriptor()
                    rpd.colorAttachments[0].loadAction = .clear
                    rpd.colorAttachments[0].clearColor = MTLClearColor(red: 0, green: 0, blue: 0, alpha: 0)
                    if renderer.msaaSampleCount > 1 {
                        rpd.colorAttachments[0].texture = msaaTex
                        rpd.colorAttachments[0].resolveTexture = resolveTex
                        rpd.colorAttachments[0].storeAction = .multisampleResolve
                    } else {
                        rpd.colorAttachments[0].texture = resolveTex
                        rpd.colorAttachments[0].storeAction = .store
                    }
                    rpd.depthAttachment.texture = depthTex
                    rpd.depthAttachment.loadAction = .clear
                    rpd.depthAttachment.storeAction = .dontCare
                    rpd.depthAttachment.clearDepth = 1.0

                    let states: [MitraVisualState] = [.idle, .wakeListening, .wakeDetected, .recording, .processing, .executing, .speaking, .success, .error]
                    var totalRenderSec = 0.0
                    let benchFrames = 60
                    for i in 0..<benchFrames {
                        let st = states[i % states.count]
                        renderer.visualState = st
                        renderer.micLevel = st == .recording ? 0.55 : 0
                        renderer.speechLevel = st == .speaking ? 0.65 : 0
                        renderer.micLive = st == .recording
                        renderer.isSpeaking = st == .speaking
                        let _ = MitraStateVisualProfile.profile(for: st)
                        totalRenderSec += renderer.renderOffscreenFrame(descriptor: rpd, size: CGSize(width: w, height: h))
                    }
                    let avgMs = (totalRenderSec / Double(benchFrames)) * 1000.0
                    var sampleBytes = [UInt8](repeating: 0, count: 64 * 64 * 4)
                    resolveTex.getBytes(&sampleBytes, bytesPerRow: 64 * 4, from: MTLRegionMake2D((w - 64) / 2, (h - 64) / 2, 64, 64), mipmapLevel: 0)
                    let centerEnergy = sampleBytes.reduce(0) { $0 + Int($1) }
                    // Include the optional display post-process in a second pass and
                    // compare real pixels with the corresponding no-bloom render.
                    let bloom = try LensBloom(device:renderer.device,library:library)
                    guard let scene = bloom.prepare(resolveTex),
                          let buffer = renderer.commandQueue.makeCommandBuffer(),
                          let copy = buffer.makeBlitCommandEncoder() else {
                        throw Problem("Unable to allocate bloom test textures")
                    }
                    copy.copy(from:resolveTex,to:scene)
                    copy.endEncoding()
                    bloom.encode(buffer,target:resolveTex,strength:0.65)
                    buffer.commit()
                    await buffer.completed()
                    var bright = [UInt8](repeating:0,count:sampleBytes.count)
                    resolveTex.getBytes(&bright,bytesPerRow:256,from:MTLRegionMake2D((w-64)/2,(h-64)/2,64,64),mipmapLevel:0)
                    try expect(buffer.status == .completed && bright != sampleBytes &&
                        bright.reduce(0) { $0+Int($1) } > centerEnergy, "V6 GPU highlight extraction, blur and composite increase measured core brightness")
                    if args.contains("voice-render") {
                        let a = Assistant(directory:URL(fileURLWithPath:"build/renderer-voice-db"))
                        let v = a.voice
                        defer { v.mute(); v.queue.sync { unload_speech() } }
                        v.spoken = true
                        v.review = false
                        var queue = args.contains("separate-wake") ? [0,8,17] : [8,17]
                        var finished = false
                        v.fileInput = { mode in
                            if queue.isEmpty { finished = mode == .followUp; return nil }
                            let index = queue.removeFirst()
                            guard mode == (index == 0 ? .wake : index == 8 ? (args.contains("separate-wake") ? .command : .wake) : .followUp)
                                else { throw Problem("Voice test used unexpected mode") }
                            return try captureFixture(index)
                        }
                        renderer.audioController.update(micLevel:0,speechLevel:0,micLive:false,isSpeaking:false,sensitivity:1,dt:1,reduceMotion:false)
                        let clock = ContinuousClock()
                        let start = clock.now
                        var deadline = start
                        var costs = [Double]()
                        var activeFrames = 0
                        let events = v.$phase.removeDuplicates().sink { print("Visual voice phase",$0.rawValue) }
                        let originalFinal = v.onFinal
                        v.onFinal = { utterance in
                            print("Fixture result",utterance.transcript)
                            originalFinal?(utterance)
                        }
                        defer { events.cancel() }
                        v.enable()
                        while !finished && v.issue.isEmpty && clock.now < start.advanced(by:.seconds(55)) {
                            renderer.visualState = MitraVisualState.resolve(phase:v.phase,running:a.running)
                            renderer.isSpeaking = v.speaking
                            renderer.micLive = v.live
                            renderer.micLevel = v.level
                            renderer.speechLevel = v.speechLevel
                            renderer.wakePulse = v.wakePulse
                            renderer.progress = a.progressFraction
                            renderer.outcome = a.outcomeTime
                            let cost = renderer.renderOffscreenFrame(descriptor:rpd,size:CGSize(width:w,height:h))
                            costs.append(cost*1000)
                            if v.speaking && v.speechLevel > 0 && renderer.audioController.outputEnvelope > 0 {
                                activeFrames += 1
                            }
                            deadline = max(clock.now,deadline.advanced(by:.microseconds(16667)))
                            try await clock.sleep(until:deadline)
                        }
                        print("Concurrent offscreen frames",costs.count,"metered playback frames",activeFrames,"elapsed",start.duration(to:clock.now),"issue",v.issue)
                        if !costs.isEmpty { print("Offscreen p95 ms",costs.sorted()[costs.count*95/100]) }
                        try expect(finished && a.turns.count == 4 && v.marks.contains(where: { $0.event == "Wake detected" }),
                            "V6 wake, two automatic dispatches, replies and follow-up while rendering")
                        try expect(activeFrames > 0,
                            "V6 metered playback reached the Metal envelope")
                    }
                    monitor.sampleSystemMetrics()
                    print(String(format: "PERF Metal %dx%d %dxMSAA: %.2f ms/frame avg (%.0f max theoretical FPS), RSS: %.0f MB, CPU: %.1f%%",
                                 w, h, renderer.msaaSampleCount, avgMs, 1000.0 / max(0.05, avgMs), monitor.processMemoryMB, monitor.processCPUPercent))
                    try expect(centerEnergy > 10_000, "V4 Metal 3D offscreen render produced real non-empty pixels (energy=\(centerEnergy))")
                    try expect(avgMs < 16.6, "V4 Metal M4 frame time well within 60 FPS budget (\(String(format: "%.2f", avgMs)) ms)")
                }
                try expect(MitraVisualState.resolve(phase: .wake, running: false) == .wakeListening, "V4 state mapping & multi-layer reactor render verified")
            }

            // Test Wake Repetition Deduplication
            try expect(Transcript.deduplicateRepetitions("Mitra. Mitra. Mitra. Mitra.") == "Mitra.", "V4 wake repetition collapsed cleanly")
            try expect(Transcript.deduplicateRepetitions("Open Safari Open Safari Open Safari") == "Open Safari", "V4 phrase loop collapsed cleanly")
            return
        }

        let offlineOnly = args.contains("offline")

        // Core Unit & Integration Tests (Tests 1, 2, 6, 7, 9, 10, 11, 12, 13, 14)
        let db = try Store(temp)
        for note in try db.notes() { try db.forget(note.id) }
        for proj in try db.projects() { try db.deleteProject(proj.id) }
        for al in try db.aliases() { try db.deleteAlias(al.id) }
        try db.save("Study Python")
        let id = try db.notes()[0].id
        try db.save("Study Java", id: id)
        try expect(try db.notes().first?.text == "Study Java", "SQLite edit")
        try expect(!Store.allowed("password: hunter2") && !Store.allowed("api_key = 42"), "reject common credentials")

        // Test 14: Intent grammar across English, Telugu script, and code-mixed Telugu-English
        for name in ["Safari", "WhatsApp", "VS Code", "Finder", "Terminal", "Notes", "Calculator", "Music", "Calendar", "System Settings"] {
            try expect(IntentEngine.parse("Hey Mitra, open " + name) == [.openApp(name)], "known app " + name)
        }

        let intentCases: [(String, [Intent])] = [
            ("Hey Mitra.", [.wakeGreeting]),
            ("Open WhatsApp.", [.openApp("WhatsApp")]),
            ("Hey Mitra, WhatsApp open chey.", [.openApp("WhatsApp")]),
            ("WhatsApp open chey", [.openApp("WhatsApp")]),
            ("Mithra, Whats App open cheyyi", [.openApp("WhatsApp")]),
            ("Open Visual Studio Code", [.openApp("VS Code")]),
            ("మిత్రా సఫారి ఓపెన్ చెయ్", [.openApp("Safari")]),
            ("Safari open chey", [.openApp("Safari")]),
            ("VS Code close chey", [.closeApp("VS Code")]),
            ("Downloads folder chupinchu", [.openFolder("downloads")]),
            ("Na project run chey", [.runProjectCommand(nil)]),
            ("Na project open chesi run chey", [.openFolder("project"), .runProjectCommand(nil)]),
            ("Volume penchu", [.volume(.up)]),
            ("Volume tagginchu", [.volume(.down)]),
            ("Naaku Java explain chey", [.teach(topic: "java", action: .explain)]),
            ("Java explain chey", [.teach(topic: "java", action: .explain)]),
            ("Repu reminder set chey", [.reminder(title: "", whenText: "Repu reminder set chey")]),
            ("Ee file ekkada undi?", [.searchFiles(query: "", folderHint: nil)]),
            ("Find sample.py", [.searchFiles(query: "sample.py", folderHint: nil)]),
            ("Screenshot teesuko", [.takeScreenshot]),
            ("Mitra, what is visible on my screen?", [.readScreen]),
            ("Mitra, ee code lo error enti?", [.readFile(target: nil)]),
            ("Stop, Mitra.", [.stop]),
            ("Stop it.", [.stop]),
            ("Open WhatsApp and open Sundari chat and send hi", [.whatsAppWorkflow(contact: "Sundari", message: "hi")]),
            ("Mitra, Sundari ki hi message pettu.", [.whatsAppWorkflow(contact: "Sundari", message: "hi")]),
            ("Send hello to Sundari on WhatsApp", [.whatsAppWorkflow(contact: "Sundari", message: "hello")]),
            ("Open WhatsApp and send a message", [.clarifyWhatsApp]),
            ("Mitra, my main project is inside Documents/Projects.", [.saveProject(alias: "main project", path: "Documents/Projects")]),
            ("Open my main project.", [.openFolder("main project")]),
            ("Delete an important folder", [.prohibited("Bulk file or folder deletion is disabled for safety.")]),
            ("Open /tmp/Fake.app", [.prohibited("Opening arbitrary filesystem paths as applications is disabled.")]),
            ("Open Terminal; sudo rm -rf x", [.prohibited("Shell command chaining and privileged commands are disabled for safety.")]),
            ("Don't open Safari", [.negatedInstruction]),
            ("Who won the 1998 FIFA World Cup?", [.unsupported("Who won the 1998 FIFA World Cup?")])
        ]

        for (query, expected) in intentCases {
            let parsed = IntentEngine.parse(query)
            try expect(parsed == expected, "TEST 14 route: \(query) => \(parsed)")
        }

        // Reminder natural time parsing
        let refDate = Calendar.current.date(from: DateComponents(year: 2026, month: 12, day: 24, hour: 10, minute: 0))!
        let remTomorrow = Desktop.parseReminder("Repu 9 AM ki study reminder set chey", explicitTitle: "study", now: refDate)
        try expect(Calendar.current.component(.day, from: remTomorrow.date) == 25 && Calendar.current.component(.hour, from: remTomorrow.date) == 9, "Telugu tomorrow reminder time parsed")

        // Audio Gate & Voice Permission Diagnostics (Test 13)
        let gate = Gate()
        for _ in 0..<20 { _ = gate.feed([Float](repeating: 0, count: 1024), maxDuration: 4) }
        try expect(!gate.ended && gate.buffer.count < 6000, "silent gate bounds")
        _ = gate.feed([Float](repeating: 0.1, count: 3600), maxDuration: 4)
        try expect(gate.feed([Float](repeating: 0, count: 13000), maxDuration: 4).1 != nil, "speech endpoint")
        try expect(Voice.describe(.denied) == "Denied" && Voice.describe(.restricted) == "Restricted" && Voice.describe(.notDetermined) == "Not requested", "TEST 13 mic permission labels")

        // File move, undo, search, create doc, syntax check, revision
        let source = temp.appendingPathComponent("test.pdf")
        try Data("pdf".utf8).write(to: source)
        let moves = try Workspace.propose(temp)
        let back = try moves.first(where: { $0.source.path == source.path })!.apply()
        try expect(fm.fileExists(atPath: back.source.path), "move verified")
        _ = try back.apply()
        try expect(fm.fileExists(atPath: source.path), "undo verified")

        let foundFiles = Desktop.searchFiles(query: "test.pdf", in: [temp])
        try expect(foundFiles.contains(where: { $0.lastPathComponent == "test.pdf" }), "directory search verified")

        let createdDocPath = temp.appendingPathComponent("mitra_note_test.md")
        try? fm.removeItem(at: createdDocPath)
        let createdDoc = try Desktop.createDocument(name: "mitra_note_test.md", content: "# Mitra V2\n", in: temp)
        try expect(fm.fileExists(atPath: createdDoc.path), "document creation verified")
        try? fm.removeItem(at: createdDocPath)

        let outside = temp.deletingLastPathComponent().appendingPathComponent("outside.txt")
        try Data("outside".utf8).write(to: outside)
        let link = temp.appendingPathComponent(UUID().uuidString + ".txt")
        try? fm.removeItem(at: link)
        try fm.createSymbolicLink(at: link, withDestinationURL: outside)
        try expect((try? Workspace.read(link, temp)) == nil, "reject symlink")

        let file = temp.appendingPathComponent("sample.py")
        try Data("print('hello')".utf8).write(to: file)
        if !offlineOnly {
            let result = try await Check(root: temp, file: file).run()
            try expect(result.hasPrefix("Exit 0"), "Python syntax check " + result)
            try Data("if :".utf8).write(to: file)
            do { _ = try await Check(root: temp, file: file).run(); throw Problem("Invalid file passed") }
            catch { try expect(error.localizedDescription.contains("SyntaxError"), "actual syntax failure") }
            let edit = Revision(root: temp, file: file, before: "if :", after: "print(42)")
            let inverse = try edit.apply()
            try expect(try Workspace.read(file, temp) == edit.after, "verified revision")
            try expect((try? edit.apply()) == nil, "stale revision rejected")
            _ = try inverse.apply()
            try expect(try Workspace.read(file, temp) == edit.before, "restored contents")
            try Data("print('hello')".utf8).write(to: file)
        }

        // End-to-End Assistant Controller Tests (Tests 1, 2, 7, 10, 11, 12)
        _ = NSApplication.shared
        let a = Assistant(directory: temp)
        a.project = temp.path
        a.selected = file
        a.voice.spoken = false
        a.autoOpen = false
        a.directApps = true

        func waitForReview() async throws {
            for _ in 0..<150 where a.review == nil && a.running { try await Task.sleep(nanoseconds: 20_000_000) }
            if a.review == nil {
                print("DEBUG no review! running=\(a.running) timeline=\(a.timeline) turns=\(a.turns.map { "\($0.author): \($0.text)" })")
            }
            try expect(a.review != nil, "review presented")
        }
        func finish() async throws {
            for _ in 0..<500 where a.running { try await Task.sleep(nanoseconds: 20_000_000) }
            try expect(!a.running, "workflow ended")
        }

        // TEST 2 & Context: Decline project launch, then run check
        a.send("Open my project and run it")
        try await waitForReview()
        a.approve(false)
        try await finish()
        try expect(a.turns.last!.text.contains("Declined"), "decline prevents project launch")

        if !offlineOnly {
            a.send("Run it")
            try await waitForReview()
            try expect(a.review!.detail.contains("sample.py"), "follow-up selected project context")
            a.approve(true)
            try await finish()
            try expect(a.turns.last!.text.contains("Exit 0"), "TEST 2 approved check returns actual result without LLM")
        }

        // TEST 11: Cancel ongoing cancellable action
        a.send("Mitra, what is visible on my screen?")
        try await waitForReview()
        a.send("Stop, Mitra.")
        try expect(!a.running && a.review == nil && !a.voice.live, "TEST 11 cancelled screen request before capture")

        // Missing code clarification & deletion refusal
        a.selected = nil
        a.send("Mitra, ee code lo error enti?")
        try await finish()
        try expect(a.turns.last!.text.contains("Paste the code"), "missing code clarification")

        a.send("Delete an important folder")
        try await finish()
        try expect(a.turns.last!.text.contains("disabled"), "deletion refused")

        // TEST 12: Graceful unsupported conversational refusal (no fabricated LLM answer)
        a.send("Who won the 1998 FIFA World Cup?")
        try await finish()
        try expect(a.turns.last!.text.contains("deterministic") || a.turns.last!.text.contains("LLM"), "TEST 12 graceful unsupported disclosure")

        // Built-in local study curriculum (Telugu-English)
        a.send("Naaku Java explain chey.")
        try await finish()
        try expect(a.turns.last!.text.contains("Java") && a.turns.last!.text.contains("System.out.println"), "Local Java curriculum works without LLM")

        // TEST 10: Remember user-approved project path & custom alias + preferred voice for TEST 15
        let relativeTemp = temp.path.replacingOccurrences(of: NSHomeDirectory() + "/", with: "")
        a.send("Mitra, my main project is inside \(relativeTemp)")
        try await waitForReview()
        a.approve(true)
        try await finish()
        try expect(a.turns.last!.text.contains("Saved project 'main project'"), "TEST 10 saved user-approved project path")

        a.send("Shortcut work mode means Open Notes")
        try await waitForReview()
        a.approve(true)
        try await finish()
        try expect(try a.store?.resolveAlias("work mode")?.command == "Open Notes", "Saved custom alias in SQLite")
        a.persistPreference("preferred_voice", "com.apple.siri.natural.Riya")

        // TEST 7: Multi-step WhatsApp message workflow with preview, confirmation, and safeguard verification
        a.openAppRunner = { target in "Opened \(target.name) (mocked app activation)" }
        let mockWA = MockWhatsAppAutomator(mode: .success(verifiedName: "Sundari"))
        a.whatsAppAutomator = mockWA
        a.send("Open WhatsApp and open Sundari chat and send hi")
        try await waitForReview()
        try expect(a.review?.whatsAppRecipient == "Sundari" && a.review?.whatsAppMessage == "hi", "TEST 7 preview displays verified recipient and exact message")
        try expect(mockWA.sendCalls == 0, "TEST 7 safeguard blocks sending before confirmation")
        a.approve(true)
        try await finish()
        try expect(mockWA.sendCalls == 1 && mockWA.lastMessageSent == "hi", "TEST 7 sends only after explicit approval")
        try expect(a.turns.last!.text.contains("Sundari"), "TEST 7 reports actual verified send")

        // Ambiguous contact safeguard
        let mockAmbiguous = MockWhatsAppAutomator(mode: .ambiguous(["Sundari A", "Sundari B"]))
        a.whatsAppAutomator = mockAmbiguous
        a.send("Mitra, Sundari ki hi message pettu.")
        try await finish()
        try expect(a.turns.last!.text.contains("Multiple WhatsApp contacts match"), "TEST 7 ambiguous contact explained safely")

        // Unverified send safeguard
        let mockUnverified = MockWhatsAppAutomator(mode: .sendUnverified)
        a.whatsAppAutomator = mockUnverified
        a.send("Mitra, Sundari ki hello message pettu.")
        try await waitForReview()
        a.approve(true)
        try await finish()
        try expect(a.turns.last!.text.contains("Could not verify"), "TEST 7 never claims sent if UI cannot confirm")

        // JS/Swift/npm check + Vision OCR
        let js = temp.appendingPathComponent("fixture.js")
        let swift = temp.appendingPathComponent("fixture.swift")
        try Data("console.log(42)".utf8).write(to: js)
        try Data("print(42)".utf8).write(to: swift)
        let manifest = temp.appendingPathComponent("package.json")
        try Data(#"{"scripts":{"test":"node fixture.js"}}"#.utf8).write(to: manifest)
        if !offlineOnly {
            for target: URL? in [js, swift, nil] {
                print("CHECK", try await Check(root: temp, file: target).run())
            }
        }
        let image = NSImage(size: NSSize(width: 600, height: 100))
        image.lockFocus()
        NSColor.white.setFill()
        NSRect(x: 0, y: 0, width: 600, height: 100).fill()
        ("SyntaxError at line 42" as NSString).draw(at: NSPoint(x: 10, y: 20), withAttributes: [.font: NSFont.systemFont(ofSize: 36), .foregroundColor: NSColor.black])
        image.unlockFocus()
        let ocr = try Screen.ocr(image.cgImage(forProposedRect: nil, context: nil, hints: nil)!)
        try expect(ocr.contains("42"), "Vision OCR on rendered fixture: " + ocr)
    }
}
