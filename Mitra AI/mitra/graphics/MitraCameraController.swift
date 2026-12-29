import Foundation
import simd

enum MitraCameraPreset: String, CaseIterable, Identifiable {
    case front = "FRONT VIEW"
    case orbit = "ORBIT VIEW"
    case coreDetail = "CORE DETAIL"
    case cinematic = "CINEMATIC VIEW"

    var id: Self { self }

    var shortLabel: String {
        switch self {
        case .front: return "FRONT"
        case .orbit: return "ORBIT"
        case .coreDetail: return "DETAIL"
        case .cinematic: return "CINEMATIC"
        }
    }

    var coords: (yaw: Float, pitch: Float, distance: Float) {
        switch self {
        case .front: return (0.0, 0.06, 5.45)
        case .orbit: return (0.24, 0.16, 5.92)
        case .coreDetail: return (0.20, 0.14, 3.65)
        case .cinematic: return (-0.34, 0.22, 5.15)
        }
    }
}

final class MitraCameraController {
    var yaw: Float = 0.45
    var pitch: Float = 0.22
    var distance: Float = 5.65

    var targetYaw: Float = 0.45
    var targetPitch: Float = 0.22
    var targetDistance: Float = 5.65

    var yawVelocity: Float = 0
    var pitchVelocity: Float = 0

    var hoverNormalized = SIMD2<Float>(0, 0)
    private var smoothedHover = SIMD2<Float>(0, 0)
    var stateZoomBias: Float = 0
    private var smoothedZoomBias: Float = 0
    var activePreset: MitraCameraPreset = .orbit

    static let minDistance: Float = 3.10
    static let maxDistance: Float = 8.80
    static let defaultYaw: Float = 0.24
    static let defaultPitch: Float = 0.16
    static let defaultDistance: Float = 5.92

    func applyPreset(_ preset: MitraCameraPreset) {
        activePreset = preset
        let c = preset.coords
        targetYaw = c.yaw
        targetPitch = c.pitch
        targetDistance = c.distance
        yawVelocity = 0
        pitchVelocity = 0
    }

    func orbit(deltaX: Float, deltaY: Float) {
        let sensitivity: Float = 0.0085
        targetYaw += deltaX * sensitivity
        targetPitch = max(-1.12, min(1.12, targetPitch + deltaY * sensitivity))
        yawVelocity = deltaX * sensitivity * 0.45
        pitchVelocity = deltaY * sensitivity * 0.45
    }

    func zoom(delta: Float) {
        targetDistance = max(Self.minDistance, min(Self.maxDistance, targetDistance - delta * 0.22))
    }

    func setHover(normalizedX: Float, normalizedY: Float) {
        hoverNormalized = SIMD2<Float>(
            max(-1, min(1, normalizedX)),
            max(-1, min(1, normalizedY))
        )
    }

    func reset() {
        applyPreset(.orbit)
    }

    func update(dt: Float, isDragging: Bool, reduceMotion: Bool, idleDriftEnabled: Bool) {
        let alpha = min(1.0, dt * 8.5)
        if !isDragging {
            targetYaw += yawVelocity * dt * 12.0
            targetPitch = max(-1.12, min(1.12, targetPitch + pitchVelocity * dt * 12.0))
            yawVelocity *= max(0, 1.0 - dt * 6.5)
            pitchVelocity *= max(0, 1.0 - dt * 6.5)
            let driftAllowed = (idleDriftEnabled || activePreset == .orbit) && activePreset != .front
            if driftAllowed && !reduceMotion && abs(yawVelocity) < 0.0005 {
                targetYaw += dt * (activePreset == .cinematic ? 0.075 : 0.0)
            }
        }
        yaw += (targetYaw - yaw) * alpha
        pitch += (targetPitch - pitch) * alpha
        distance += (targetDistance - distance) * alpha
        smoothedHover += ((reduceMotion ? .zero : hoverNormalized) - smoothedHover) * min(1.0, dt * 6.0)
        smoothedZoomBias += (stateZoomBias - smoothedZoomBias) * min(1.0, dt * 5.5)
    }

    var effectiveDistance: Float {
        max(Self.minDistance - 0.30, min(Self.maxDistance, distance + smoothedZoomBias))
    }

    var cameraPosition: SIMD3<Float> {
        let y = yaw + smoothedHover.x * 0.12
        let p = max(-1.2, min(1.2, pitch + smoothedHover.y * 0.09))
        let r = effectiveDistance
        let cx = r * cos(p) * sin(y)
        let cy = r * sin(p)
        let cz = r * cos(p) * cos(y)
        return SIMD3<Float>(cx, cy, cz)
    }

    var viewMatrix: simd_float4x4 {
        Self.lookAt(eye: cameraPosition, center: SIMD3<Float>(0, 0, 0), up: SIMD3<Float>(0, 1, 0))
    }

    func projectionMatrix(aspect: Float, fovDegrees: Float = 40) -> simd_float4x4 {
        Self.perspective(fovRadians: fovDegrees * .pi / 180.0, aspect: max(0.2, aspect), nearZ: 0.1, farZ: 50.0)
    }

    func project(worldPoint: SIMD3<Float>, viewportSize: CGSize) -> CGPoint? {
        guard viewportSize.width > 1, viewportSize.height > 1 else { return nil }
        let aspect = Float(viewportSize.width / viewportSize.height)
        let vp = projectionMatrix(aspect: aspect) * viewMatrix
        let clip = vp * SIMD4<Float>(worldPoint, 1.0)
        guard clip.w > 0.001 else { return nil }
        let ndc = SIMD3<Float>(clip.x, clip.y, clip.z) / clip.w
        guard ndc.z >= -1.0 && ndc.z <= 1.0 else { return nil }
        let x = (Double(ndc.x) * 0.5 + 0.5) * viewportSize.width
        let y = (0.5 - Double(ndc.y) * 0.5) * viewportSize.height
        return CGPoint(x: x, y: y)
    }

    static func lookAt(eye: SIMD3<Float>, center: SIMD3<Float>, up: SIMD3<Float>) -> simd_float4x4 {
        let z = simd_normalize(eye - center)
        let x = simd_normalize(simd_cross(up, z))
        let y = simd_cross(z, x)
        return simd_float4x4(columns: (
            SIMD4<Float>(x.x, y.x, z.x, 0),
            SIMD4<Float>(x.y, y.y, z.y, 0),
            SIMD4<Float>(x.z, y.z, z.z, 0),
            SIMD4<Float>(-simd_dot(x, eye), -simd_dot(y, eye), -simd_dot(z, eye), 1)
        ))
    }

    static func perspective(fovRadians: Float, aspect: Float, nearZ: Float, farZ: Float) -> simd_float4x4 {
        let yScale = 1.0 / tan(fovRadians * 0.5)
        let xScale = yScale / aspect
        let zRange = farZ - nearZ
        let zScale = -(farZ + nearZ) / zRange
        let wz = -2.0 * farZ * nearZ / zRange
        return simd_float4x4(columns: (
            SIMD4<Float>(xScale, 0, 0, 0),
            SIMD4<Float>(0, yScale, 0, 0),
            SIMD4<Float>(0, 0, zScale, -1),
            SIMD4<Float>(0, 0, wz, 0)
        ))
    }

    static func rotationMatrix(angle: Float, axis: SIMD3<Float>) -> simd_float4x4 {
        let a = simd_normalize(axis)
        let s = sin(angle)
        let c = cos(angle)
        let t = 1 - c
        return simd_float4x4(columns: (
            SIMD4<Float>(t * a.x * a.x + c, t * a.x * a.y + s * a.z, t * a.x * a.z - s * a.y, 0),
            SIMD4<Float>(t * a.x * a.y - s * a.z, t * a.y * a.y + c, t * a.y * a.z + s * a.x, 0),
            SIMD4<Float>(t * a.x * a.z + s * a.y, t * a.y * a.z - s * a.x, t * a.z * a.z + c, 0),
            SIMD4<Float>(0, 0, 0, 1)
        ))
    }
}
