import SwiftUI

typealias LocalState<Value> = SwiftUI.State<Value>

enum MitraColors {
    static let background = Color(red: 4/255, green: 10/255, blue: 24/255)
    static let secondarySurface = Color(red: 16/255, green: 25/255, blue: 35/255)
    static let tertiarySurface = Color(red: 20/255, green: 32/255, blue: 45/255)
    static let primaryCyan = Color(red: 121/255, green: 232/255, blue: 1)
    static let electricBlue = Color(red: 52/255, green: 124/255, blue: 1)
    static let whiteText = Color(red: 234/255, green: 245/255, blue: 252/255)
    static let softIce = whiteText
    static let secondaryText = Color(red: 147/255, green: 168/255, blue: 186/255)
    static let mutedText = Color(red: 0.48, green: 0.57, blue: 0.65)
    static let verifiedGreen = Color(red: 75/255, green: 227/255, blue: 190/255)
    static let amberWarning = Color(red: 1, green: 190/255, blue: 114/255)
    static let errorRed = Color(red: 0xFF / 255.0, green: 0x6E / 255.0, blue: 0x83 / 255.0)           // #FF6E83
}

enum MitraMotion {
    static let crisp = Animation.easeOut(duration: 0.22)
    static let spatial = Animation.easeInOut(duration: 0.30)
    static let micro = Animation.easeOut(duration: 0.16)
    static let pulse = Animation.easeInOut(duration: 0.45)
}

enum MitraFonts {
    static func hudTitle(_ size: CGFloat = 15) -> Font {
        .system(size: size, weight: .semibold, design: .default)
    }
    static func sectionHeader(_ size: CGFloat = 11) -> Font {
        .system(size: size, weight: .semibold, design: .default)
    }
    static func techLabel(_ size: CGFloat = 11) -> Font {
        .system(size: size, weight: .medium, design: .monospaced)
    }
    static func metric(_ size: CGFloat = 15) -> Font {
        .system(size: size, weight: .semibold, design: .monospaced)
    }
}

struct MagneticSurfaceButtonStyle: ButtonStyle {
    var accent: Color = MitraColors.primaryCyan
    @LocalState private var hovering = false

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .scaleEffect(configuration.isPressed ? 0.97 : (hovering ? 1.015 : 1.0))
            .brightness(hovering ? 0.06 : 0)
            .shadow(color: hovering ? accent.opacity(0.22) : .clear, radius: 8, y: 2)
            .animation(MitraMotion.micro, value: configuration.isPressed)
            .animation(MitraMotion.micro, value: hovering)
            .onHover { hovering = $0 }
    }
}

struct PanelEntranceModifier: ViewModifier {
    let delay: Double
    let reduceMotion: Bool
    @LocalState private var appeared = false

    func body(content: Content) -> some View {
        content
            .opacity(appeared || reduceMotion ? 1 : 0)
            .offset(y: appeared || reduceMotion ? 0 : 8)
            .onAppear {
                guard !reduceMotion else { appeared = true; return }
                withAnimation(MitraMotion.spatial.delay(delay)) {
                    appeared = true
                }
            }
    }
}

extension View {
    func mitraEntrance(delay: Double = 0, reduceMotion: Bool = false) -> some View {
        modifier(PanelEntranceModifier(delay: delay, reduceMotion: reduceMotion))
    }
}
