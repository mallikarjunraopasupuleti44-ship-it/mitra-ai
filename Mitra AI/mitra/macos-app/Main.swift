import SwiftUI
import Carbon
import ServiceManagement

@MainActor final class Delegate: NSObject, NSApplicationDelegate {
    static weak var assistant: Assistant?
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }
    var hotKey: EventHotKeyRef?

    func applicationDidFinishLaunching(_ notification: Notification) {
        var event = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
        InstallEventHandler(GetApplicationEventTarget(), { _, _, _ in
            DispatchQueue.main.async { Delegate.assistant?.manual() }
            return noErr
        }, 1, &event, nil, nil)
        let result = RegisterEventHotKey(
            UInt32(kVK_ANSI_M),
            UInt32(cmdKey | optionKey),
            EventHotKeyID(signature: 0x4D545241, id: 1),
            GetApplicationEventTarget(),
            0,
            &hotKey
        )
        if result != noErr {
            Self.assistant?.warning = "⌥⌘M is in use. Use the microphone button."
        }
    }

    func applicationWillTerminate(_ notification: Notification) {
        guard let a = Self.assistant else { return }
        a.voice.mute(persist: false)
        a.stop()
        a.voice.queue.sync { unload_speech() }
    }
}

@main struct MitraApp: App {
    @NSApplicationDelegateAdaptor(Delegate.self) var delegate
    @StateObject var a = Assistant()
    @StateObject var gfxSettings = MitraGraphicsSettings()
    @LocalState var perfMonitor = MitraPerformanceMonitor()
    @AppStorage("theme") var theme = 0
    @AppStorage("accent") var accent = 0

    var body: some Scene {
        Window("Mitra", id: "main") {
            Main(a: a, v: a.voice, ctx: a.context, settings: gfxSettings, monitor: perfMonitor)
                .onAppear {
                    if Delegate.assistant == nil {
                        let args = CommandLine.arguments
                        if args.contains("--voice-diagnostics") { a.page = .settings }
                        if let idx = args.firstIndex(of: "--page"), idx + 1 < args.count {
                            let target = args[idx + 1].lowercased()
                            if target == "command-center" || target == "home" {
                                a.page = .home
                            } else if let matched = Page.allCases.first(where: {
                                $0.rawValue.lowercased().replacingOccurrences(of: " ", with: "-") == target
                                    || $0.rawValue.lowercased() == target
                            }) {
                                a.page = matched
                            }
                        }
                        if let pIdx = args.firstIndex(of: "--preset"), pIdx + 1 < args.count {
                            switch args[pIdx + 1].lowercased() {
                            case "front": a.cameraPreset = .front
                            case "detail", "core-detail": a.cameraPreset = .coreDetail
                            case "cinematic": a.cameraPreset = .cinematic
                            default: a.cameraPreset = .orbit
                            }
                        }
                        if args.contains("--instruments") { a.showTelemetryPanel = true }
                        if args.contains("--activity") { a.showLeftRail = true }
                        if args.contains("--mini") { a.compact = true }
                        if args.contains("--immersive") || args.contains("--jarvis") || gfxSettings.fullScreenStartup {
                            a.immersiveFullScreen = true
                        }
                        if let rIdx = args.firstIndex(of: "--run"), rIdx + 1 < args.count {
                            let initialCmd = args[rIdx + 1]
                            Task { @MainActor in
                                try? await Task.sleep(for: .milliseconds(450))
                                a.send(initialCmd)
                            }
                        }
                        NSApp.activate(ignoringOtherApps: true)
                    }
                    Delegate.assistant = a
                }
                .tint([MitraColors.primaryCyan, Color.teal, Color.pink][accent])
                .preferredColorScheme(theme == 0 ? .dark : theme == 1 ? .light : .dark)
        }
        .defaultSize(width: 1340, height: 820)
        .commands {
            CommandMenu("Navigate") {
                ForEach(Array(Page.allCases.enumerated()),id:\.offset) { index, page in
                    Button(page.rawValue) {
                        a.immersiveFullScreen = false
                        a.compact = false
                        a.page = page
                        a.show()
                    }.keyboardShortcut(KeyEquivalent(Character(String(index+1))))
                }
            }
        }
        .windowStyle(.hiddenTitleBar)
        .windowResizability(.contentMinSize)

        MenuBarExtra {
            MenuControls(a: a, v: a.voice, openMini: {
                a.immersiveFullScreen = false
                a.compact = true
            })
        } label: {
            MenuIcon(v: a.voice)
        }
    }
}

struct MenuIcon: View {
    @ObservedObject var v: Voice
    var body: some View {
        Image(systemName: v.live ? "mic.fill" : v.speaking ? "waveform" : "scope")
            .accessibilityLabel(v.state)
    }
}

struct MenuControls: View {
    @ObservedObject var a: Assistant
    @ObservedObject var v: Voice
    var openMini: () -> Void
    @Environment(\.openWindow) var openWindow

    var body: some View {
        Text("MITRA 6 · \(v.state)")
        Button("Open MITRA") { openWindow(id: "main"); a.compact = false; a.immersiveFullScreen = false; a.page = .home; a.show() }
        Button("Immersive Mode") { openWindow(id: "main"); a.compact = false; a.immersiveFullScreen = true; a.show() }
        Button("Floating Mini Mode") { openWindow(id: "main"); openMini(); a.show() }
        Button("Speak to Mitra    ⌥⌘M") { openWindow(id: "main"); a.manual() }
        Button(v.background ? "Turn off wake listening" : "Enable wake listening") {
            if v.background { v.mute() } else { v.enable() }
        }
        Button("Voice Diagnostics…") {
            openWindow(id: "main"); a.show(); a.compact = false; a.immersiveFullScreen = false; a.page = .settings; v.refresh(); a.showVoiceDetails = true
        }
        Button("Stop and mute") { v.mute(); a.stop() }
        Divider()
        Button("Quit Mitra") { NSApp.terminate(nil) }.keyboardShortcut("q")
    }
}

struct WindowAccess: NSViewRepresentable {
    let compact: Bool
    let alwaysOnTop: Bool
    let wantFullScreen: Bool
    let monitor: MitraPerformanceMonitor
    var onFullScreenChanged: (Bool) -> Void

    final class Coordinator: NSObject {
        var observers = [NSObjectProtocol]()
        var lastFullScreenState = false
        var lastRequestedFullScreen = false
        var isTransitioningFullScreen = false
        var lastCompact = false
        var appliedInitialSize = false
        deinit {
            for o in observers { NotificationCenter.default.removeObserver(o) }
        }
    }

    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeNSView(context: Context) -> NSView {
        let view = NSView()
        DispatchQueue.main.async {
            guard let window = view.window else { return }
            window.titlebarAppearsTransparent = true
            window.titleVisibility = .hidden
            window.titlebarSeparatorStyle = .none
            window.backgroundColor = NSColor(MitraColors.background)
            window.acceptsMouseMovedEvents = true
            let nc = NotificationCenter.default
            let c = context.coordinator
            c.observers.append(nc.addObserver(forName: NSWindow.willEnterFullScreenNotification, object: window, queue: .main) { _ in
                Task { @MainActor in c.isTransitioningFullScreen = true }
            })
            c.observers.append(nc.addObserver(forName: NSWindow.didEnterFullScreenNotification, object: window, queue: .main) { _ in
                Task { @MainActor in
                    c.isTransitioningFullScreen = false
                    c.lastFullScreenState = true
                    c.lastRequestedFullScreen = true
                    onFullScreenChanged(true)
                }
            })
            c.observers.append(nc.addObserver(forName: NSWindow.willExitFullScreenNotification, object: window, queue: .main) { _ in
                Task { @MainActor in c.isTransitioningFullScreen = true }
            })
            c.observers.append(nc.addObserver(forName: NSWindow.didExitFullScreenNotification, object: window, queue: .main) { _ in
                Task { @MainActor in
                    c.isTransitioningFullScreen = false
                    c.lastFullScreenState = false
                    c.lastRequestedFullScreen = false
                    onFullScreenChanged(false)
                }
            })
            c.observers.append(nc.addObserver(forName: NSWindow.didChangeOcclusionStateNotification, object: window, queue: .main) { _ in
                Task { @MainActor in
                    monitor.isWindowVisible = window.occlusionState.contains(.visible) && !window.isMiniaturized
                }
            })
            c.observers.append(nc.addObserver(forName: NSWindow.didMiniaturizeNotification, object: window, queue: .main) { _ in
                Task { @MainActor in monitor.isWindowVisible = false }
            })
            c.observers.append(nc.addObserver(forName: NSWindow.didDeminiaturizeNotification, object: window, queue: .main) { _ in
                Task { @MainActor in monitor.isWindowVisible = true }
            })
        }
        return view
    }

    func updateNSView(_ nsView: NSView, context: Context) {
        DispatchQueue.main.async {
            guard let window = nsView.window else { return }
            let c = context.coordinator

            if !c.appliedInitialSize && !compact && !wantFullScreen && !window.styleMask.contains(.fullScreen) {
                c.appliedInitialSize = true
                if CommandLine.arguments.contains("--small-window") {
                    window.setContentSize(NSSize(width:860,height:600))
                    window.center()
                } else if window.frame.width < 840 {
                    window.setContentSize(NSSize(width: min(window.screen?.visibleFrame.width ?? 1340,1340), height: min(window.screen?.visibleFrame.height ?? 820,820)))
                    window.center()
                }
            }

            let isCurrentlyFS = window.styleMask.contains(.fullScreen)
            if !compact && !c.isTransitioningFullScreen && wantFullScreen != c.lastRequestedFullScreen {
                c.lastRequestedFullScreen = wantFullScreen
                if wantFullScreen != isCurrentlyFS {
                    c.isTransitioningFullScreen = true
                    window.makeKeyAndOrderFront(nil)
                    window.toggleFullScreen(nil)
                }
            }

            let targetLevel: NSWindow.Level = (compact && alwaysOnTop) ? .floating : .normal
            if window.level != targetLevel {
                window.level = targetLevel
            }

            if compact != c.lastCompact {
                c.lastCompact = compact
                if compact {
                    window.isMovableByWindowBackground = true
                    window.backgroundColor = .clear
                    window.isOpaque = false
                    window.setContentSize(NSSize(width: 410, height: 390))
                } else {
                    window.isMovableByWindowBackground = false
                    window.backgroundColor = NSColor(MitraColors.background)
                    window.isOpaque = true
                    if !isCurrentlyFS {
                        window.setContentSize(NSSize(width: min(window.screen?.visibleFrame.width ?? 1340,1340), height: min(window.screen?.visibleFrame.height ?? 820,820)))
                        window.center()
                    }
                }
            }
        }
    }
}

struct Main: View {
    @ObservedObject var a: Assistant
    @ObservedObject var v: Voice
    @ObservedObject var ctx: ContextEngine
    @ObservedObject var settings: MitraGraphicsSettings
    let monitor: MitraPerformanceMonitor
    @Environment(\.openWindow) var openWindow

    var body: some View {
        Group {
            if a.compact {
                FloatingMiniView(a: a, v: v, settings: settings, monitor: monitor)
                    .frame(minWidth: 360, minHeight: 340)
            } else if a.immersiveFullScreen {
                ImmersiveCockpitView(
                    a: a,
                    v: v,
                    ctx: ctx,
                    settings: settings,
                    monitor: monitor,
                    onOpenSettings: {
                        a.immersiveFullScreen = false
                        a.page = .settings
                    },
                    onExit: {
                        a.immersiveFullScreen = false
                    }
                )
            } else {
                standardCockpit
            }
        }
        .background(
            WindowAccess(
                compact: a.compact,
                alwaysOnTop: settings.floatingAlwaysOnTop,
                wantFullScreen: a.immersiveFullScreen,
                monitor: monitor,
                onFullScreenChanged: { isFS in
                    if a.immersiveFullScreen != isFS { a.immersiveFullScreen = isFS }
                }
            )
        )
        .onAppear { a.reopen = { [openWindow] in openWindow(id: "main") } }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in v.checkPermission() }
        .sheet(item: $a.review, onDismiss: { if a.review == nil { a.approve(false) } }) { r in
            confirmationSheet(r)
        }
        .alert("Mitra", isPresented: Binding(get: { a.warning != nil }, set: { _ in a.warning = nil })) {
            Button("OK") { a.warning = nil }
        } message: {
            Text(a.warning ?? "")
        }
    }

    @LocalState private var appeared = false
    private var standardCockpit: some View {
        GeometryReader { geo in
            let small = geo.size.width < 1030
            VStack(spacing:0) {
                commandBar(small:small)
                if !v.issue.isEmpty && (a.page != .home || (v.phase != .error && v.phase != .permission)) {
                    HStack {
                        Image(systemName:"exclamationmark.triangle")
                        Text(v.issue).lineLimit(2)
                        Spacer()
                        Button("Diagnostics") { a.page = .settings; v.refresh(); a.showVoiceDetails = true }
                    }.padding(.horizontal,22).padding(.vertical,6).foregroundStyle(MitraColors.amberWarning)
                }
                ZStack(alignment:.leading) {
                    Group {
                        if a.page == .home {
                            CommandCenterView(a:a,v:v,settings:settings,monitor:monitor)
                        } else {
                            VStack(spacing:0) {
                                if a.page == .assistant {
                                    AssistantView(a:a,v:v,settings:settings,monitor:monitor)
                                } else {
                                    Pages(a:a,v:v,settings:settings,monitor:monitor)
                                }
                                if a.page == .assistant || a.running {
                                    CommandConsole(a:a,v:v,settings:settings).frame(maxWidth:840).padding(.bottom,18)
                                }
                            }.padding(.leading,a.showNavRail ? 80 : 0)
                        }
                    }
                    .frame(maxWidth:.infinity,maxHeight:.infinity)
                    .transition(.opacity.combined(with:.scale(scale:settings.reduceMotionActive ? 1 : 0.987)))
                    .animation(settings.reduceMotionActive ? nil : MitraMotion.spatial,value:a.page)
                    if a.showNavRail {
                        VStack(spacing:9) {
                            ForEach(Page.allCases.filter { $0 != .settings }) { page in
                                InstrumentButton(symbol:page.icon,label:page.rawValue,selected:a.page == page,size:42) { a.page = page }
                            }
                        }.padding(6).opticPane(23).padding(.leading,16)
                    }
                }
            }
            .foregroundStyle(MitraColors.whiteText)
            .background(MitraColors.background)
            .opacity(appeared ? 1 : 0)
            .onAppear { withAnimation(settings.reduceMotionActive ? nil : .easeOut(duration:0.48)) { appeared = true } }
        }.frame(minWidth:840,minHeight:570).ignoresSafeArea(.container,edges:.top)
    }

    private func commandBar(small: Bool) -> some View {
        HStack(spacing:small ? 8 : 14) {
            InstrumentButton(symbol:"sidebar.left",label:"Toggle navigation") {
                withAnimation(settings.reduceMotionActive ? nil : MitraMotion.crisp) { a.showNavRail.toggle() }
            }
            if !small {
                Label("On device",systemImage:"lock.shield").font(.system(size:13,weight:.medium))
                    .foregroundStyle(MitraColors.secondaryText).help("Voice recognition and MITRA Core run on this Mac")
            }
            Spacer()
            if v.background || v.live || v.permission == .authorized { WakeSwitch(v:v,compact:small) }
            HStack(spacing:5) {
                InstrumentButton(symbol:"pip",label:"Floating mini assistant") { a.compact = true }
                InstrumentButton(symbol:"arrow.up.left.and.arrow.down.right",label:"Enter immersive mode") { a.immersiveFullScreen = true }
                InstrumentButton(symbol:"gearshape",label:"Settings",selected:a.page == .settings) { a.page = .settings }
            }
        }
        .padding(.leading,96).padding(.trailing,22).frame(height:62)
        .overlay {
            Button { a.page = .home } label: {
                HStack(spacing:12) {
                    CutMark()
                    Text("MITRA").font(.system(size:20,weight:.semibold)).tracking(5.2)
                        .foregroundStyle(LinearGradient(colors:[.white,Color(red:0.63,green:0.73,blue:0.84),.white],startPoint:.top,endPoint:.bottom))
                }
            }.buttonStyle(.plain).help("Home")
        }
    }

    private func confirmationSheet(_ r: Review) -> some View {
        VStack(alignment: .leading, spacing: 18) {
            Label(r.title, systemImage: r.whatsAppRecipient != nil ? "message.badge.filled.fill" : "hand.raised.fill")
                .font(.title2.bold())
                .foregroundStyle(MitraColors.primaryCyan)

            if let recipient = r.whatsAppRecipient, let message = r.whatsAppMessage {
                SmokedGlassPanel(title: "Verified Recipient & Message Preview", highlighted: true) {
                    VStack(alignment: .leading, spacing: 8) {
                        HStack {
                            Text("RECIPIENT").font(.system(size: 10, weight: .semibold, design: .monospaced)).foregroundStyle(MitraColors.secondaryText)
                            Spacer()
                            Text(recipient).font(.system(size: 14, weight: .semibold)).foregroundStyle(MitraColors.whiteText)
                        }
                        Divider().overlay(MitraColors.primaryCyan.opacity(0.18))
                        Text("EXACT MESSAGE").font(.system(size: 10, weight: .semibold, design: .monospaced)).foregroundStyle(MitraColors.secondaryText)
                        Text("“\(message)”").font(.title3).foregroundStyle(MitraColors.whiteText).textSelection(.enabled)
                    }
                }
            }

            ScrollView {
                Text(r.detail)
                    .foregroundStyle(MitraColors.whiteText)
                    .textSelection(.enabled)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            .frame(maxHeight: 170)

            if r.reminder {
                TextField("Title", text: $a.reminderTitle).textFieldStyle(.roundedBorder)
                DatePicker("Due", selection: $a.reminderDate)
            }

            HStack {
                Spacer()
                Button("Decline") { a.approve(false) }.keyboardShortcut(.cancelAction)
                Button(r.approveLabel) { a.approve(true) }.buttonStyle(.borderedProminent)
            }
        }
        .padding(28)
        .frame(width: 510)
        .background(MitraColors.secondarySurface)
        .interactiveDismissDisabled()
    }
}
