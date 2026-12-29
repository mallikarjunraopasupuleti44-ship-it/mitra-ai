import AppKit

/// No shell, arguments, URLs, or model-selected paths. Only verified local bundles.
enum OpenApplication {
    static let toolName = "open_application"
    static let known = [
        "Safari": "com.apple.Safari",
        "Google Chrome": "com.google.Chrome",
        "Brave Browser": "com.brave.Browser",
        "WhatsApp": "net.whatsapp.WhatsApp",
        "VS Code": "com.microsoft.VSCode",
        "Finder": "com.apple.finder",
        "Terminal": "com.apple.Terminal",
        "Cursor": "com.todesktop.230313mzl4w4u92",
        "PyCharm": "com.jetbrains.pycharm",
        "Notes": "com.apple.Notes",
        "Calculator": "com.apple.calculator",
        "Music": "com.apple.Music",
        "Calendar": "com.apple.iCal",
        "Reminders": "com.apple.reminders",
        "Messages": "com.apple.MobileSMS",
        "Mail": "com.apple.mail",
        "Preview": "com.apple.Preview",
        "TextEdit": "com.apple.TextEdit",
        "Activity Monitor": "com.apple.ActivityMonitor",
        "System Settings": "com.apple.systempreferences",
        "Xcode": "com.apple.dt.Xcode"
    ]

    static let aliases = [
        "chrome": "Google Chrome", "googlechrome": "Google Chrome", "google chrome": "Google Chrome",
        "brave": "Brave Browser", "brave browser": "Brave Browser",
        "what s app": "WhatsApp", "whats app": "WhatsApp", "what app": "WhatsApp", "whatsapp": "WhatsApp",
        "వాట్సాప్": "WhatsApp", "సఫారి": "Safari", "క్రోమ్": "Google Chrome",
        "visual studio code": "VS Code", "v s code": "VS Code", "vscode": "VS Code",
        "వి ఎస్ కోడ్": "VS Code", "settings": "System Settings", "system preferences": "System Settings",
        "apple music": "Music", "mac terminal": "Terminal",
        "నోట్స్": "Notes", "క్యాలెండర్": "Calendar", "కాలిక్యులేటర్": "Calculator",
        "టెర్మినల్": "Terminal", "ఫైండర్": "Finder", "మెసేజెస్": "Messages", "మెయిల్": "Mail"
    ]

    static func canonical(_ text: String) -> String? {
        aliases[text.words] ?? known.keys.first { $0.words == text.words }
    }

    static func validName(_ text: String) -> Bool {
        text.count <= 80 && !text.clean.isEmpty &&
            !text.matches(#"[^\p{L}\p{M}\p{N} +._-]"#) && !text.contains("..")
    }

    struct Target {
        let name: String
        let id: String
        let url: URL
        var standard: Bool {
            known[name] == id && [
                "/Applications/",
                "/System/Applications/",
                "/System/Library/CoreServices/",
                "/System/Volumes/Preboot/Cryptexes/App/System/Applications/"
            ].contains { url.path.hasPrefix($0) }
        }
    }

    @MainActor static func resolve(_ input: String) throws -> Target {
        guard validName(input) else { throw Problem("Use an application name without a path or commands.") }
        let name = canonical(input) ?? input.clean
        let workspace = NSWorkspace.shared
        if let id = known[name],
           let url = workspace.urlForApplication(withBundleIdentifier: id)?.resolvingSymlinksInPath(),
           Bundle(url: url)?.bundleIdentifier == id {
            return Target(name: name, id: id, url: url)
        }
        let roots = [
            "/Applications", "/Applications/Utilities", "/System/Applications",
            "/System/Applications/Utilities", NSHomeDirectory() + "/Applications"
        ]
        var matches = [Target]()
        for path in roots {
            let root = URL(fileURLWithPath: path, isDirectory: true)
            let urls = (try? FileManager.default.contentsOfDirectory(at: root, includingPropertiesForKeys: nil, options: .skipsHiddenFiles)) ?? []
            for url in urls where url.pathExtension.lowercased() == "app" {
                let title = url.deletingPathExtension().lastPathComponent
                guard url.resolvingSymlinksInPath().path == url.path,
                      let bundle = Bundle(url: url), let id = bundle.bundleIdentifier,
                      bundle.executableURL != nil else { continue }
                if let expected = known[name] {
                    guard id == expected else { continue }
                } else {
                    let labels = [
                        title,
                        bundle.object(forInfoDictionaryKey: "CFBundleDisplayName") as? String,
                        bundle.object(forInfoDictionaryKey: "CFBundleName") as? String
                    ]
                    guard labels.compactMap({ $0 }).contains(where: { $0.lowercased() == name.lowercased() }) else { continue }
                }
                matches.append(Target(name: known[name] == nil ? title : name, id: id, url: url))
            }
        }
        guard matches.count <= 1 else { throw Problem("Multiple installed apps match \(name). Open the intended copy in Finder.") }
        guard let target = matches.first else { throw Problem("I couldn’t find \(name) installed on this Mac. Check the application name.") }
        return target
    }

    @MainActor static func run(_ target: Target) async throws -> String {
        try Task.checkCancellation()
        guard target.url.isFileURL, target.url.pathExtension == "app",
              Bundle(url: target.url)?.bundleIdentifier == target.id else {
            throw Problem("The selected application changed. Try again.")
        }
        let config = NSWorkspace.OpenConfiguration()
        config.activates = true
        config.createsNewApplicationInstance = false
        let workspace = NSWorkspace.shared
        let app = try await workspace.openApplication(at: target.url, configuration: config)
        guard app.bundleIdentifier == target.id && !app.isTerminated else {
            throw Problem("macOS did not confirm a running \(target.name) process.")
        }
        if !app.isActive {
            _ = app.unhide()
            if #available(macOS 14.0, *), NSApp.isActive {
                NSApp.yieldActivation(to: app)
            }
            _ = app.activate(options: [])
        }
        for _ in 0..<40 {
            try Task.checkCancellation()
            if app.isTerminated { break }
            if workspace.frontmostApplication?.processIdentifier == app.processIdentifier {
                return "Opened \(target.name) · PID \(app.processIdentifier)"
            }
            try await Task.sleep(nanoseconds: 75_000_000)
        }
        throw Problem(app.isTerminated
            ? "\(target.name) exited during launch."
            : "\(target.name) is running, but macOS didn’t confirm it came to the front.")
    }

    @MainActor static func close(_ input: String) async throws -> String {
        try Task.checkCancellation()
        let name = canonical(input) ?? input.clean
        let workspace = NSWorkspace.shared
        let running = workspace.runningApplications.first { app in
            if let id = known[name], app.bundleIdentifier == id { return true }
            return app.localizedName?.lowercased() == name.lowercased()
        }
        guard let app = running else {
            throw Problem("\(name) is not currently running.")
        }
        let pid = app.processIdentifier
        guard app.bundleIdentifier != Bundle.main.bundleIdentifier else {
            throw Problem("Use Quit Mitra to close Mitra itself.")
        }
        guard app.terminate() else {
            throw Problem("\(name) declined termination. Save open documents or close it manually.")
        }
        for _ in 0..<30 {
            try Task.checkCancellation()
            if app.isTerminated {
                return "Closed \(app.localizedName ?? name) · PID \(pid)"
            }
            try await Task.sleep(nanoseconds: 100_000_000)
        }
        throw Problem("\(name) is still open (it may have an unsaved document prompt).")
    }
}
