import AVFoundation
import CoreAudio
import Accelerate

struct InputDevice: Equatable {
    let id: AudioDeviceID
    let name: String

    static func current(output: Bool = false) -> InputDevice? {
        var address = AudioObjectPropertyAddress(
            mSelector: output ? kAudioHardwarePropertyDefaultOutputDevice : kAudioHardwarePropertyDefaultInputDevice,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var id: AudioDeviceID = 0
        var size = UInt32(MemoryLayout.size(ofValue: id))
        guard AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &address, 0, nil, &size, &id) == noErr,
              id != kAudioObjectUnknown else { return nil }
        address.mSelector = kAudioObjectPropertyName
        var name: Unmanaged<CFString>?
        size = UInt32(MemoryLayout.size(ofValue: name))
        guard AudioObjectGetPropertyData(id, &address, 0, nil, &size, &name) == noErr,
              let value = name?.takeRetainedValue() else { return nil }
        return InputDevice(id: id, name: value as String)
    }
}

// A fresh gate belongs to one input tap. No samples leave memory.
final class Gate {
    private(set) var buffer = [Float]()
    private var voiced = 0
    private var quiet = 0
    private var floor: Float = 0.001
    private var recentLevels: [Float] = []
    private var sampleIndex = 0
    private(set) var ended = false

    private let normal: Int
    private let extended: Int
    private var hadPause = false
    init(endpointMS: Int = 800, extendedMS: Int = 1300) {
        normal = min(900, max(700, endpointMS)) * 16
        extended = min(1500, max(1200, extendedMS)) * 16
    }
    var active: Bool { voiced >= 3200 }
    var limit: Int { hadPause || voiced >= 24000 ? extended : normal }
    var progress: Double { active ? min(1, Double(quiet) / Double(limit)) : 0 }

    func reset() {
        hadPause = false
        buffer.removeAll(keepingCapacity: true)
        voiced = 0
        quiet = 0
        ended = false
    }

    func flushIfVoiced() -> [Float]? {
        guard !ended, active, !buffer.isEmpty else { return nil }
        ended = true
        return buffer
    }

    func feed(_ samples: [Float], maxDuration: Int) -> (Float, [Float]?) {
        guard !ended, !samples.isEmpty else { return (0, nil) }
        let level = vDSP.rootMeanSquare(samples)
        // Measure the quiet part of the last few seconds even during sustained
        // input, so fan/room noise cannot hold an utterance open indefinitely.
        if recentLevels.count < 44 { recentLevels.append(level) }
        else { recentLevels[sampleIndex % 44] = level }
        sampleIndex += 1
        if recentLevels.count >= 12 && sampleIndex % 4 == 0 {
            let low = recentLevels.sorted()[recentLevels.count / 5]
            floor = min(0.012, low)
        }
        if level > max(0.0035, floor * 2.35) {
            if active && quiet >= 4000 { hadPause = true }
            voiced += samples.count
            quiet = 0
        } else {
            quiet += samples.count
        }
        buffer += samples
        if !active && quiet > 4000 {
            voiced = 0
            if buffer.count > 4800 { buffer = Array(buffer.suffix(4000)) }
        }
        if buffer.count >= maxDuration * 16000 && !active { reset() }
        if active && (quiet >= limit || buffer.count >= maxDuration * 16000) {
            ended = true
            return (level, buffer)
        }
        return (level, nil)
    }
}

// Kept outside the main actor. The audio callback never touches the UI or calls Whisper.
final class InputTap {
    private let converter: AVAudioConverter
    private let outputFormat: AVAudioFormat
    private let gate: Gate
    private let lock = NSLock()
    let duration: Int
    private var suspended = false
    var paused: Bool {
        get { lock.withLock { suspended } }
        set { lock.withLock { suspended = newValue } }
    }
    var status: (active: Bool, pause: Double, count: Int) {
        lock.withLock { (gate.active, gate.progress, gate.buffer.count) }
    }
    func snapshot() -> [Float] { lock.withLock { gate.buffer } }


    init(format: AVAudioFormat, duration: Int, endpointMS: Int = 800, extendedMS: Int = 1300) throws {
        gate = Gate(endpointMS: endpointMS, extendedMS: extendedMS)
        guard format.sampleRate > 0, format.channelCount > 0,
              let out = AVAudioFormat(standardFormatWithSampleRate: 16000, channels: 1),
              let convert = AVAudioConverter(from: format, to: out) else {
            throw Problem("Invalid input format. Choose a microphone in System Settings → Sound → Input.")
        }
        outputFormat = out
        converter = convert
        self.duration = duration
    }

    func resetGate() {
        lock.withLock { gate.reset() }
    }

    func flush() -> [Float]? {
        lock.withLock { gate.flushIfVoiced() }
    }

    func process(_ input: AVAudioPCMBuffer) throws -> (Float, [Float]?)? {
        guard !paused, input.frameLength > 0 else { return nil }
        guard input.format == converter.inputFormat else {
            throw Problem("Input format changed. Reconnect the mic and retry.")
        }
        let capacity = AVAudioFrameCount(Double(input.frameLength) * 16000 / input.format.sampleRate) + 128
        guard let out = AVAudioPCMBuffer(pcmFormat: outputFormat, frameCapacity: capacity) else {
            throw Problem("Could not allocate the audio buffer.")
        }
        var sent = false, error: NSError?
        let status = converter.convert(to: out, error: &error) { _, status in
            if sent { status.pointee = .noDataNow; return nil }
            sent = true; status.pointee = .haveData; return input
        }
        if let error { throw error }
        guard status != .error else {
            throw Problem("Couldn’t resample the selected microphone. Choose another input.")
        }
        guard out.frameLength > 0, let channel = out.floatChannelData?[0] else { return nil }
        let samples = Array(UnsafeBufferPointer(start: channel, count: Int(out.frameLength)))
        if duration == 0 { return (vDSP.rootMeanSquare(samples), nil) }
        return lock.withLock {
            guard !gate.ended else { return nil }
            return gate.feed(samples, maxDuration: duration)
        }
    }

    func install(_ node: AVAudioInputNode, deliver: @escaping (Result<(Float, [Float]?), Error>) -> Void) throws {
        let handler: AVAudioNodeTapBlock = { [self] input, _ in
            do {
                if let update = try process(input) { deliver(.success(update)) }
            } catch {
                deliver(.failure(error))
            }
        }
        if #available(macOS 27.0, *) {
            try node.__installTap(onBus: 0, bufferSize: 4096, format: converter.inputFormat, error: (), block: handler)
        } else {
            node.installTap(onBus: 0, bufferSize: 4096, format: converter.inputFormat, block: handler)
        }
    }
}
