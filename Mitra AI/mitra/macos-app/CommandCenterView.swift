import SwiftUI
import AVFoundation

struct CommandCenterView: View {
    @ObservedObject var a: Assistant
    @ObservedObject var v: Voice
    @ObservedObject var settings: MitraGraphicsSettings
    let monitor: MitraPerformanceMonitor
    var immersive = false
    @LocalState private var resultVisible = false
    @LocalState private var reset = UUID()
    @LocalState private var typing = false
    @FocusState private var focused: Bool

    private var visual: MitraVisualState {
        if resultVisible && v.phase == .off {
            return a.lastRunFailed ? .error : .success
        }
        return MitraVisualState.resolve(phase:v.phase,running:a.running)
    }
    private var motion: Animation? { settings.reduceMotionActive ? nil : MitraMotion.spatial }
    private var onboard: Bool {
        v.permission != .authorized && !v.speaking && !a.running && !resultVisible
    }
    private var prompt: String {
        if !v.partial.isEmpty { return v.partial }
        if v.speaking { return v.caption }
        if v.phase == .awaitingConfirmation { return "Say yes or no." }
        if a.running { return a.activeMissionQuery }
        if v.phase == .error { return v.issue }
        if v.phase == .command { return "I’m listening." }
        if v.phase == .starting { return v.state }
        if resultVisible && !v.response.isEmpty { return v.response }
        if v.phase == .followUp { return "What’s next?" }
        if v.phase == .wake { return v.wakeTestCaption.isEmpty ? "Ready when you are." : v.wakeTestCaption }
        if v.phase == .off { return "Start a conversation" }
        return v.state
    }

    var body: some View {
        GeometryReader { geo in
            let w = geo.size.width, h = geo.size.height
            let small = h < 575
            let wide = w >= 1080
            let footer: CGFloat = small ? 133 : 179
            let stage = min(h - footer, w * 0.78)
            let center = CGPoint(x:w/2,y:(h-footer)/2)
            ZStack {
                PrecisionField(highContrast:settings.highContrast,centerY:center.y,radius:stage*0.447)
                    .overlay(alignment:.top) { LinearGradient(colors:[MitraColors.background,.clear],startPoint:.top,endPoint:.bottom).frame(height:60) }
                MitraCoreStageView(visualState:visual,wakePulse:v.wakePulse,progress:a.progressFraction,
                    outcome:a.outcomeTime,failed:a.lastRunFailed,reset:reset,
                    levels:v.levels,micLive:v.live,isSpeaking:v.speaking,
                    cameraPreset:a.cameraPreset,settings:settings,monitor:monitor,onTapCore:{
                        if a.review == nil && !a.running && !onboard { a.manual() }
                    })
                    .frame(width:min(w,stage*1.55),height:stage)
                    .position(center)
                if a.running || resultVisible || a.showLeftRail || a.showTelemetryPanel {
                    panels(wide:wide, height:h-footer)
                        .padding(.bottom,footer)
                        .transition(.opacity.combined(with:.move(edge:.trailing)))
                }
                VStack(spacing:0) {
                    Spacer()
                    caption(small:small)
                        .frame(maxWidth:min(w-150,810),maxHeight:small ? 59 : 83)
                    controls
                        .frame(height:small ? 62 : 70)
                        .padding(.bottom,small ? 12 : 26)
                }
                VStack {
                    Spacer()
                    HStack(spacing:6) {
                        InstrumentButton(symbol:"clock.arrow.circlepath",label:"Activity",selected:a.showLeftRail,size:40) {
                            a.showLeftRail.toggle()
                            if a.showLeftRail { a.showTelemetryPanel = false }
                        }
                        Spacer()
                        camera
                        InstrumentButton(symbol:"gauge.with.dots.needle.67percent",label:"Instruments",selected:a.showTelemetryPanel,size:40) {
                            a.showTelemetryPanel.toggle()
                            if a.showTelemetryPanel && !a.running { a.showLeftRail = false }
                        }
                    }.padding(.horizontal,24).padding(.bottom,small ? 22 : 40)
                }
            }
            .frame(width:w,height:h)
            .animation(motion,value:a.running || resultVisible)
            .animation(motion,value:a.showLeftRail)
            .animation(motion,value:a.showTelemetryPanel)
            .animation(motion,value:typing)
            .animation(motion,value:onboard)
        }
        .task(id:a.outcomeTime) {
            guard let time = a.outcomeTime else { resultVisible = false; return }
            let remaining = 4 - Date().timeIntervalSince(time)
            guard remaining > 0 else { resultVisible = false; return }
            resultVisible = true
            try? await Task.sleep(for:.seconds(remaining))
            if !Task.isCancelled { resultVisible = false }
        }
        .onChange(of:a.running) { _, running in if running { typing = false } }
        .onChange(of:v.phase) { _, phase in
            if phase == .command || phase == .detected { typing = false }
        }
    }

    private func panels(wide: Bool, height: CGFloat) -> some View {
        HStack {
            Spacer()
            Group {
                if a.showTelemetryPanel && !a.running {
                    TelemetrySidebar(a:a,v:v,ctx:a.context,settings:settings,monitor:monitor)
                } else if a.showLeftRail && !a.running {
                    LeftIntelligenceRail(a:a,v:v,ctx:a.context,settings:settings)
                } else {
                    VStack(alignment:.leading,spacing:11) {
                        HStack {
                            Image(systemName:a.running ? "bolt" : a.lastRunFailed ? "exclamationmark.triangle" : "checkmark.circle")
                                .foregroundStyle(a.lastRunFailed ? MitraColors.amberWarning : MitraColors.primaryCyan)
                            Text(a.running ? (a.currentStage?.rawValue ?? "Working") : a.lastRunFailed ? "Action stopped" : "Completed").eyebrow()
                            Spacer()
                            if !a.running {
                                InstrumentButton(symbol:"xmark",label:"Dismiss",size:24) { resultVisible = false }
                            }
                        }
                        if a.running, let plan = a.activePlan {
                            Text(plan.steps.dropFirst(a.activeStepIndex).first?.title ?? a.activeMissionQuery)
                            ProgressView(value:Double(a.progressFraction))
                            Text("\(Int((a.progressFraction*Float(plan.steps.count)).rounded())) of \(plan.steps.count) steps verified")
                                .font(.callout).foregroundStyle(MitraColors.secondaryText)
                        } else {
                            Text(a.lastRunFailed ? v.automationError : a.lastVerifiedEvent).lineLimit(4)
                        }
                    }.padding(18).opticPane()
                }
            }.frame(width:wide ? 263 : 218).frame(maxHeight:height-32)
        }.padding(.trailing,wide ? 34 : 16)
    }

    private func caption(small: Bool) -> some View {
        VStack(spacing:small ? 4 : 8) {
            if onboard {
                Text(v.permission == .notDetermined ? "Enable voice control" : "Microphone access is \(v.permissionLabel.lowercased())")
                    .font(.system(size:(small ? 23 : 29)*settings.interfaceScale,weight:.medium)).tracking(0.2)
                Text(v.permission == .notDetermined ? "Allow microphone access to use “Hey Mitra”." : "Check Microphone in System Settings → Privacy & Security.")
                    .font(.system(size:small ? 14 : 16)).foregroundStyle(MitraColors.secondaryText)
            } else {
                Text(prompt).font(.system(size:(prompt.count > 65 ? 18 : small ? 22 : 28)*settings.interfaceScale,weight:.medium))
                    .foregroundStyle(v.phase == .error ? MitraColors.amberWarning : MitraColors.whiteText)
                    .lineLimit(2).minimumScaleFactor(0.78).truncationMode(v.partial.isEmpty ? .tail : .head)
                    .contentTransition(.opacity).animation(motion,value:v.speaking)
                if v.phase == .followUp && v.partial.isEmpty && a.context.activeLessonTopic != nil {
                    Text("Say “Continue”, “Example” or “Quiz me”").font(.system(size:15)).foregroundStyle(MitraColors.primaryCyan)
                } else if v.phase == .off && !resultVisible {
                    Text("Click the crystal to speak once.").font(.system(size:15)).foregroundStyle(MitraColors.secondaryText)
                } else if v.phase == .wake && v.live && v.wakeLoaded {
                    Text("Say “Hey Mitra” or “Mitra”").foregroundStyle(MitraColors.secondaryText).font(.system(size:15))
                } else if let remaining = v.remaining {
                    Text("Listening for \(remaining)s").monospacedDigit().foregroundStyle(MitraColors.secondaryText)
                }
            }
        }.multilineTextAlignment(.center)
    }

    private var controls: some View {
        HStack(spacing:13) {
            Menu {
                Button("Open Safari") { a.send("Safari open chey") }
                Button("Open WhatsApp") { a.send("Open WhatsApp") }
                Button("Learn Java") { a.send("Explain Java") }
                Button("Learn Python") { a.send("Teach me Python") }
                if a.context.activeLessonTopic != nil {
                    Button("Continue lesson") { a.send("Continue") }
                    Button("Quiz me") { a.send("Quiz me") }
                }
                Button("Open Downloads") { a.send("Open Downloads") }
            } label: { Image(systemName:"plus").font(.system(size:18)).frame(width:34,height:36) }
                .menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize().disabled(a.running)
                .help("Quick actions").accessibilityLabel("Quick actions")
            if typing {
                TextField("Type a command",text:$a.draft).textFieldStyle(.plain).font(.system(size:16))
                    .frame(width:306).focused($focused)
                    .onSubmit { submit() }.onExitCommand { typing = false }
                InstrumentButton(symbol:"arrow.up.circle.fill",label:"Send",action:submit)
                    .disabled(a.draft.clean.isEmpty || a.running)
            } else if onboard || v.phase == .error || (!v.background && v.phase == .off) {
                Button {
                    if v.permission == .denied || v.permission == .restricted {
                        PermissionEngine.openPrivacyPane("Privacy_Microphone")
                    } else { v.enable() }
                } label: {
                    Label(v.permission == .notDetermined ? "Enable Microphone" : onboard ? "Open System Settings" : v.phase == .error ? "Retry microphone" : "Enable “Hey Mitra”",systemImage:"mic.fill")
                        .font(.system(size:15,weight:.semibold)).padding(.horizontal,24).frame(height:44)
                        .foregroundStyle(Color(red:0.018,green:0.082,blue:0.156))
                        .background(LinearGradient(colors:[Color(red:0.74,green:0.96,blue:1),MitraColors.primaryCyan,Color(red:0.31,green:0.73,blue:1)],startPoint:.topLeading,endPoint:.bottomTrailing),in:Capsule())
                        .shadow(color:MitraColors.electricBlue.opacity(0.42),radius:14)
                }.buttonStyle(.plain).disabled(v.phase == .permission && v.permission == .notDetermined)
            } else {
                if !a.running {
                    InstrumentButton(symbol:"mic.fill",label:v.command ? "End conversation" : "Listen now",selected:v.command,size:44) { a.manual() }
                    MeterBars(levels:v.levels,tint:MitraColors.primaryCyan)
                        .frame(width:125,height:42).contentShape(Rectangle())
                        .gesture(DragGesture(minimumDistance:0).onChanged { _ in
                            if !holding { holding = true; v.beginPushToTalk() }
                        }.onEnded { _ in holding = false; v.finishPushToTalk() })
                        .help("Hold to talk")
                } else {
                    InstrumentButton(symbol:a.paused ? "play.fill" : "pause.fill",label:"Pause or resume workflow") { a.paused.toggle() }
                }
                if v.phase != .wake { InstrumentButton(symbol:"stop.fill",label:"Stop") { a.stop() } }
            }
            InstrumentButton(symbol:typing ? "xmark" : "keyboard",label:typing ? "Close keyboard" : "Type a command",size:40) {
                typing.toggle()
                focused = typing
            }
        }.padding(.horizontal,12).padding(.vertical,8).opticPane(31)
    }

    @LocalState private var holding = false
    private func submit() {
        guard !a.draft.clean.isEmpty && !a.running else { return }
        a.send()
        typing = false
    }
    private var camera: some View {
        Menu {
            ForEach(MitraCameraPreset.allCases) { preset in
                Button(preset.shortLabel.capitalized) { a.cameraPreset = preset; reset = UUID() }
            }
            Divider()
            Button("Reset camera") { a.cameraPreset = .orbit; reset = UUID() }
        } label: {
            Image(systemName:"move.3d").font(.system(size:18)).frame(width:36,height:36)
        }.menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize()
            .accessibilityLabel("Camera").help("Camera presets • Drag to orbit, scroll to zoom, double-click to reset")
    }
}
