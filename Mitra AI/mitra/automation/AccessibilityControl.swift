import AppKit
import ApplicationServices

enum AccessibilityControl {
    static func isTrusted() -> Bool {
        AXIsProcessTrusted()
    }

    static func attribute(_ element: AXUIElement, _ attr: String) -> AnyObject? {
        var value: AnyObject?
        guard AXUIElementCopyAttributeValue(element, attr as CFString, &value) == .success else { return nil }
        return value
    }

    static func stringAttribute(_ element: AXUIElement, _ attr: String) -> String? {
        attribute(element, attr) as? String
    }

    static func children(of element: AXUIElement) -> [AXUIElement] {
        (attribute(element, kAXChildrenAttribute) as? [AXUIElement]) ?? []
    }

    static func role(of element: AXUIElement) -> String {
        stringAttribute(element, kAXRoleAttribute) ?? ""
    }

    static func titleOrLabel(of element: AXUIElement) -> String {
        for key in [kAXTitleAttribute, kAXValueAttribute, kAXDescriptionAttribute, kAXPlaceholderValueAttribute] {
            if let s = stringAttribute(element, key), !s.clean.isEmpty {
                return s.clean
            }
        }
        return ""
    }

    @MainActor static func runningApp(named appName: String?) throws -> NSRunningApplication {
        let workspace = NSWorkspace.shared
        if let appName, !appName.clean.isEmpty {
            let canonical = OpenApplication.canonical(appName) ?? appName.clean
            if let id = OpenApplication.known[canonical],
               let app = workspace.runningApplications.first(where: { $0.bundleIdentifier == id }) {
                return app
            }
            if let app = workspace.runningApplications.first(where: {
                $0.localizedName?.lowercased() == canonical.lowercased()
            }) {
                return app
            }
            throw Problem("\(canonical) is not running. Open it first.")
        }
        if let front = workspace.frontmostApplication, front.bundleIdentifier != Bundle.main.bundleIdentifier {
            return front
        }
        throw Problem("No target application is currently active.")
    }

    @MainActor static func switchWindow(appName: String?) async throws -> String {
        let app = try runningApp(named: appName)
        _ = app.unhide()
        _ = app.activate(options: [])
        guard isTrusted() else {
            return "Focused \(app.localizedName ?? "application"). Grant Accessibility in Privacy & Security → Accessibility to cycle individual windows."
        }
        let axApp = AXUIElementCreateApplication(app.processIdentifier)
        let windows = (attribute(axApp, kAXWindowsAttribute) as? [AXUIElement]) ?? []
        guard windows.count >= 2 else {
            return "Focused \(app.localizedName ?? "application") (1 window open)."
        }
        let target = windows[1]
        AXUIElementPerformAction(target, kAXRaiseAction as CFString)
        let title = stringAttribute(target, kAXTitleAttribute) ?? "window"
        return "Switched to \(app.localizedName ?? "app") window: \(title)"
    }

    @MainActor static func navigateMenu(appName: String?, path: [String]) throws -> String {
        guard isTrusted() else {
            throw Problem("Accessibility permission is required to inspect or click application menus. Enable Mitra in System Settings → Privacy & Security → Accessibility.")
        }
        let app = try runningApp(named: appName)
        _ = app.activate(options: [])
        let axApp = AXUIElementCreateApplication(app.processIdentifier)
        guard let menuBar = attribute(axApp, kAXMenuBarAttribute) else {
            throw Problem("Menu bar unavailable for \(app.localizedName ?? "this application").")
        }
        let axMenuBar = menuBar as! AXUIElement
        let topItems = children(of: axMenuBar)
        if path.isEmpty {
            let names = topItems.compactMap { stringAttribute($0, kAXTitleAttribute) }.filter { !$0.isEmpty }
            return "\(app.localizedName ?? "App") menus: " + names.joined(separator: ", ")
        }

        var currentItems = topItems
        var targetElement: AXUIElement?
        for segment in path {
            let needle = segment.lowercased()
            guard let found = currentItems.first(where: {
                let title = stringAttribute($0, kAXTitleAttribute)?.lowercased() ?? ""
                return title == needle || title.contains(needle)
            }) else {
                throw Problem("Menu item '\(segment)' not found in \(app.localizedName ?? "app").")
            }
            targetElement = found
            let subMenus = children(of: found)
            if let menuContainer = subMenus.first {
                currentItems = children(of: menuContainer)
            } else {
                currentItems = []
            }
        }
        guard let finalItem = targetElement else {
            throw Problem("Could not resolve menu path.")
        }
        let err = AXUIElementPerformAction(finalItem, kAXPressAction as CFString)
        guard err == .success else {
            throw Problem("macOS Accessibility returned error \(err.rawValue) clicking '\(path.joined(separator: " > "))'.")
        }
        return "Activated menu '\(path.joined(separator: " > "))' in \(app.localizedName ?? "app")."
    }
}
