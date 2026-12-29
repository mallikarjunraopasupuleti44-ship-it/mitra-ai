import AppKit
import ImageIO
import ScreenCaptureKit
import UniformTypeIdentifiers
import Vision

enum Screen {
    static func captureMainDisplayImage() async throws -> CGImage {
        guard CGPreflightScreenCaptureAccess() || CGRequestScreenCaptureAccess() else {
            throw Problem("Allow Screen Recording in Privacy & Security, then reopen Mitra. No screenshot taken.")
        }
        let share = try await SCShareableContent.excludingDesktopWindows(true, onScreenWindowsOnly: true)
        guard let screen = share.displays.first(where: { $0.displayID == CGMainDisplayID() }) else {
            throw Problem("Main display unavailable.")
        }
        let mine = share.applications.filter { $0.processID == ProcessInfo.processInfo.processIdentifier }
        let filter = SCContentFilter(display: screen, excludingApplications: mine, exceptingWindows: [])
        let config = SCStreamConfiguration()
        config.width = screen.width * 2
        config.height = screen.height * 2
        try Task.checkCancellation()
        return try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: config)
    }

    static func read() async throws -> String {
        let image = try await captureMainDisplayImage()
        return try ocr(image)
    }

    static func saveScreenshot(to directory: URL = Desktop.desktop) async throws -> URL {
        let image = try await captureMainDisplayImage()
        let formatter = DateFormatter()
        formatter.dateFormat = "yyyy-MM-dd_HH-mm-ss"
        let filename = "Mitra Screenshot \(formatter.string(from: Date())).png"
        let dest = directory.appendingPathComponent(filename)
        guard let destination = CGImageDestinationCreateWithURL(dest as CFURL, UTType.png.identifier as CFString, 1, nil) else {
            throw Problem("Could not create PNG destination at \(dest.path).")
        }
        CGImageDestinationAddImage(destination, image, nil)
        guard CGImageDestinationFinalize(destination), FileManager.default.fileExists(atPath: dest.path) else {
            throw Problem("Could not save screenshot file.")
        }
        return dest
    }

    static func ocr(_ image: CGImage) throws -> String {
        let request = VNRecognizeTextRequest()
        request.recognitionLevel = .accurate
        request.usesLanguageCorrection = false
        try VNImageRequestHandler(cgImage: image, options: [:]).perform([request])
        let lines = (request.results ?? []).compactMap { $0.topCandidates(1).first?.string }
        guard !lines.isEmpty else { throw Problem("No readable screen text found.") }
        return String(lines.joined(separator: "\n").prefix(3600))
    }
}
