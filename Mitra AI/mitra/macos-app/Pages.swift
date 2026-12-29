import SwiftUI
import AVFoundation
import ServiceManagement

struct Pages: View {
    @ObservedObject var a: Assistant
    @ObservedObject var v: Voice
    @ObservedObject var settings: MitraGraphicsSettings
    @ObservedObject var monitor: MitraPerformanceMonitor

    @LocalState var note = ""
    @LocalState var editing: Int64?
    @LocalState var aliasPhrase = ""
    @LocalState var aliasCommand = ""
    @LocalState var projectAlias = ""
    @LocalState var projectPathInput = ""
    @LocalState var filter = ""
    @LocalState var topic = "Java loops"
    @LocalState var hardware = Hardware.report
    @LocalState var permissions = PermissionEngine.snapshot()
    @LocalState var startup = SMAppService.mainApp.status
    @AppStorage("theme") var theme = 0
    @AppStorage("accent") var accent = 0
    @LocalState var confirm = false

    var body: some View {
        ScrollView {
            VStack(spacing: 16) {
                pageHeader
                switch a.page {
                case .workspace: workspace
                case .memory: memory
                case .automation: automation
                case .settings: settingsPage
                case .learning: learning
                default: EmptyView()
                }
            }
            .frame(maxWidth:1040).padding(.horizontal,36).padding(.vertical,24)
        }
        .onChange(of: a.page, initial: true) { _, page in
            filter = ""
            if page == .workspace { a.reload() }
            if page == .settings || page == .automation {
                permissions = PermissionEngine.snapshot()
            }
        }
        .disabled(a.running)
    }

    private var pageHeader: some View {
        VStack(alignment:.leading,spacing:7) {
            Text(a.page.rawValue).font(.system(size:29,weight:.medium))
            Text(pageSubtitle).font(.system(size:15)).foregroundStyle(MitraColors.secondaryText)
        }.frame(maxWidth:.infinity,alignment:.leading).padding(.bottom,8)
    }

    private var pageSubtitle: String {
        switch a.page {
        case .workspace: return "Project files, folder automation, and safe git operations"
        case .automation: return "Review requests, permissions and recent actions."
        case .memory: return "Search your local notes, project folders and voice shortcuts."
        case .learning: return "Study offline and pick up where you left off."
        case .settings: return "Voice profiles, offline wake listening, 3D graphics quality, and hardware diagnostics"
        default: return ""
        }
    }

    // MARK: - Workspace
    @ViewBuilder var workspace: some View {
        HoloPanel(title: "Project Workspace", subtitle: a.root != nil ? "ACTIVE" : "NONE", highlighted: a.root != nil) {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    Text(a.root?.path ?? "Choose a trusted local project folder.")
                        .font(.system(size: 13))
                        .foregroundStyle(MitraColors.whiteText)
                        .textSelection(.enabled)
                    Spacer()
                    Button("Choose…") { a.choose() }.buttonStyle(.borderedProminent)
                    if a.root != nil {
                        Button("Forget") {
                            a.project = ""
                            a.persistPreference("active_project", "")
                            a.files = []
                            a.selected = nil
                        }.buttonStyle(.bordered)
                    }
                }
                if a.root != nil {
                    HStack(spacing: 8) {
                        Button("Open in Finder") { a.send("Open my project") }
                        Button("Run Check") { a.send("Run it") }
                        Button("Inspect File") { a.send("Explain selected file") }.disabled(a.selected == nil)
                        Button("Git Status") { a.send("git status") }
                        Button("Refresh") { a.reload() }
                        Button("Undo Edit") { a.send("Undo code edit") }.disabled(a.restore == nil)
                    }
                    .buttonStyle(.bordered)
                    Text(a.selected?.lastPathComponent ?? "Select a source file below or run the project check.")
                        .font(.system(size: 12))
                        .foregroundStyle(MitraColors.secondaryText)
                }
            }
        }

        if a.root != nil {
            HoloPanel(title: "Recently Modified Files", subtitle: "\(a.files.count) FILES") {
                VStack(alignment: .leading, spacing: 8) {
                    TextField("Filter project files…", text: $filter)
                        .textFieldStyle(.roundedBorder)
                    ForEach(Array(a.files.filter { filter.isEmpty || $0.path.localizedCaseInsensitiveContains(filter) }.prefix(45)), id: \.self) { file in
                        Button { a.selected = a.selected == file ? nil : file } label: {
                            HStack(spacing: 8) {
                                Image(systemName: file == a.selected ? "checkmark.circle.fill" : "doc.text")
                                    .foregroundStyle(file == a.selected ? MitraColors.primaryCyan : MitraColors.secondaryText)
                                Text(String(file.path.dropFirst(a.project.count + 1)))
                                    .font(.system(size: 12.5))
                                    .foregroundStyle(file == a.selected ? MitraColors.whiteText : MitraColors.secondaryText)
                                Spacer()
                            }
                            .padding(.vertical, 4)
                            .padding(.horizontal, 8)
                            .background(file == a.selected ? MitraColors.primaryCyan.opacity(0.12) : .clear, in: RoundedRectangle(cornerRadius: 6))
                        }
                        .buttonStyle(.plain)
                    }
                }
            }
        }

        HoloPanel(title: "Downloads & Folder Operations") {
            HStack(spacing: 10) {
                Button("Organize Downloads…") { a.send("Organize Downloads") }.buttonStyle(.bordered)
                Button("Undo \(a.undo.count) Moves…") { a.send("Undo moves") }
                    .buttonStyle(.bordered)
                    .disabled(a.undo.isEmpty)
                Spacer()
                Text("Non-destructive moves with session undo")
                    .font(.system(size: 11.5))
                    .foregroundStyle(MitraColors.secondaryText)
            }
        }
    }

    // MARK: - Automation
    @ViewBuilder var automation: some View {
        if !a.timeline.isEmpty {
            HoloPanel(title:"Latest request") {
                VStack(alignment:.leading,spacing:10) {
                    Text(a.activeMissionQuery).font(.headline)
                    if a.running { ProgressView(value:Double(a.progressFraction)) }
                    ForEach(Array(a.timeline.enumerated()),id:\.offset) { _, item in
                        Label(item,systemImage:item.hasPrefix("Verified ·") ? "checkmark.circle" : "circle.dotted")
                    }
                }.frame(maxWidth:.infinity,alignment:.leading)
            }
        }
        HoloPanel(title: "Execution stages", subtitle: a.running ? "ACTIVE" : "READY", highlighted: a.running) {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 8) {
                    ForEach(PipelineStage.allCases, id: \.self) { stage in
                        let isActive = a.currentStage == stage
                        Text(stage.rawValue)
                            .font(MitraFonts.techLabel(9.5))
                            .foregroundStyle(isActive ? MitraColors.background : MitraColors.secondaryText)
                            .padding(.horizontal, 9)
                            .padding(.vertical, 5)
                            .background(isActive ? MitraColors.primaryCyan : MitraColors.tertiarySurface, in: Capsule())
                            .overlay(Capsule().stroke(MitraColors.primaryCyan.opacity(isActive ? 0.9 : 0.2), lineWidth: 0.8))
                    }
                }
            }
        }

        HoloPanel(title: "Permission Diagnostics") {
            VStack(alignment: .leading, spacing: 8) {
                permRow("Microphone", permissions.microphone, granted: permissions.microphone == "Granted", pane: "Privacy_Microphone")
                permRow("Accessibility", permissions.accessibility ? "Granted" : "Not granted", granted: permissions.accessibility, pane: "Privacy_Accessibility", promptAX: true)
                permRow("Screen Recording", permissions.screenRecording ? "Granted" : "Not granted", granted: permissions.screenRecording, pane: "Privacy_ScreenCapture")
                permRow("Reminders", permissions.reminders, granted: permissions.reminders == "Granted" || permissions.reminders == "Full Access", pane: "Privacy_Reminders")
                Button("Refresh permissions") { permissions = PermissionEngine.snapshot() }.buttonStyle(.bordered)
            }
        }

        HoloPanel(title: "Application Registry & Direct Launch") {
            VStack(alignment: .leading, spacing: 10) {
                Toggle("Open listed apps in standard locations without asking", isOn: $a.directApps)
                Toggle("Open Downloads and selected project without asking", isOn: $a.autoOpen)
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 190), spacing: 8)], spacing: 8) {
                    ForEach(Desktop.apps.keys.sorted(), id: \.self) { name in
                        let installed = NSWorkspace.shared.urlForApplication(withBundleIdentifier: Desktop.apps[name]!) != nil
                        HStack {
                            Text(name).font(.system(size: 12.5)).foregroundStyle(installed ? MitraColors.whiteText : MitraColors.secondaryText)
                            Spacer()
                            if installed {
                                Button("Open") { a.send("Open " + name) }
                                    .buttonStyle(.bordered)
                                    .controlSize(.small)
                            } else {
                                Text("Absent").font(MitraFonts.techLabel(9.5)).foregroundStyle(MitraColors.secondaryText)
                            }
                        }
                        .padding(8)
                        .background(MitraColors.tertiarySurface.opacity(0.65), in: RoundedRectangle(cornerRadius: 8))
                    }
                }
            }
        }

        HoloPanel(title: "Explicit Approval Tools") {
            HStack(spacing: 10) {
                Button("Read Screen Text…") { a.send("What is visible on my screen?") }
                Button("Take Screenshot…") { a.send("Take a screenshot") }
                Button("Create Reminder…") { a.send("Create reminder") }
            }.buttonStyle(.bordered)
        }

        HoloPanel(title: "Action History", subtitle: "LATEST 100") {
            VStack(alignment: .leading, spacing: 6) {
                if a.audit.isEmpty {
                    Text("No actions recorded yet.").foregroundStyle(MitraColors.secondaryText)
                }
                ForEach(a.audit.prefix(25)) { item in
                    Text(item.text)
                        .font(MitraFonts.techLabel(10.5))
                        .foregroundStyle(MitraColors.whiteText)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                Button("Clear Action History…") { confirm = true }
                    .buttonStyle(.bordered)
                    .confirmationDialog("Clear all recorded events?", isPresented: $confirm) {
                        Button("Clear history", role: .destructive) { a.update { try $0.clearAudit() } }
                    }
            }
        }
    }

    // MARK: - Memory
    @ViewBuilder var memory: some View {
        TextField("Search notes, folders and shortcuts",text:$filter).textFieldStyle(.roundedBorder).controlSize(.large)
        HoloPanel(title: "Saved Project Locations", subtitle: "\(a.savedProjects.count) PROJECTS") {
            VStack(alignment: .leading, spacing: 10) {
                HStack(spacing: 8) {
                    TextField("Alias (e.g. main project)", text: $projectAlias).textFieldStyle(.roundedBorder)
                    TextField("Folder path (e.g. Documents/Projects)", text: $projectPathInput).textFieldStyle(.roundedBorder)
                    Button("Save") {
                        guard let resolved = Store.resolveSafeDirectory(projectPathInput) else {
                            a.warning = "Directory '\(projectPathInput)' does not exist inside your home folder."
                            return
                        }
                        a.update { try $0.saveProject(alias: projectAlias.clean.isEmpty ? "main project" : projectAlias, path: resolved.path) }
                        projectAlias = ""
                        projectPathInput = ""
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(projectPathInput.clean.isEmpty)
                }
                ForEach(a.savedProjects.filter { filter.isEmpty || ($0.alias + " " + $0.path).localizedCaseInsensitiveContains(filter) }) { proj in
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(proj.alias).font(.system(size: 13, weight: .semibold)).foregroundStyle(MitraColors.primaryCyan)
                            Text(proj.path).font(MitraFonts.techLabel(10)).foregroundStyle(MitraColors.secondaryText).textSelection(.enabled)
                        }
                        Spacer()
                        Button("Open") { a.send("Open \(proj.alias)") }
                        Button("Set Active") {
                            a.project = proj.path
                            a.persistPreference("active_project", proj.path)
                            a.reload()
                        }
                        Button("Delete") { a.update { try $0.deleteProject(proj.id) } }
                    }.buttonStyle(.bordered).controlSize(.small)
                }
            }
        }

        HoloPanel(title: "Custom Command Shortcuts", subtitle: "TELUGU / ENGLISH") {
            VStack(alignment: .leading, spacing: 10) {
                HStack(spacing: 8) {
                    TextField("Phrase (e.g. work mode)", text: $aliasPhrase).textFieldStyle(.roundedBorder)
                    TextField("Command (e.g. Open VS Code)", text: $aliasCommand).textFieldStyle(.roundedBorder)
                    Button("Save") {
                        a.update { try $0.saveAlias(phrase: aliasPhrase, command: aliasCommand) }
                        aliasPhrase = ""
                        aliasCommand = ""
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(aliasPhrase.clean.isEmpty || aliasCommand.clean.isEmpty)
                }
                ForEach(a.savedAliases.filter { filter.isEmpty || ($0.phrase + " " + $0.command).localizedCaseInsensitiveContains(filter) }) { alias in
                    HStack {
                        Text("\"\(alias.phrase)\" → \(alias.command)").foregroundStyle(MitraColors.whiteText)
                        Spacer()
                        Button("Delete") { a.update { try $0.deleteAlias(alias.id) } }.buttonStyle(.bordered).controlSize(.small)
                    }
                }
            }
        }

        HoloPanel(title: "Notes & Preferences", subtitle: "\(a.notes.count) ITEMS") {
            VStack(alignment: .leading, spacing: 10) {
                Toggle("Use saved preferences in sessions", isOn: $a.useNotes)
                TextField("Add a preference or study goal…", text: $note, axis: .vertical).textFieldStyle(.roundedBorder)
                HStack {
                    Button(editing == nil ? "Save Note" : "Update Note") {
                        a.update { db in try db.save(note.clean, id: editing); note = ""; editing = nil }
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(!Store.allowed(note))
                    if editing != nil {
                        Button("Cancel") { editing = nil; note = "" }.buttonStyle(.bordered)
                    }
                    Spacer()
                    Button("Export JSON…") {
                        let save = NSSavePanel()
                        save.nameFieldStringValue = "Mitra memory.json"
                        if save.runModal() == .OK, let url = save.url, let store = a.store {
                            do { try store.exportSnapshotJSON().write(to: url, options: .atomic) }
                            catch { a.warning = error.localizedDescription }
                        }
                    }.buttonStyle(.bordered)
                }
                ForEach(a.notes.filter { filter.isEmpty || $0.text.localizedCaseInsensitiveContains(filter) }) { n in
                    HStack {
                        Text(n.text).foregroundStyle(MitraColors.whiteText)
                        Spacer()
                        Button("Edit") { note = n.text; editing = n.id }
                        Button("Forget") {
                            a.update { try $0.forget(n.id) }
                            if editing == n.id { editing = nil; note = "" }
                        }
                    }.buttonStyle(.bordered).controlSize(.small)
                }
            }
        }
    }

    // MARK: - Learning
    @ViewBuilder var learning: some View {
        HoloPanel(title: "Choose a topic") {
            VStack(alignment: .leading, spacing: 12) {
                HStack(spacing: 8) {
                    ForEach(["Java", "Java loops", "Python", "Swift", "Arrays", "Git"], id: \.self) { t in
                        Button(t) { topic = t }
                            .buttonStyle(.plain)
                            .font(MitraFonts.techLabel(10.5))
                            .foregroundStyle(topic.lowercased() == t.lowercased() ? MitraColors.background : MitraColors.primaryCyan)
                            .padding(.horizontal, 10)
                            .padding(.vertical, 5)
                            .background(topic.lowercased() == t.lowercased() ? MitraColors.primaryCyan : MitraColors.tertiarySurface, in: Capsule())
                    }
                }
                TextField("Topic", text: $topic).textFieldStyle(.roundedBorder)
                HStack(spacing: 10) {
                    Button("Start Lesson") {
                        a.mode = "Teacher"
                        a.send("Explain \(topic)")
                    }.buttonStyle(.borderedProminent)
                    Button("Quiz Me") {
                        a.mode = "Teacher"
                        a.send("Quiz me on \(topic)")
                    }.buttonStyle(.bordered)
                    Button("Save Topic") { a.update { try $0.save("Study: " + topic) } }.buttonStyle(.bordered)
                }.disabled(topic.clean.isEmpty)
            }
        }

        if let lesson = a.turns.last(where: { $0.author == "Mitra Study" }) {
            TurnCard(turn:lesson)
            Button("Continue lesson") { a.send("Continue") }.buttonStyle(.bordered)
        }
        HoloPanel(title: "Learning Progress & Saved Topics") {
            VStack(alignment: .leading, spacing: 8) {
                if a.learningRecords.isEmpty {
                    Text("Start a lesson above to track progress locally in SQLite.").foregroundStyle(MitraColors.secondaryText)
                }
                ForEach(a.learningRecords, id: \.topic) { item in
                    HStack {
                        Text("\(item.topic.capitalized) • Step \(item.stepIndex + 1)")
                            .foregroundStyle(MitraColors.whiteText)
                        Spacer()
                        Button("Continue") { a.page = .assistant; a.send("Explain \(item.topic)") }
                            .buttonStyle(.bordered)
                            .controlSize(.small)
                    }
                }
                ForEach(a.notes.filter { $0.text.hasPrefix("Study: ") }) { n in
                    Button(String(n.text.dropFirst(7))) { topic = String(n.text.dropFirst(7)) }
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                }
            }
        }
    }

    // MARK: - Settings
    @ViewBuilder var settingsPage: some View {
        DisclosureGroup("Voice diagnostics",isExpanded:$a.showVoiceDetails) {
            VoiceDiagnostics(v:v).padding(.top,10)
        }.font(.headline).padding(16).opticPane(14)

        HoloPanel(title: "Conversation") {
            VStack(alignment: .leading, spacing: 10) {
                Picker("Reply language", selection: $a.language) {
                    ForEach(Tutor.languages, id: \.self) { Text($0) }
                }.onChange(of: a.language) { _, val in a.persistPreference("preferred_language", val) }
                Picker("Personality style", selection: $a.mode) {
                    ForEach(Tutor.modes, id: \.self) { Text($0) }
                }.onChange(of: a.mode) { _, val in a.persistPreference("personality_mode", val) }
            }
        }

        HoloPanel(title: "Voice Synthesis & Listening") {
            VStack(alignment: .leading, spacing: 10) {
                Toggle("Speak replies", isOn: $v.spoken).onChange(of: v.spoken) { _, enabled in
                    if !enabled && v.speaking { v.interrupt(); v.resume() }
                }
                Picker("Voice profile", selection: $v.voiceID) {
                    Text("Best Indian English (Auto: Aman Enhanced / AVSpeech)").tag("")
                    ForEach(VoiceCatalog.availableEnglishVoices()) { profile in
                        Text(profile.pickerLabel).tag(profile.id)
                    }
                }.onChange(of: v.voiceID) { _, val in a.persistPreference("preferred_voice", val) }
                Slider(value: $v.rate, in: 0.36...0.62) {
                    Text("Speaking speed · \(Int(v.rate * 200))%")
                }.onChange(of: v.rate) { _, val in a.persistPreference("speaking_rate", String(val)) }
                Picker("Transcription language", selection: $v.language) {
                    Text("Auto-detect").tag("auto")
                    Text("English").tag("en")
                    Text("Telugu").tag("te")
                }
                TextField("Technical vocabulary hints", text: $v.vocab, axis: .vertical).textFieldStyle(.roundedBorder)
                Toggle("Ask for spoken confirmation of every command", isOn: $v.review)
                Toggle("Continuous conversation until Stop", isOn: $v.continuous)
                Stepper("Follow-up window · \(v.followUpSeconds) seconds", value: $v.followUpSeconds, in: 5...60, step: 5).disabled(v.continuous)
                DisclosureGroup("Speech timing") {
                    Stepper("End of speech · \(v.endpointMS) ms", value: $v.endpointMS, in: 700...900, step: 50)
                    Stepper("Extended pause · \(v.extendedMS) ms", value: $v.extendedMS, in: 1200...1500, step: 50)
                }
                Toggle("Background wake listening", isOn: Binding(get: { v.background }, set: { enable in
                    if enable { v.enable() } else { v.mute() }
                }))
                Toggle("Enable wake listening on launch", isOn: $v.autoWakeOnLaunch)
                Slider(value: $v.threshold, in: 0.5...0.95) {
                    Text("Minimum wake confidence · \(Int(v.threshold * 100))%")
                }
            }
        }

        HoloPanel(title: "Graphics, 3D Core & Performance", subtitle: settings.selectedProfile.rawValue.uppercased()) {
            VStack(alignment: .leading, spacing: 10) {
                Picker("3D Graphics Quality", selection: Binding(
                    get: { settings.selectedProfile },
                    set: { settings.selectedProfile = $0 }
                )) {
                    ForEach(GraphicsProfile.allCases) { p in Text(p.rawValue).tag(p) }
                }
                .pickerStyle(.segmented)
                Text(settings.selectedProfile.summary)
                    .font(.system(size: 11.5))
                    .foregroundStyle(MitraColors.secondaryText)

                Slider(value: $settings.animationIntensity, in: 0.2...1.0) {
                    Text("Animation intensity · \(Int(settings.animationIntensity * 100))%")
                }
                Slider(value: $settings.particleDensity, in: 0.2...1.0) {
                    Text("Particle density · \(Int(settings.particleDensity * 100))%")
                }
                Slider(value: $settings.glowStrength, in: 0.1...1.0) {
                    Text("Glow strength · \(Int(settings.glowStrength * 100))%")
                }
                Slider(value: $settings.voiceVizSensitivity, in: 0.5...2.0) {
                    Text("Voice visualization sensitivity · \(String(format: "%.1fx", settings.voiceVizSensitivity))")
                }
                Slider(value: $settings.interfaceScale, in: 0.9...1.15) {
                    Text("Interface scale · \(Int(settings.interfaceScale * 100))%")
                }

                Toggle("Reduce Motion (macOS setting: \(settings.systemReduceMotion ? "On" : "Off"))", isOn: $settings.reduceMotionUser)
                Toggle("High Contrast Background", isOn: $settings.highContrast)
                Toggle("Start in Immersive Mode", isOn: $settings.fullScreenStartup)
                Toggle("Keep Floating Mini Mode Always on Top", isOn: $settings.floatingAlwaysOnTop)

                Divider().overlay(MitraColors.primaryCyan.opacity(0.15))
                settingRow("GPU",monitor.gpuName)
                settingRow("CPU / Memory / Energy", String(format: "%.1f%% CPU · %.0f MB RAM · %@ energy", monitor.processCPUPercent, monitor.processMemoryMB, monitor.energyImpactLabel))
                settingRow("Power & Thermals", "\(monitor.powerSourceLabel) · Thermal: \(monitor.thermalLabel)")
            }
        }

        HoloPanel(title: "Appearance & Hardware") {
            VStack(alignment: .leading, spacing: 10) {
                Picker("Theme", selection: $theme) { Text("System").tag(0); Text("Light").tag(1); Text("Dark").tag(2) }
                Picker("Accent", selection: $accent) { Text("Cyan / Indigo").tag(0); Text("Teal").tag(1); Text("Rose").tag(2) }
                Text(hardware).font(MitraFonts.techLabel(10.5)).foregroundStyle(MitraColors.secondaryText).textSelection(.enabled)
                HStack {
                    Button("Refresh status") {
                        hardware = Hardware.report
                        permissions = PermissionEngine.snapshot()
                        startup = SMAppService.mainApp.status
                        monitor.sampleSystemMetrics()
                    }
                    Button(startup == .enabled ? "Remove from login items" : "Launch at login") {
                        do {
                            if startup == .enabled { try SMAppService.mainApp.unregister() }
                            else { try SMAppService.mainApp.register() }
                            startup = SMAppService.mainApp.status
                            if startup == .requiresApproval { SMAppService.openSystemSettingsLoginItems() }
                        } catch { a.warning = error.localizedDescription }
                    }
                }.buttonStyle(.bordered)
            }
        }
    }

    private func settingRow(_ label: String, _ value: String) -> some View {
        HStack {
            Text(label).font(.system(size: 12.5)).foregroundStyle(MitraColors.secondaryText)
            Spacer()
            Text(value).font(.system(size: 12.5, weight: .medium)).foregroundStyle(MitraColors.whiteText)
        }
    }

    private func permRow(_ name: String, _ status: String, granted: Bool, pane: String, promptAX: Bool = false) -> some View {
        HStack {
            Text(name).foregroundStyle(MitraColors.whiteText)
            Spacer()
            Text(status).foregroundStyle(granted ? MitraColors.verifiedGreen : MitraColors.amberWarning)
            if !granted {
                Button("Settings…") {
                    if promptAX { _ = PermissionEngine.promptAccessibilityIfNeeded() }
                    PermissionEngine.openPrivacyPane(pane)
                }.buttonStyle(.bordered).controlSize(.small)
            }
        }
    }
}
