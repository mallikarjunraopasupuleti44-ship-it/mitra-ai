import AppKit
import SwiftUI

struct FloatingMiniView: View {
    @ObservedObject var a: Assistant
    @ObservedObject var v: Voice
    @ObservedObject var settings: MitraGraphicsSettings
    let monitor: MitraPerformanceMonitor

    private var visualState: MitraVisualState {
        MitraVisualState.resolve(phase: v.phase, running: a.running)
    }

    private var accent: Color {
        switch visualState {
        case .error: return MitraColors.errorRed
        case .speaking, .success: return MitraColors.verifiedGreen
        case .recording, .wakeDetected: return MitraColors.amberWarning
        default: return MitraColors.primaryCyan
        }
    }

    var body: some View {
        ZStack {
            MitraColors.background
            PrecisionField(highContrast:settings.highContrast)

            VStack(spacing: 0) {
                miniHeader

                MitraCoreStageView(
                    visualState: visualState,
                    wakePulse: v.wakePulse,progress:a.progressFraction,outcome:a.outcomeTime,failed:a.lastRunFailed,
                    levels:v.levels,
                    micLive: v.live,
                    isSpeaking: v.speaking,
                    isFloatingMini: true,
                    cameraPreset: a.cameraPreset,
                    settings: settings,
                    monitor: monitor,
                    onTapCore: { a.manual() }
                )
                .frame(maxWidth: .infinity, maxHeight: .infinity)

                if !a.lastVerifiedEvent.isEmpty || a.running {
                    Text(a.running ? (a.currentStage?.rawValue ?? "Executing…") : a.lastVerifiedEvent)
                        .font(.system(size: 10.5, weight: .medium, design: .monospaced))
                        .foregroundStyle(a.lastRunFailed ? MitraColors.errorRed : (a.running ? MitraColors.primaryCyan : MitraColors.verifiedGreen))
                        .lineLimit(1)
                        .padding(.horizontal, 12)
                        .padding(.vertical, 5)
                        .background(MitraColors.secondarySurface.opacity(0.88), in: Capsule())
                        .overlay(Capsule().stroke(accent.opacity(0.25), lineWidth: 0.7))
                }

                if v.permission == .notDetermined && !a.running && !v.speaking {
                    Text("Enable voice control").font(.headline)
                    Text("Allow microphone access to use “Hey Mitra”.").font(.callout).foregroundStyle(MitraColors.secondaryText)
                    Button("Enable Microphone") { v.enable() }
                        .buttonStyle(.borderedProminent).padding(.vertical,10)
                } else {
                    CommandConsole(a:a,v:v,settings:settings,isCompact:true)
                }
            }
        }.ignoresSafeArea(.container,edges:.top)
    }

    private var miniHeader: some View {
        HStack(spacing: 8) {
            Spacer().frame(width: 72)
            Text("MITRA").font(.system(size:14,weight:.semibold)).tracking(2.5)
            Spacer()

            if v.permission == .authorized {
            Button {
                if v.active { v.mute() } else { v.enable() }
            } label: {
                Image(systemName: v.live ? "mic.fill" : "mic.slash")
                    .font(.system(size: 12))
                    .foregroundStyle(v.live ? MitraColors.primaryCyan : MitraColors.secondaryText)
            }
            .buttonStyle(MagneticSurfaceButtonStyle())
            .help(v.background ? "Disable wake listening" : "Enable wake listening")
            }

            Button {
                settings.floatingAlwaysOnTop.toggle()
            } label: {
                Image(systemName: settings.floatingAlwaysOnTop ? "pin.fill" : "pin.slash")
                    .font(.system(size: 11.5))
                    .foregroundStyle(settings.floatingAlwaysOnTop ? MitraColors.primaryCyan : MitraColors.secondaryText)
            }
            .buttonStyle(MagneticSurfaceButtonStyle())
            .help("Toggle always on top")

            Button {
                NSApp.windows.first(where: { $0.title == "Mitra" })?.orderOut(nil)
            } label: {
                Image(systemName: "menubar.rectangle")
                    .font(.system(size: 12))
                    .foregroundStyle(MitraColors.secondaryText)
            }
            .buttonStyle(MagneticSurfaceButtonStyle())
            .help("Minimize to menu bar")

            Button {
                withAnimation(MitraMotion.spatial) { a.compact = false }
            } label: {
                Image(systemName: "arrow.up.left.and.arrow.down.right")
                    .font(.system(size: 12))
                    .foregroundStyle(MitraColors.primaryCyan)
            }
            .buttonStyle(MagneticSurfaceButtonStyle())
            .help("Expand to MITRA Cockpit")
        }
        .padding(.horizontal, 14)
        .padding(.top, 11)
        .padding(.bottom, 4)
    }
}
