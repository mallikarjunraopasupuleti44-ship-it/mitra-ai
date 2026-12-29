import Foundation

@MainActor final class MitraAudioReactiveController {
    private(set) var inputEnvelope: Float = 0
    private(set) var outputEnvelope: Float = 0
    private(set) var combinedAmplitude: Float = 0
    private(set) var waveformBins: [Float] = Array(repeating: 0, count: 28)

    private var historyAge: Float = 0

    func update(
        micLevel: Float,
        speechLevel: Float,
        micLive: Bool,
        isSpeaking: Bool,
        sensitivity: Float,
        dt: Float,
        reduceMotion: Bool
    ) {
        let rawIn = micLive ? max(0, min(1, (micLevel - 0.015) * sensitivity)) : 0
        let rawOut = isSpeaking ? max(0, min(1, speechLevel * sensitivity)) : 0

        let inRate: Float = rawIn > inputEnvelope ? 22.0 : 8.5
        let outRate: Float = rawOut > outputEnvelope ? 24.0 : 9.0
        inputEnvelope += (rawIn - inputEnvelope) * min(1.0, dt * inRate)
        outputEnvelope += (rawOut - outputEnvelope) * min(1.0, dt * outRate)
        combinedAmplitude = max(inputEnvelope, outputEnvelope)

        if reduceMotion {
            let steady = combinedAmplitude * 0.4
            waveformBins = Array(repeating: steady, count: 28)
            return
        }

        // Mirrored history of actual input RMS or playback metering.
        historyAge += dt
        if historyAge >= 0.033 {
            historyAge.formTruncatingRemainder(dividingBy: 0.033)
            waveformBins = [combinedAmplitude] + waveformBins.dropLast()
        } else {
            waveformBins[0] = max(waveformBins[0], combinedAmplitude)
        }
    }
}
