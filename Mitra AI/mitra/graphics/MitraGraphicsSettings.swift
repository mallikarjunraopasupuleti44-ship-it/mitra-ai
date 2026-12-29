import AppKit
import SwiftUI

enum GraphicsProfile: String, CaseIterable, Identifiable {
    case auto = "Auto"
    case eco = "Eco"
    case balanced = "Balanced"
    case cinematic = "Cinematic"

    var id: Self { self }

    var summary: String {
        switch self {
        case .auto: return "Adapts FPS & detail to battery, thermals, and GPU performance"
        case .eco: return "30 FPS cap, reduced particles, minimal GPU/battery draw"
        case .balanced: return "60 FPS on AC / adaptive on battery, controlled bloom"
        case .cinematic: return "60 FPS, maximum particles, full volumetric layers"
        }
    }
}

struct ResolvedRenderProfile: Equatable {
    let profile: GraphicsProfile
    let targetFPS: Int
    let particleRatio: Float
    let ringSegments: Int
    let sphereSubdivisions: Int
    let glowMultiplier: Float
    let trailEnabled: Bool
}

@MainActor final class MitraGraphicsSettings: ObservableObject {
    @AppStorage("v3_gfx_profile") var profileRaw: String = GraphicsProfile.auto.rawValue { willSet { objectWillChange.send() } }
    @AppStorage("v3_anim_intensity") var animationIntensity: Double = 0.85 { willSet { objectWillChange.send() } }
    @AppStorage("v3_particle_density") var particleDensity: Double = 0.80 { willSet { objectWillChange.send() } }
    @AppStorage("v3_glow_strength") var glowStrength: Double = 0.65 { willSet { objectWillChange.send() } }
    @AppStorage("v3_reduce_motion") var reduceMotionUser: Bool = false { willSet { objectWillChange.send() } }
    @AppStorage("v3_high_contrast") var highContrast: Bool = false { willSet { objectWillChange.send() } }
    @AppStorage("v3_ui_scale") var interfaceScale: Double = 1.0 { willSet { objectWillChange.send() } }
    @AppStorage("v3_voice_viz_sens") var voiceVizSensitivity: Double = 1.15 { willSet { objectWillChange.send() } }
    @AppStorage("v3_fullscreen_launch") var fullScreenStartup: Bool = false { willSet { objectWillChange.send() } }
    @AppStorage("v3_floating_top") var floatingAlwaysOnTop: Bool = true { willSet { objectWillChange.send() } }

    var selectedProfile: GraphicsProfile {
        get { GraphicsProfile(rawValue: profileRaw) ?? .auto }
        set { profileRaw = newValue.rawValue }
    }

    var systemReduceMotion: Bool {
        NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
    }

    private let forceReduced = CommandLine.arguments.contains("--reduced-motion")
    var reduceMotionActive: Bool {
        reduceMotionUser || systemReduceMotion || forceReduced
    }

    func resolved(
        isLowPowerMode: Bool,
        isCharging: Bool,
        batteryPercent: Int?,
        thermalState: ProcessInfo.ThermalState,
        measuredFPS: Double,
        isFloatingCompact: Bool,
        isMinimizedOrHidden: Bool
    ) -> ResolvedRenderProfile {
        if isMinimizedOrHidden {
            return ResolvedRenderProfile(
                profile: .eco,
                targetFPS: 4,
                particleRatio: 0.15,
                ringSegments: 24,
                sphereSubdivisions: 2,
                glowMultiplier: 0.35,
                trailEnabled: false
            )
        }

        let effective: GraphicsProfile
        if selectedProfile == .auto {
            if isLowPowerMode || thermalState == .critical || thermalState == .serious || ((batteryPercent ?? 100) < 20 && !isCharging) {
                effective = .eco
            } else if isFloatingCompact {
                effective = .eco
            } else if isCharging && (measuredFPS == 0 || measuredFPS >= 48) {
                effective = .cinematic
            } else {
                effective = .balanced
            }
        } else {
            effective = (isFloatingCompact && selectedProfile == .cinematic) ? .balanced : selectedProfile
        }

        let baseRatio = Float(max(0.15, min(1.0, particleDensity)))
        let baseGlow = Float(max(0.1, min(1.0, glowStrength)))
        let fpsCap: Int
        if reduceMotionActive {
            fpsCap = 20
        } else {
            switch effective {
            case .eco: fpsCap = 30
            case .balanced: fpsCap = isFloatingCompact ? 30 : 60
            case .cinematic: fpsCap = 60
            case .auto: fpsCap = 60
            }
        }

        switch effective {
        case .eco:
            return ResolvedRenderProfile(
                profile: .eco,
                targetFPS: fpsCap,
                particleRatio: min(baseRatio, 0.35),
                ringSegments: 36,
                sphereSubdivisions: 2,
                glowMultiplier: baseGlow * 0.65,
                trailEnabled: false
            )
        case .balanced:
            return ResolvedRenderProfile(
                profile: .balanced,
                targetFPS: fpsCap,
                particleRatio: baseRatio * 0.70,
                ringSegments: 64,
                sphereSubdivisions: 3,
                glowMultiplier: baseGlow * 0.85,
                trailEnabled: true
            )
        case .cinematic, .auto:
            return ResolvedRenderProfile(
                profile: .cinematic,
                targetFPS: fpsCap,
                particleRatio: baseRatio,
                ringSegments: 96,
                sphereSubdivisions: 4,
                glowMultiplier: baseGlow,
                trailEnabled: true
            )
        }
    }
}
