import AppKit
import AVFoundation
import ApplicationServices
import EventKit

struct PermissionReport: Equatable {
    let microphone: String
    let accessibility: Bool
    let screenRecording: Bool
    let reminders: String

    var summary: String {
        """
        Microphone   \(microphone)
        Accessibility   \(accessibility ? "Granted" : "Not granted")
        Screen recording   \(screenRecording ? "Granted" : "Not granted")
        Reminders   \(reminders)
        """
    }
}

enum PermissionEngine {
    static func snapshot() -> PermissionReport {
        let mic = AVCaptureDevice.authorizationStatus(for: .audio)
        let rem = EKEventStore.authorizationStatus(for: .reminder)
        let labels = ["Not requested", "Restricted", "Denied", "Granted", "Write only"]
        return PermissionReport(
            microphone: labels[min(max(mic.rawValue, 0), labels.count - 1)],
            accessibility: AXIsProcessTrusted(),
            screenRecording: CGPreflightScreenCaptureAccess(),
            reminders: labels[min(max(rem.rawValue, 0), labels.count - 1)]
        )
    }

    static func promptAccessibilityIfNeeded() -> Bool {
        if AXIsProcessTrusted() { return true }
        let options = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary
        return AXIsProcessTrustedWithOptions(options)
    }

    static func openPrivacyPane(_ pane: String) {
        if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?\(pane)") {
            NSWorkspace.shared.open(url)
        }
    }

    static func needsUserApproval(step: PlannedStep, directApps: Bool, autoOpen: Bool, standardApp: Bool = false) -> Bool {
        if step.risk == .blocked { return false }
        if step.requiresApproval { return true }
        switch step.action {
        case .openApp:
            return !(directApps && standardApp)
        case .openFolder:
            return !autoOpen
        default:
            return step.risk >= .high
        }
    }
}
