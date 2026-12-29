import AppKit
import ApplicationServices

struct WhatsAppPreparedResult: Equatable {
    let contactQuery: String
    let verifiedContactName: String
    let messageText: String?
    let chatOpened: Bool
    let messagePrepared: Bool
    let verificationDetail: String
}

struct WhatsAppSendResult: Equatable {
    let verifiedSent: Bool
    let detail: String
}

protocol WhatsAppAutomating {
    @MainActor func locateAndPrepare(contact: String, message: String?) async throws -> WhatsAppPreparedResult
    @MainActor func sendPrepared(_ prepared: WhatsAppPreparedResult) async throws -> WhatsAppSendResult
}

final class AXWhatsAppAutomator: WhatsAppAutomating {
    private var preparedComposer: AXUIElement?
    private let bundleID = "net.whatsapp.WhatsApp"

    @MainActor func locateAndPrepare(contact: String, message: String?) async throws -> WhatsAppPreparedResult {
        try Task.checkCancellation()
        preparedComposer = nil
        guard let app = NSWorkspace.shared.runningApplications.first(where: { $0.bundleIdentifier == bundleID }) else {
            throw Problem("WhatsApp is not running.")
        }
        _ = app.unhide()
        _ = app.activate(options: [])
        guard AccessibilityControl.isTrusted() else {
            throw Problem(
                "WhatsApp is open and ready for '\(contact)', but Accessibility permission is not granted to locate contacts or automate WhatsApp UI. Enable Mitra in System Settings → Privacy & Security → Accessibility."
            )
        }

        let axApp = AXUIElementCreateApplication(app.processIdentifier)
        let windows = (AccessibilityControl.attribute(axApp, kAXWindowsAttribute) as? [AXUIElement]) ?? []
        guard let mainWindow = windows.first else {
            throw Problem("WhatsApp window is not visible or locked. Unlock WhatsApp and try again.")
        }

        // 1. Find search box and enter contact query
        let allElements = collectElements(root: mainWindow, maxNodes: 500)
        guard let searchField = findSearchField(in: allElements) else {
            throw Problem("WhatsApp UI automation is unavailable for this window state (search field not exposed via Accessibility). Open the '\(contact)' chat manually in WhatsApp.")
        }

        AXUIElementPerformAction(searchField, kAXPressAction as CFString)
        _ = AXUIElementSetAttributeValue(searchField, kAXFocusedAttribute as CFString, kCFBooleanTrue)
        let setSearch = AXUIElementSetAttributeValue(searchField, kAXValueAttribute as CFString, contact as CFTypeRef)
        guard setSearch == .success else {
            throw Problem("Could not enter '\(contact)' into WhatsApp search via Accessibility.")
        }

        try await Task.sleep(nanoseconds: 500_000_000)
        try Task.checkCancellation()

        // 2. Inspect visible search results
        let refreshedElements = collectElements(root: mainWindow, maxNodes: 650)
        let candidates = matchingChatRows(for: contact, in: refreshedElements, excluding: searchField)

        if candidates.isEmpty {
            throw Problem("Contact '\(contact)' was not found in WhatsApp search results.")
        }
        let exactMatches = candidates.filter { $0.title.lowercased() == contact.lowercased() }
        let uniqueNames = Array(Set(candidates.map(\.title))).sorted()
        let selectedCandidate: (title: String, element: AXUIElement)
        if exactMatches.count == 1 {
            selectedCandidate = exactMatches[0]
        } else if exactMatches.count > 1 || uniqueNames.count > 1 {
            throw Problem("Multiple WhatsApp contacts match '\(contact)': \(uniqueNames.prefix(5).joined(separator: ", ")). Please specify the exact contact name.")
        } else {
            throw Problem("No unique exact WhatsApp contact matched. Please use the full name.")
        }

        // 3. Open verified chat
        guard AXUIElementPerformAction(selectedCandidate.element, kAXPressAction as CFString) == .success else {
            throw Problem("WhatsApp did not open the selected chat.")
        }
        try await Task.sleep(nanoseconds: 400_000_000)
        try Task.checkCancellation()

        let chatElements = collectElements(root: mainWindow, maxNodes: 650)
        guard activeChat(selectedCandidate.title, in: chatElements) else {
            throw Problem("The active WhatsApp chat header could not be verified.")
        }
        // 4. Prepare message in composer WITHOUT sending
        var messagePrepared = false
        if let message, !message.clean.isEmpty {
            guard let composer = findComposerField(in: chatElements, searchField: searchField) else {
                throw Problem("Opened chat for '\(selectedCandidate.title)', but WhatsApp's message composer is not exposed via Accessibility.")
            }
            guard let existing = AccessibilityControl.stringAttribute(composer, kAXValueAttribute),
                  existing.isEmpty || existing == message else { throw Problem("The current draft could not be safely replaced.") }
            _ = AXUIElementSetAttributeValue(composer, kAXFocusedAttribute as CFString, kCFBooleanTrue)
            let setMsg = AXUIElementSetAttributeValue(composer, kAXValueAttribute as CFString, message as CFTypeRef)
            let readBack = AccessibilityControl.stringAttribute(composer, kAXValueAttribute) ?? ""
            guard setMsg == .success, readBack == message else {
                throw Problem("Opened '\(selectedCandidate.title)' chat, but could not verify the message draft in WhatsApp's composer.")
            }
            preparedComposer = composer
            messagePrepared = true
        }

        return WhatsAppPreparedResult(
            contactQuery: contact,
            verifiedContactName: selectedCandidate.title,
            messageText: message,
            chatOpened: true,
            messagePrepared: messagePrepared,
            verificationDetail: "Verified contact '\(selectedCandidate.title)' in WhatsApp."
        )
    }

    @MainActor func sendPrepared(_ prepared: WhatsAppPreparedResult) async throws -> WhatsAppSendResult {
        try Task.checkCancellation()
        guard let message = prepared.messageText, !message.clean.isEmpty else {
            throw Problem("No message text prepared to send.")
        }
        guard AccessibilityControl.isTrusted(),
              let app = NSWorkspace.shared.runningApplications.first(where: { $0.bundleIdentifier == bundleID }) else {
            throw Problem("WhatsApp or Accessibility access is unavailable to complete sending.")
        }
        _ = app.activate(options: [])
        let axApp = AXUIElementCreateApplication(app.processIdentifier)
        let windows = (AccessibilityControl.attribute(axApp, kAXWindowsAttribute) as? [AXUIElement]) ?? []
        guard let mainWindow = windows.first else {
            throw Problem("WhatsApp window is unavailable.")
        }
        let elements = collectElements(root: mainWindow, maxNodes: 650)
        let searchField = findSearchField(in: elements)
        guard let composer = findComposerField(in: elements, searchField: searchField) else {
            throw Problem("WhatsApp message composer is no longer accessible.")
        }

        defer { preparedComposer = nil }
        guard let original = preparedComposer, CFEqual(original, composer),
              activeChat(prepared.verifiedContactName, in: elements),
              AccessibilityControl.stringAttribute(composer, kAXValueAttribute) == message else {
            throw Problem("The chat or draft changed. Nothing was sent.")
        }
        try Task.checkCancellation()
        guard let sendBtn = findSendButton(in: elements) else {
            throw Problem("WhatsApp Send button was not exposed via Accessibility. Your draft remains prepared for manual send.")
        }
        let previousMatches = visibleMessages(message, in: elements)
        let pressResult = AXUIElementPerformAction(sendBtn, kAXPressAction as CFString)
        guard pressResult == .success else {
            throw Problem("Could not trigger WhatsApp Send button (AX error \(pressResult.rawValue)).")
        }

        try await Task.sleep(nanoseconds: 450_000_000)
        let updated = collectElements(root: mainWindow, maxNodes: 650)
        guard AccessibilityControl.stringAttribute(composer, kAXValueAttribute) == "",
              activeChat(prepared.verifiedContactName, in: updated),
              visibleMessages(message, in: updated) > previousMatches else {
            throw Problem("Send was pressed, but the new message could not be verified. Check WhatsApp before retrying.")
        }
        return WhatsAppSendResult(
            verifiedSent: true,
            detail: "Verified WhatsApp sent '\(message)' to \(prepared.verifiedContactName) (new message visible in chat)."
        )
    }

    private func activeChat(_ name: String, in elements: [AXUIElement]) -> Bool {
        elements.contains { node in
            let role = AccessibilityControl.role(of: node)
            let identifier = AccessibilityControl.stringAttribute(node, kAXIdentifierAttribute)?.lowercased() ?? ""
            guard role == "AXHeading" || role == kAXWindowRole || identifier.contains("chatheader") ||
                identifier.contains("conversationtitle") || identifier.contains("chat-title") else { return false }
            return AccessibilityControl.titleOrLabel(of: node).caseInsensitiveCompare(name) == .orderedSame
        }
    }

    private func visibleMessages(_ text: String, in elements: [AXUIElement]) -> Int {
        elements.filter { AccessibilityControl.role(of: $0) == kAXStaticTextRole &&
            AccessibilityControl.titleOrLabel(of: $0) == text }.count
    }

    private func collectElements(root: AXUIElement, maxNodes: Int) -> [AXUIElement] {
        var queue = [root]
        var result = [AXUIElement]()
        var idx = 0
        while idx < queue.count && result.count < maxNodes {
            let cur = queue[idx]
            idx += 1
            result.append(cur)
            queue.append(contentsOf: AccessibilityControl.children(of: cur))
        }
        return result
    }

    private func findSearchField(in elements: [AXUIElement]) -> AXUIElement? {
        for el in elements {
            let role = AccessibilityControl.role(of: el)
            guard role == kAXTextFieldRole || role == "AXSearchField" else { continue }
            let meta = [
                AccessibilityControl.stringAttribute(el, kAXIdentifierAttribute),
                AccessibilityControl.stringAttribute(el, kAXDescriptionAttribute),
                AccessibilityControl.stringAttribute(el, kAXPlaceholderValueAttribute),
                AccessibilityControl.stringAttribute(el, kAXTitleAttribute)
            ].compactMap { $0?.lowercased() }.joined(separator: " ")
            if role == "AXSearchField" || meta.contains("search") {
                return el
            }
        }
        return nil
    }

    private func matchingChatRows(for query: String, in elements: [AXUIElement], excluding searchField: AXUIElement) -> [(title: String, element: AXUIElement)] {
        let needle = query.lowercased()
        var matches = [(String, AXUIElement)]()
        for el in elements {
            if CFEqual(el, searchField) { continue }
            let role = AccessibilityControl.role(of: el)
            guard role == kAXRowRole else { continue }
            let textNodes = collectElements(root: el, maxNodes: 20).compactMap { node -> String? in
                let r = AccessibilityControl.role(of: node)
                guard r == kAXStaticTextRole || r == kAXButtonRole || r == kAXRowRole else { return nil }
                let s = AccessibilityControl.titleOrLabel(of: node)
                return s.isEmpty ? nil : s
            }
            if let hit = textNodes.first(where: { $0.lowercased().contains(needle) && $0.count <= 60 }) {
                matches.append((hit, el))
            }
        }
        return matches
    }

    private func findComposerField(in elements: [AXUIElement], searchField: AXUIElement?) -> AXUIElement? {
        let candidates = elements.filter { el in
            if let searchField, CFEqual(el, searchField) { return false }
            let role = AccessibilityControl.role(of: el)
            return role == kAXTextAreaRole || role == kAXTextFieldRole
        }
        if let preferred = candidates.first(where: {
            let meta = [
                AccessibilityControl.stringAttribute($0, kAXDescriptionAttribute),
                AccessibilityControl.stringAttribute($0, kAXPlaceholderValueAttribute),
                AccessibilityControl.stringAttribute($0, kAXIdentifierAttribute)
            ].compactMap { $0?.lowercased() }.joined(separator: " ")
            return meta.contains("message") || meta.contains("type") || meta.contains("composer")
        }) {
            return preferred
        }
        return nil
    }

    private func findSendButton(in elements: [AXUIElement]) -> AXUIElement? {
        let buttons = elements.filter { el in
            guard AccessibilityControl.role(of: el) == kAXButtonRole else { return false }
            let meta = [
                AccessibilityControl.stringAttribute(el, kAXTitleAttribute),
                AccessibilityControl.stringAttribute(el, kAXDescriptionAttribute),
                AccessibilityControl.stringAttribute(el, kAXIdentifierAttribute)
            ].compactMap { $0?.lowercased() }.joined(separator: " ")
            return meta == "send" || meta.contains("send message") || meta.contains("sendmessagebutton")
        }
        return buttons.count == 1 ? buttons.first : nil
    }
}
