import SwiftUI

struct CommandConsole: View {
    @ObservedObject var a: Assistant
    @ObservedObject var v: Voice
    @ObservedObject var settings: MitraGraphicsSettings
    @LocalState private var typing = false
    @LocalState private var holding = false
    @LocalState private var details = false
    @FocusState private var focused: Bool
    var isCompact = false

    private var tint: Color {
        if v.phase == .error || v.phase == .permission { return MitraColors.amberWarning }
        if v.speaking { return MitraColors.verifiedGreen }
        return MitraColors.primaryCyan
    }

    private var hint: String {
        if v.phase == .permission { return "Allow access in macOS Privacy & Security" }
        if v.speaking { return v.caption }
        if v.phase == .followUp && !v.response.isEmpty && v.partial.isEmpty { return v.response }
        if !v.partial.isEmpty { return v.partial }
        if v.phase == .awaitingConfirmation { return v.live ? "Say yes or no" : "Review this action" }
        if a.running { return a.activePlan?.steps.dropFirst(a.activeStepIndex).first?.title ?? a.activeMissionQuery }
        if v.phase == .followUp { return v.continuous ? "Speak without a wake word" : "What’s next?" }
        if v.phase == .command { return "Speak naturally. Pause to finish." }
        if v.phase == .wake { return "Say “Hey Mitra” or “Mitra”" }
        if !v.issue.isEmpty { return v.issue }
        if v.phase == .off { return isCompact ? "Talk to Mitra" : "Start a conversation" }
        return v.state
    }

    var body: some View {
        HStack(spacing: isCompact ? 6 : 12) {
            Button { a.manual() } label: {
                ZStack {
                    Circle().fill(LinearGradient(colors:[tint,Color(red:0.27,green:0.68,blue:0.88)],startPoint:.topLeading,endPoint:.bottomTrailing))
                    Circle().stroke(tint.opacity(0.38), lineWidth: 1)
                    Circle().trim(from: 0, to: v.pauseFraction).stroke(tint, style: StrokeStyle(lineWidth: 3, lineCap: .round))
                        .rotationEffect(.degrees(-90)).scaleEffect(1.12)
                    Image(systemName: v.command ? "waveform" : "mic.fill")
                        .font(.system(size: isCompact ? 15 : 20, weight: .medium))
                }
                .frame(width: isCompact ? 34 : 52, height: isCompact ? 34 : 52)
                .foregroundStyle(MitraColors.background)
                .shadow(color: tint.opacity(0.22), radius: 10)
            }
            .help(v.command ? "End conversation" : "Listen now  ⌥⌘M")
            .accessibilityLabel(v.command ? "End conversation" : "Start conversation")
            .disabled(a.review != nil)
            if typing {
                TextField("Type a command", text: $a.draft).textFieldStyle(.plain)
                    .font(.system(size: 15)).focused($focused)
                    .onSubmit { submit() }
                    .onExitCommand { typing = false }
                icon("arrow.up.circle.fill", "Run typed command") { submit() }
                    .disabled(a.draft.clean.isEmpty || a.running)
            } else {
                VStack(alignment: .leading, spacing: 4) {
                    HStack(spacing: 6) {
                        Circle().fill(v.live || v.speaking ? tint : MitraColors.mutedText).frame(width: 6, height: 6)
                        Text(v.phase == .off ? "MICROPHONE OFF" : v.state.uppercased())
                        if let seconds = v.remaining { Text("· \(seconds)s").monospacedDigit() }
                    }
                    .font(.system(size: 11, weight: .semibold)).tracking(0.7).foregroundStyle(tint)
                    .lineLimit(1).minimumScaleFactor(0.8)
                    Text(hint).font(.system(size: isCompact ? 13 : 17, weight: .medium))
                        .foregroundStyle(MitraColors.whiteText).lineLimit(isCompact ? 1 : 2)
                }.frame(maxWidth: .infinity, alignment: .leading)
                if !isCompact && !a.running {
                    if v.live || v.speaking { history }
                    Label("Hold",systemImage:"waveform").font(.system(size: 13, weight: .medium))
                        .foregroundStyle(holding ? tint : MitraColors.secondaryText)
                        .padding(.horizontal, 10).padding(.vertical, 7)
                        .background(.white.opacity(0.05), in: Capsule())
                        .gesture(DragGesture(minimumDistance: 0).onChanged { _ in
                            if !holding { holding = true; v.beginPushToTalk() }
                        }.onEnded { _ in holding = false; v.finishPushToTalk() })
                        .help("Hold to talk")
                }
            }
            if a.running {
                icon(a.paused ? "play.fill" : "pause.fill", a.paused ? "Resume workflow" : "Pause between steps") { a.paused.toggle() }
            }
            if !isCompact || v.active || a.running || v.phase == .finalizing {
                icon("stop.fill", "Stop this conversation or workflow") { a.stop() }.foregroundStyle(v.active || a.running ? MitraColors.amberWarning : MitraColors.mutedText)
                    .disabled(!v.active && !a.running && v.phase != .finalizing)
            }
            icon(typing ? "waveform" : "keyboard", typing ? "Voice controls" : "Type a command") {
                typing.toggle()
                focused = typing
            }
            if !isCompact {
                icon("clock.arrow.circlepath", "Voice diagnostics and timeline") { details.toggle() }
                    .popover(isPresented: $details, arrowEdge: .top) {
                        ScrollView {
                            VoiceDiagnostics(v: v)
                            ForEach(Array(a.timeline.enumerated()), id: \.offset) { _, event in
                                Text(event).font(.body).frame(maxWidth: .infinity, alignment: .leading)
                            }
                        }.padding().frame(width: 500, height: 510).preferredColorScheme(.dark)
                    }
            }
        }
        .buttonStyle(.plain).foregroundStyle(MitraColors.secondaryText)
        .padding(.horizontal, isCompact ? 8 : 15).padding(.vertical, isCompact ? 7 : 13)
        .opticPane(isCompact ? 18 : 29)
        .overlay(RoundedRectangle(cornerRadius:isCompact ? 18 : 29,style:.continuous)
            .strokeBorder(tint.opacity(v.live || v.speaking ? 0.48 : 0.09),lineWidth:1))
        .padding(.horizontal,isCompact ? 9 : 12).padding(.bottom,isCompact ? 9 : 0)
        .onChange(of: v.phase) { _, next in if next == .command || next == .detected { typing = false } }
    }

    private var history: some View {
        MeterBars(levels:v.levels,tint:tint).frame(height:32)
    }

    private func icon(_ name: String, _ help: String, _ action: @escaping () -> Void) -> some View {
        Button(action: action) { Image(systemName: name).font(.system(size: 17, weight: .medium)).frame(width: 26, height: 32).contentShape(Rectangle()) }
            .accessibilityLabel(help).help(help)
    }

    private func submit() {
        guard !a.running, !a.draft.clean.isEmpty else { return }
        a.send()
        typing = false
    }
}

struct MeterBars: View {
    @ObservedObject var levels: VoiceMeter
    let tint: Color
    var body: some View {
        Canvas { context, size in
            let step = size.width / 18
            for (i,value) in levels.history.enumerated() {
                let h = 4 + CGFloat(value)*min(30,size.height-4)
                let rect = CGRect(x:CGFloat(i)*step,y:(size.height-h)/2,width:step*0.48,height:h)
                context.fill(Path(roundedRect:rect,cornerRadius:2),with:.color(tint))
            }
        }.frame(idealWidth:96,maxWidth:125)
    }
}
