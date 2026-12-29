import SwiftUI

struct SubtleGridBackdrop: View {
    var highContrast: Bool = false

    var body: some View {
        ZStack {
            MitraColors.background

            RadialGradient(
                colors: [
                    MitraColors.electricBlue.opacity(0.095),
                    MitraColors.secondarySurface.opacity(0.45),
                    MitraColors.background
                ],
                center: UnitPoint(x: 0.5, y: 0.46),
                startRadius: 24,
                endRadius: 680
            )

            Canvas { ctx, size in
                let step: CGFloat = 44
                let lineAlpha = highContrast ? 0.058 : 0.024
                var grid = Path()
                var x: CGFloat = 0
                while x <= size.width {
                    grid.move(to: CGPoint(x: x, y: 0))
                    grid.addLine(to: CGPoint(x: x, y: size.height))
                    x += step
                }
                var y: CGFloat = 0
                while y <= size.height {
                    grid.move(to: CGPoint(x: 0, y: y))
                    grid.addLine(to: CGPoint(x: size.width, y: y))
                    y += step
                }
                ctx.stroke(grid, with: .color(MitraColors.primaryCyan.opacity(lineAlpha)), lineWidth: 0.5)

                // Subtle precision coordinate rings centered behind the intelligence core
                let center = CGPoint(x: size.width * 0.5, y: size.height * 0.47)
                let baseRadius = min(size.width, size.height) * 0.28
                let ringAlpha = highContrast ? 0.095 : 0.042
                for mult in [1.0, 1.38, 1.78] {
                    let r = baseRadius * mult
                    let rect = CGRect(x: center.x - r, y: center.y - r, width: r * 2, height: r * 2)
                    ctx.stroke(
                        Path(ellipseIn: rect),
                        with: .color(MitraColors.primaryCyan.opacity(ringAlpha / mult)),
                        lineWidth: 0.65
                    )
                }
            }
            .allowsHitTesting(false)
        }
        .ignoresSafeArea()
    }
}

struct SmokedGlassPanel<Content: View, HoverDetail: View>: View {
    var title: String? = nil
    var subtitle: String? = nil
    var highlighted: Bool = false
    var accent: Color = MitraColors.primaryCyan
    @ViewBuilder let content: () -> Content
    var hoverDetail: (() -> HoverDetail)?

    @LocalState private var hovering = false

    init(
        title: String? = nil,
        subtitle: String? = nil,
        highlighted: Bool = false,
        accent: Color = MitraColors.primaryCyan,
        @ViewBuilder content: @escaping () -> Content,
        @ViewBuilder hoverDetail: @escaping () -> HoverDetail
    ) {
        self.title = title
        self.subtitle = subtitle
        self.highlighted = highlighted
        self.accent = accent
        self.content = content
        self.hoverDetail = hoverDetail
    }

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: 14, style: .continuous)
        VStack(alignment: .leading, spacing: 11) {
            if let title {
                HStack(spacing: 8) {
                    RoundedRectangle(cornerRadius: 1.5)
                        .fill(
                            LinearGradient(
                                colors: [accent, accent.opacity(0.35)],
                                startPoint: .top,
                                endPoint: .bottom
                            )
                        )
                        .frame(width: 2.5, height: 12)

                    Text(title)
                        .font(.system(size: 16, weight: .semibold))
                        .foregroundStyle(MitraColors.whiteText)

                    Spacer(minLength: 6)

                    if let subtitle {
                        Text(subtitle)
                            .font(.system(size: 11, weight: .semibold))
                            .tracking(0.8)
                            .foregroundStyle(highlighted ? accent : MitraColors.secondaryText)
                            .padding(.horizontal, 7)
                            .padding(.vertical, 2.5)
                            .background(
                                (highlighted ? accent : MitraColors.tertiarySurface).opacity(highlighted ? 0.16 : 0.85),
                                in: Capsule()
                            )
                            .overlay(
                                Capsule().stroke((highlighted ? accent : MitraColors.mutedText).opacity(0.28), lineWidth: 0.6)
                            )
                    }
                }
            }

            content()

            if hovering, let hoverDetail {
                Divider().overlay(accent.opacity(0.16))
                hoverDetail()
                    .transition(.opacity.combined(with: .move(edge: .top)))
            }
        }
        .padding(20)
        .background(
            shape
                .fill(LinearGradient(colors: [Color(red: 0.09, green: 0.13, blue: 0.19).opacity(hovering ? 0.96 : 0.78), MitraColors.secondarySurface.opacity(0.96)], startPoint: .topLeading, endPoint: .bottomTrailing))
                .background(.ultraThinMaterial, in: shape)
        )
        .overlay(
            shape
                .stroke(
                    LinearGradient(
                        colors: [
                            (highlighted ? accent : MitraColors.softIce).opacity(hovering ? 0.36 : (highlighted ? 0.42 : 0.18)),
                            MitraColors.electricBlue.opacity(hovering ? 0.20 : 0.08),
                            MitraColors.tertiarySurface.opacity(0.35)
                        ],
                        startPoint: .topLeading,
                        endPoint: .bottomTrailing
                    ),
                    lineWidth: highlighted || hovering ? 1.05 : 0.75
                )
        )
        .shadow(color: .black.opacity(0.38), radius: 14, y: 6)
        .shadow(color: (highlighted || hovering) ? accent.opacity(0.08) : .clear, radius: 10)
        .animation(MitraMotion.micro, value: hovering)
        .animation(MitraMotion.micro, value: highlighted)
        .onHover { hovering = $0 }
    }
}

extension SmokedGlassPanel where HoverDetail == EmptyView {
    init(
        title: String? = nil,
        subtitle: String? = nil,
        highlighted: Bool = false,
        accent: Color = MitraColors.primaryCyan,
        @ViewBuilder content: @escaping () -> Content
    ) {
        self.title = title
        self.subtitle = subtitle
        self.highlighted = highlighted
        self.accent = accent
        self.content = content
        self.hoverDetail = nil
    }
}

struct HoloPanel<Content: View>: View {
    var title: String? = nil
    var subtitle: String? = nil
    var highlighted: Bool = false
    var accent: Color = MitraColors.primaryCyan
    @ViewBuilder let content: () -> Content

    var body: some View {
        SmokedGlassPanel(
            title: title,
            subtitle: subtitle,
            highlighted: highlighted,
            accent: accent,
            content: content
        )
    }
}

struct CircularTelemetryGauge: View {
    let value: Double // 0...1
    let label: String
    let valueText: String
    var accent: Color = MitraColors.primaryCyan
    var size: CGFloat = 62

    var body: some View {
        VStack(spacing: 6) {
            ZStack {
                Circle()
                    .stroke(MitraColors.tertiarySurface.opacity(0.95), lineWidth: 4.5)
                Circle()
                    .stroke(MitraColors.mutedText.opacity(0.18), lineWidth: 1)
                    .padding(4.5)
                Circle()
                    .trim(from: 0, to: CGFloat(max(0.03, min(1.0, value))))
                    .stroke(
                        AngularGradient(
                            colors: [accent.opacity(0.55), accent],
                            center: .center
                        ),
                        style: StrokeStyle(lineWidth: 4.5, lineCap: .round)
                    )
                    .rotationEffect(.degrees(-90))
                    .animation(MitraMotion.spatial, value: value)
                Text(valueText)
                    .font(MitraFonts.metric(12.5))
                    .foregroundStyle(MitraColors.whiteText)
            }
            .frame(width: size, height: size)

            Text(label.uppercased())
                .font(.system(size: 10, weight: .medium, design: .monospaced))
                .tracking(0.6)
                .foregroundStyle(MitraColors.secondaryText)
                .lineLimit(1)
        }
    }
}

struct LiveWaveformHUD: View {
    let micLevel: Float
    let speechLevel: Float
    let micLive: Bool
    let isSpeaking: Bool
    @ObservedObject var settings: MitraGraphicsSettings
    var compactDock: Bool = false

    var body: some View {
        let active = micLive || isSpeaking
        let level = isSpeaking ? speechLevel : micLevel
        let tint = isSpeaking ? MitraColors.verifiedGreen : MitraColors.primaryCyan
        let modeText = isSpeaking ? "VOICE OUT" : (micLive ? "AUDIO IN" : "MIC OFF")
        let count = compactDock ? 18 : 30

        HStack(spacing: 10) {
            HStack(spacing: 5) {
                Circle()
                    .fill(active ? tint : MitraColors.mutedText.opacity(0.5))
                    .frame(width: 5.5, height: 5.5)
                Text(modeText)
                    .font(.system(size: compactDock ? 9.5 : 10, weight: .semibold, design: .monospaced))
                    .tracking(0.9)
                    .foregroundStyle(active ? tint : MitraColors.secondaryText)
            }

            HStack(spacing: compactDock ? 2.2 : 3) {
                ForEach(0..<count, id: \.self) { idx in
                    let mid = Double(count - 1) * 0.5
                    let norm = abs(Double(idx) - mid) / max(1.0, mid)
                    let envelope = max(0.28, 1.0 - norm * 0.68)
                    let mod = 0.55 + 0.45 * abs(sin(Double(idx) * 0.72 + Double(level) * 14.0))
                    let amp = active ? max(0.06, Double(level) * settings.voiceVizSensitivity * envelope * mod) : 0.0
                    let maxBarHeight: CGFloat = compactDock ? 18.0 : 24.0
                    Capsule()
                        .fill(active ? tint.opacity(0.88) : MitraColors.mutedText.opacity(0.28))
                        .frame(width: compactDock ? 2.0 : 2.4, height: CGFloat(3.0 + min(1.0, amp) * maxBarHeight))
                }
            }
            .frame(height: compactDock ? 20 : 26)
            .animation(.easeOut(duration: 0.07), value: level)

            if active {
                Text("\(Int(min(1.0, level * Float(settings.voiceVizSensitivity)) * 100))%")
                    .font(.system(size: 11, weight: .semibold))
                    .foregroundStyle(MitraColors.whiteText)
                    .frame(width: 34, alignment: .trailing)
            }
        }
        .padding(.horizontal, compactDock ? 10 : 14)
        .padding(.vertical, compactDock ? 5 : 7)
        .background(MitraColors.secondarySurface.opacity(0.84), in: Capsule())
        .overlay(Capsule().stroke((active ? tint : MitraColors.mutedText).opacity(active ? 0.36 : 0.22), lineWidth: 0.8))
    }
}

struct ActionNotificationBanner: View {
    let isRunning: Bool
    let isError: Bool
    let stage: PipelineStage?
    let mission: String
    let activeStepTitle: String?
    let stepProgress: String?
    let verifiedText: String

    var body: some View {
        let accent: Color = isError ? MitraColors.errorRed : (isRunning ? MitraColors.primaryCyan : MitraColors.verifiedGreen)
        if isRunning || !verifiedText.isEmpty {
            HStack(spacing: 11) {
                ZStack {
                    Circle()
                        .fill(accent.opacity(0.16))
                        .frame(width: 28, height: 28)
                    Image(systemName: isError ? "exclamationmark.triangle.fill" : (isRunning ? "bolt.horizontal.circle.fill" : "checkmark.shield.fill"))
                        .foregroundStyle(accent)
                        .font(.system(size: 13.5, weight: .semibold))
                }

                VStack(alignment: .leading, spacing: 2) {
                    HStack(spacing: 6) {
                        Text(isRunning ? (stage?.rawValue.uppercased() ?? "EXECUTING") : (isError ? "ATTENTION" : "VERIFIED"))
                            .font(.system(size: 11, weight: .semibold))
                            .tracking(0.8)
                            .foregroundStyle(accent)
                        if let stepProgress, isRunning {
                            Text("STEP \(stepProgress)")
                                .font(.system(size: 9.5, weight: .medium, design: .monospaced))
                                .foregroundStyle(MitraColors.secondaryText)
                        }
                    }
                    Text(isRunning ? (activeStepTitle ?? mission) : verifiedText)
                        .font(.system(size: 12.5, weight: .medium))
                        .foregroundStyle(MitraColors.whiteText)
                        .lineLimit(1)
                }

                Spacer(minLength: 4)

                if isRunning {
                    ProgressView()
                        .controlSize(.small)
                        .tint(accent)
                }
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 9)
            .frame(maxWidth: 440)
            .background(MitraColors.secondarySurface.opacity(0.92), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(accent.opacity(0.42), lineWidth: 0.9))
            .shadow(color: .black.opacity(0.35), radius: 12, y: 4)
            .transition(.move(edge: .top).combined(with: .opacity))
            .animation(MitraMotion.crisp, value: isRunning)
        }
    }
}

struct MitraCoreStageView: View {
    let visualState: MitraVisualState
    var wakePulse: Date? = nil
    var progress: Float = 0
    var outcome: Date? = nil
    var failed = false
    var reset: UUID? = nil
    @ObservedObject var levels: VoiceMeter
    private var micLevel: Float { levels.input }
    private var speechLevel: Float { levels.output }
    let micLive: Bool
    let isSpeaking: Bool
    var isFloatingMini: Bool = false
    var cameraPreset: MitraCameraPreset = .orbit
    @ObservedObject var settings: MitraGraphicsSettings
    let monitor: MitraPerformanceMonitor
    var onTapCore: (() -> Void)?

    @LocalState private var anchors: [MitraProjectedAnchor] = []

    var body: some View {
        ZStack {
            if monitor.isMetalAvailable {
                MitraCore3DView(
                    visualState: visualState,
                    wakePulse: wakePulse,progress:progress,outcome:outcome,failed:failed,reset:reset,
                    micLevel: micLevel,
                    speechLevel: speechLevel,
                    micLive: micLive,
                    isSpeaking: isSpeaking,
                    isFloatingMini: isFloatingMini,
                    cameraPreset: cameraPreset,
                    settings: settings,
                    monitor: monitor,
                    onTapCore: onTapCore,
                    onAnchorsUpdated: { next in
                        anchors = next
                    }
                )
            } else {
                SoftwareFallbackCore(visualState: visualState, level: isSpeaking ? speechLevel : micLevel)
                    .onTapGesture { onTapCore?() }
            }

            if !isFloatingMini && cameraPreset == .coreDetail {
                GeometryReader { geo in
                    ForEach(anchors) { anchor in
                        let clampedX = min(max(86, anchor.point.x + 48), max(90, geo.size.width - 96))
                        let clampedY = min(max(62, anchor.point.y - 12), max(68, geo.size.height - 96))
                        HStack(spacing: 4) {
                            Circle()
                                .fill(MitraColors.primaryCyan.opacity(0.9))
                                .frame(width: 4, height: 4)
                            Rectangle()
                                .fill(MitraColors.primaryCyan.opacity(0.35))
                                .frame(width: 12, height: 1)
                            Text(anchor.label)
                                .font(.system(size: 9.5, weight: .medium, design: .monospaced))
                                .tracking(0.6)
                                .foregroundStyle(MitraColors.softIce.opacity(0.88))
                                .padding(.horizontal, 7)
                                .padding(.vertical, 3)
                                .background(MitraColors.secondarySurface.opacity(0.76), in: RoundedRectangle(cornerRadius: 5, style: .continuous))
                                .overlay(RoundedRectangle(cornerRadius: 5, style: .continuous).stroke(MitraColors.primaryCyan.opacity(0.22), lineWidth: 0.6))
                        }
                        .position(x: clampedX, y: clampedY)
                        .allowsHitTesting(false)
                    }
                }
                .allowsHitTesting(false)
            }
        }
    }
}

private struct SoftwareFallbackCore: View {
    let visualState: MitraVisualState
    let level: Float

    var body: some View {
        let color: Color = visualState == .error ? MitraColors.errorRed : MitraColors.primaryCyan
        ZStack {
            Circle()
                .stroke(color.opacity(0.35), lineWidth: 1.5)
                .frame(width: 220, height: 220)
            Circle()
                .stroke(MitraColors.electricBlue.opacity(0.45), style: StrokeStyle(lineWidth: 1.5, dash: [8, 6]))
                .frame(width: 175, height: 175)
            Circle()
                .fill(RadialGradient(colors: [color.opacity(0.75), MitraColors.electricBlue.opacity(0.25), .clear], center: .center, startRadius: 10, endRadius: 92))
                .frame(width: 145 + CGFloat(level) * 28, height: 145 + CGFloat(level) * 28)
        }
    }
}
