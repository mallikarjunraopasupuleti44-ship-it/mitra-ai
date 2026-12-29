import AppKit
import AudioToolbox
import AVFoundation
import CoreAudio
import EventKit

enum Desktop {
    static let apps = OpenApplication.known
    static var downloads: URL { FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask)[0] }
    static var documents: URL { FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0] }
    static var desktop: URL { FileManager.default.urls(for: .desktopDirectory, in: .userDomainMask)[0] }
    static var home: URL { FileManager.default.homeDirectoryForCurrentUser }

    @MainActor static func open(_ name: String) async throws -> String {
        try await OpenApplication.run(OpenApplication.resolve(name))
    }

    @MainActor static func folder(_ url: URL) throws -> String {
        guard (try? url.resourceValues(forKeys: [.isDirectoryKey]))?.isDirectory == true,
              NSWorkspace.shared.open(url) else {
            throw Problem("Finder could not open \(url.path).")
        }
        return "Finder accepted \(url.path)"
    }

    static func resolveFolder(_ target: String) throws -> URL {
        switch target.lowercased() {
        case "downloads": return downloads
        case "documents": return documents
        case "desktop": return desktop
        case "home": return home
        case "applications": return URL(fileURLWithPath: "/Applications", isDirectory: true)
        default:
            if let safe = Store.resolveSafeDirectory(target) { return safe }
            throw Problem("Folder '\(target)' was not found inside your home directory.")
        }
    }

    static func nextEight(now: Date = Date()) throws -> Date {
        guard let date = Calendar.current.nextDate(after: now, matching: DateComponents(hour: 20, minute: 0, second: 0), matchingPolicy: .nextTime) else {
            throw Problem("Could not calculate 8 PM.")
        }
        return date
    }

    static func parseReminder(_ text: String, explicitTitle: String = "", now: Date = Date()) -> (title: String, date: Date) {
        let lower = text.lowercased()
        let cal = Calendar.current

        // Relative minutes / hours: "in 30 minutes", "in 2 hours"
        if let m = IntentEngine.firstCaptures(#"(?i)in\s+(\d+)\s+(minute|minutes|min|mins|hour|hours|hr|hrs)"#, in: text),
           m.count == 2, let n = Int(m[0]) {
            let unit: Calendar.Component = m[1].lowercased().hasPrefix("h") ? .hour : .minute
            if let date = cal.date(byAdding: unit, value: n, to: now) {
                let cleanTitle = explicitTitle.clean.isEmpty ? "Reminder" : explicitTitle.clean
                return (cleanTitle, date)
            }
        }

        let isTomorrow = lower.contains("tomorrow") || lower.contains("repu")
        var hour = 9
        var minute = 0
        var hasExplicitTime = false

        if let m = IntentEngine.firstCaptures(#"(?i)\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b"#, in: text), !m.isEmpty {
            var h = Int(m[0]) ?? 9
            let minVal = m.count > 1 ? (Int(m[1]) ?? 0) : 0
            let mer = m.count > 2 ? m[2].lowercased() : ""
            if mer == "pm" && h < 12 { h += 12 }
            if mer == "am" && h == 12 { h = 0 }
            hour = h
            minute = minVal
            hasExplicitTime = true
        } else if let m = IntentEngine.firstCaptures(#"(?i)\b(\d{1,2})\s*ki\b"#, in: text), let h = Int(m[0]), (1...23).contains(h) {
            if lower.contains("sayantram") || lower.contains("evening") || lower.contains("night") {
                hour = h < 12 ? h + 12 : h
            } else {
                hour = h
            }
            hasExplicitTime = true
        } else if lower.contains("8 pm") {
            hour = 20
            hasExplicitTime = true
        }

        var date: Date
        if isTomorrow {
            let tomorrow = cal.date(byAdding: .day, value: 1, to: now) ?? now.addingTimeInterval(86400)
            var comps = cal.dateComponents([.year, .month, .day], from: tomorrow)
            comps.hour = hasExplicitTime ? hour : 9
            comps.minute = minute
            comps.second = 0
            date = cal.date(from: comps) ?? tomorrow
        } else if hasExplicitTime {
            date = cal.nextDate(after: now, matching: DateComponents(hour: hour, minute: minute, second: 0), matchingPolicy: .nextTime) ?? now.addingTimeInterval(3600)
        } else {
            date = (try? nextEight(now: now)) ?? now.addingTimeInterval(3600)
        }

        let cleanTitle = explicitTitle.clean.isEmpty ? (lower.contains("study") ? "Study" : "Reminder") : explicitTitle.clean
        return (cleanTitle, date)
    }

    static func remind(_ title: String, _ date: Date) async throws -> String {
        let store = EKEventStore()
        guard date > Date(), !title.clean.isEmpty else {
            throw Problem("Choose a future time and a reminder title.")
        }
        guard try await store.requestFullAccessToReminders(), let calendar = store.defaultCalendarForNewReminders() else {
            throw Problem("Reminders access or a default list is missing. Check Privacy & Security → Reminders.")
        }
        try Task.checkCancellation()
        let r = EKReminder(eventStore: store)
        r.title = title
        r.calendar = calendar
        r.dueDateComponents = Calendar.current.dateComponents([.year, .month, .day, .hour, .minute], from: date)
        r.addAlarm(EKAlarm(absoluteDate: date))
        try store.save(r, commit: true)
        guard store.calendarItem(withIdentifier: r.calendarItemIdentifier) != nil else {
            throw Problem("Saved, but the reminder could not be verified. Check Reminders.")
        }
        return "Scheduled \(title) • \(date.formatted())"
    }

    static func searchFiles(query: String, in folders: [URL], limit: Int = 25) -> [URL] {
        let needle = query.clean.lowercased()
        guard !needle.isEmpty else { return [] }
        let extOnly = needle.hasPrefix("*.") ? String(needle.dropFirst(2)) : (["pdf", "txt", "md", "swift", "py", "js", "png", "jpg", "docx"].contains(needle) ? needle : nil)
        let fm = FileManager.default
        var results = [URL]()
        for root in folders {
            guard let walker = fm.enumerator(
                at: root,
                includingPropertiesForKeys: [.isRegularFileKey, .isSymbolicLinkKey],
                options: [.skipsHiddenFiles, .skipsPackageDescendants]
            ) else { continue }
            for case let url as URL in walker {
                if ["node_modules", "build", "target", "dist", "venv", ".git"].contains(url.lastPathComponent) {
                    walker.skipDescendants()
                    continue
                }
                guard let vals = try? url.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey]),
                      vals.isRegularFile == true, vals.isSymbolicLink == false else { continue }
                let match: Bool
                if let extOnly {
                    match = url.pathExtension.lowercased() == extOnly
                } else {
                    match = url.lastPathComponent.lowercased().contains(needle)
                }
                if match {
                    results.append(url)
                    if results.count >= limit { return results }
                }
            }
        }
        return results
    }

    static func createDocument(name: String, content: String, in folder: URL) throws -> URL {
        let trimmedName = name.clean
        guard !trimmedName.isEmpty,
              !trimmedName.contains("/"),
              !trimmedName.contains("\\"),
              !trimmedName.contains(".."),
              !trimmedName.contains("\0") else {
            throw Problem("Invalid file name.")
        }
        let finalName = trimmedName.contains(".") ? trimmedName : trimmedName + ".txt"
        let root = folder.resolvingSymlinksInPath()
        let target = root.appendingPathComponent(finalName)
        guard !FileManager.default.fileExists(atPath: target.path) else {
            throw Problem("\(finalName) already exists at \(root.path). Choose a new name so nothing is overwritten.")
        }
        try Data(content.utf8).write(to: target, options: .atomic)
        guard FileManager.default.fileExists(atPath: target.path) else {
            throw Problem("File write could not be verified.")
        }
        return target
    }

    static func adjustVolume(_ action: VolumeAction) throws -> String {
        var deviceID = AudioDeviceID(kAudioObjectUnknown)
        var devAddr = AudioObjectPropertyAddress(
            mSelector: kAudioHardwarePropertyDefaultOutputDevice,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var size = UInt32(MemoryLayout<AudioDeviceID>.size)
        guard AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &devAddr, 0, nil, &size, &deviceID) == noErr,
              deviceID != kAudioObjectUnknown else {
            throw Problem("No default audio output device available.")
        }

        if action == .mute || action == .unmute {
            var muteAddr = AudioObjectPropertyAddress(
                mSelector: kAudioDevicePropertyMute,
                mScope: kAudioDevicePropertyScopeOutput,
                mElement: kAudioObjectPropertyElementMain
            )
            if AudioObjectHasProperty(deviceID, &muteAddr) {
                var muted: UInt32 = (action == .mute) ? 1 : 0
                let status = AudioObjectSetPropertyData(deviceID, &muteAddr, 0, nil, UInt32(MemoryLayout<UInt32>.size), &muted)
                var observed: UInt32 = 0
                var bytes = UInt32(MemoryLayout<UInt32>.size)
                if status == noErr, AudioObjectGetPropertyData(deviceID, &muteAddr, 0, nil, &bytes, &observed) == noErr, observed == muted {
                    return action == .mute ? "Audio muted." : "Audio unmuted."
                }
            }
        }

        var volAddr = AudioObjectPropertyAddress(
            mSelector: kAudioHardwareServiceDeviceProperty_VirtualMainVolume,
            mScope: kAudioDevicePropertyScopeOutput,
            mElement: kAudioObjectPropertyElementMain
        )
        guard AudioObjectHasProperty(deviceID, &volAddr) else {
            throw Problem("This audio output device does not expose software volume control.")
        }
        var current: Float32 = 0
        var volSize = UInt32(MemoryLayout<Float32>.size)
        guard AudioObjectGetPropertyData(deviceID, &volAddr, 0, nil, &volSize, &current) == noErr else {
            throw Problem("Could not read current system volume.")
        }
        var target: Float32
        switch action {
        case .up: target = min(1.0, current + 0.12)
        case .down: target = max(0.0, current - 0.12)
        case .set(let val): target = min(1.0, max(0.0, val))
        case .mute: target = 0.0
        case .unmute: target = max(0.25, current)
        }
        guard AudioObjectSetPropertyData(deviceID, &volAddr, 0, nil, volSize, &target) == noErr else {
            throw Problem("Could not update output volume.")
        }
        var verified: Float32 = 0
        guard AudioObjectGetPropertyData(deviceID, &volAddr, 0, nil, &volSize, &verified) == noErr,
              abs(verified - target) < 0.04 else { throw Problem("The output volume change could not be verified.") }
        return "Volume set to \(Int(round(verified * 100)))%."
    }

    static func permissions() -> String {
        PermissionEngine.snapshot().summary
    }
}
