import AppKit
import SwiftUI

struct AssistantView: View {
    @ObservedObject var a: Assistant
    @ObservedObject var v: Voice
    @ObservedObject var settings: MitraGraphicsSettings
    let monitor: MitraPerformanceMonitor

    private var visualState: MitraVisualState {
        MitraVisualState.resolve(phase: v.phase, running: a.running)
    }

    var body: some View {
        VStack(spacing: 0) {
            compactCoreHeader

            if a.turns.isEmpty {
                emptyState
            } else {
                ScrollViewReader { proxy in
                    ScrollView {
                        LazyVStack(alignment: .leading, spacing: 14) {
                            ForEach(a.turns) { turn in
                                TurnCard(turn: turn)
                                    .id(turn.id)
                            }
                        }
                        .padding(.horizontal, 24)
                        .padding(.vertical, 18)
                    }
                    .onChange(of: a.turns.count) { _, _ in
                        if let id = a.turns.last?.id {
                            withAnimation(MitraMotion.spatial) {
                                proxy.scrollTo(id, anchor: .bottom)
                            }
                        }
                    }
                }
            }
        }
    }

    private var compactCoreHeader: some View {
        HStack(spacing: 14) {
            MitraCoreStageView(
                visualState: visualState,
                    wakePulse: v.wakePulse,
                levels:v.levels,
                micLive: v.live,
                isSpeaking: v.speaking,
                isFloatingMini: true,
                cameraPreset: .orbit,
                settings: settings,
                monitor: monitor,
                onTapCore: { a.manual() }
            )
            .frame(width:112,height:95)
            VStack(alignment:.leading,spacing:6) {
                Text("Conversation").font(.system(size:26,weight:.medium))
                Text(v.phase == .off ? "English and Telugu • On this Mac" : v.state)
                    .font(.system(size:14)).foregroundStyle(MitraColors.secondaryText)
            }
            Spacer()
            if !a.turns.isEmpty {
                Button("New conversation") { a.clear() }.buttonStyle(.bordered)
            }
            InstrumentButton(symbol:"scope",label:"Return to Focus") { a.page = .home }
        }.padding(.horizontal,24)
    }

    private var emptyState: some View {
        VStack(spacing:18) {
            Spacer()
            Text("What would you like to do?").font(.system(size:30,weight:.medium))
            HStack(spacing:10) {
                starterPill("Open Safari","Safari open chey")
                starterPill("Open WhatsApp","Open WhatsApp")
                starterPill("Learn Java","Naaku Java explain chey")
            }
            Spacer()
        }.padding(20)
    }

    private func starterPill(_ label: String, _ command: String) -> some View {
        Button { a.send(command) } label: {
            Text(label)
                .font(.system(size: 12, weight: .medium))
                .foregroundStyle(MitraColors.primaryCyan)
                .padding(.horizontal, 11)
                .padding(.vertical, 6)
                .background(MitraColors.tertiarySurface, in: Capsule())
                .overlay(Capsule().stroke(MitraColors.primaryCyan.opacity(0.3), lineWidth: 0.8))
        }
        .buttonStyle(MagneticSurfaceButtonStyle())
    }
}

struct TurnCard: View {
    let turn: Turn
    @LocalState private var copied = false

    private var isUser: Bool { turn.author == "You" }
    private var isError: Bool { turn.author == "Notice" || turn.badge == "ERROR" }
    private var isVerified: Bool { turn.author == "Result" || turn.badge == "VERIFIED" }

    private var accent: Color {
        if isUser { return MitraColors.electricBlue }
        if isError { return MitraColors.errorRed }
        if isVerified { return MitraColors.verifiedGreen }
        return MitraColors.primaryCyan
    }

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: 14, style: .continuous)
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 8) {
                Image(systemName: isUser ? "person.crop.circle.fill" : (isError ? "exclamationmark.triangle.fill" : (isVerified ? "checkmark.seal.fill" : "waveform.circle.fill")))
                    .foregroundStyle(accent)
                    .font(.system(size: 13.5))
                Text(turn.author)
                    .font(.system(size: 14, weight: .medium))
                    .foregroundStyle(accent)
                if let badge = turn.badge {
                    Text(badge)
                        .font(.system(size: 9.5, weight: .semibold, design: .monospaced))
                        .foregroundStyle(MitraColors.whiteText)
                        .padding(.horizontal, 7)
                        .padding(.vertical, 2.5)
                        .background(accent.opacity(0.20), in: Capsule())
                }
                Spacer()
                Text(turn.timestamp.formatted(date: .omitted, time: .shortened))
                    .font(.system(size: 10, design: .monospaced))
                    .foregroundStyle(MitraColors.secondaryText)
                Button {
                    NSPasteboard.general.clearContents()
                    NSPasteboard.general.setString(turn.text, forType: .string)
                    copied = true
                    DispatchQueue.main.asyncAfter(deadline: .now() + 1.2) { copied = false }
                } label: {
                    Image(systemName: copied ? "checkmark" : "doc.on.doc")
                        .font(.system(size: 11.5))
                        .foregroundStyle(copied ? MitraColors.verifiedGreen : MitraColors.secondaryText)
                }
                .buttonStyle(.plain)
                .help("Copy text")
            }

            Text(turn.text)
                .font(.system(size: 16, design: turn.text.contains("{") ? .monospaced : .default))
                .lineSpacing(4)
                .foregroundStyle(MitraColors.whiteText)
                .textSelection(.enabled)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
        .padding(20)
        .background(shape.fill((isUser ? MitraColors.tertiarySurface : MitraColors.secondarySurface).opacity(0.90)))
        .overlay(shape.stroke(accent.opacity(0.11), lineWidth: 0.9))
        .shadow(color: .black.opacity(0.28), radius: 10, y: 4)
    }
}
