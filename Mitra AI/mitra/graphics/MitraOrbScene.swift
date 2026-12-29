import Foundation
import simd

enum MitraVisualState: String {
    case idle = "IDLE"
    case wakeListening = "WAKE LISTENING"
    case wakeDetected = "WAKE DETECTED"
    case recording = "LISTENING"
    case processing = "PROCESSING"
    case executing = "EXECUTING"
    case speaking = "SPEAKING"
    case success = "VERIFIED"
    case error = "ERROR"

    static func resolve(phase: VoicePhase, running: Bool) -> MitraVisualState {
        switch phase {
        case .error, .permission: return .error
        case .speaking: return .speaking
        case .detected: return .wakeDetected
        case .command: return .recording
        case .processing: return .processing
        case .executing: return .executing
        case .success: return .success
        case .starting: return .processing
        case .finalizing: return .processing
        case .wake: return running ? .executing : .wakeListening
        case .followUp, .awaitingConfirmation, .test: return .recording
        case .off: return running ? .processing : .idle
        }
    }
}

struct MitraStateVisualProfile {
    let primaryColor: SIMD3<Float>
    let secondaryColor: SIMD3<Float>
    let ringSpeed1: Float
    let ringSpeed2: Float
    let ringSpeed3: Float
    let breathSpeed: Float
    let coreIntensity: Float
    let particleSpeed: Float
    let scanActive: Float
    let pulseBoost: Float
    let radialTransferBoost: Float
    let cameraZoomBias: Float

    static func profile(for state: MitraVisualState) -> MitraStateVisualProfile {
        let cyan = SIMD3<Float>(0.329, 0.902, 1.000)      // #54E6FF
        let blue = SIMD3<Float>(0.149, 0.471, 1.000)      // #2678FF
        let ice = SIMD3<Float>(0.867, 0.969, 1.000)       // #DDF7FF
        let verified = SIMD3<Float>(0.286, 0.910, 0.749)  // #49E8BF
        let amber = SIMD3<Float>(1.000, 0.737, 0.447)     // #FFBC72
        let errRed = SIMD3<Float>(1.000, 0.431, 0.514)    // #FF6E83

        switch state {
        case .idle:
            return MitraStateVisualProfile(
                primaryColor: cyan * 0.88,
                secondaryColor: blue,
                ringSpeed1: 0.16,
                ringSpeed2: -0.11,
                ringSpeed3: 0.06,
                breathSpeed: 0.95,
                coreIntensity: 0.86,
                particleSpeed: 0.24,
                scanActive: 0.0,
                pulseBoost: 0.0,
                radialTransferBoost: 0.1,
                cameraZoomBias: 0.0
            )
        case .wakeListening:
            return MitraStateVisualProfile(
                primaryColor: cyan,
                secondaryColor: blue,
                ringSpeed1: 0.28,
                ringSpeed2: -0.18,
                ringSpeed3: 0.48,
                breathSpeed: 1.25,
                coreIntensity: 0.96,
                particleSpeed: 0.36,
                scanActive: 1.0,
                pulseBoost: 0.15,
                radialTransferBoost: 0.25,
                cameraZoomBias: 0.0
            )
        case .wakeDetected:
            return MitraStateVisualProfile(
                primaryColor: ice,
                secondaryColor: cyan,
                ringSpeed1: 1.35,
                ringSpeed2: -0.85,
                ringSpeed3: 0.72,
                breathSpeed: 2.8,
                coreIntensity: 1.40,
                particleSpeed: 1.10,
                scanActive: 0.65,
                pulseBoost: 1.0,
                radialTransferBoost: 1.0,
                cameraZoomBias: -0.32
            )
        case .recording:
            return MitraStateVisualProfile(
                primaryColor: cyan,
                secondaryColor: ice * 0.85,
                ringSpeed1: 0.52,
                ringSpeed2: -0.36,
                ringSpeed3: 0.24,
                breathSpeed: 1.75,
                coreIntensity: 1.12,
                particleSpeed: 0.62,
                scanActive: 0.35,
                pulseBoost: 0.38,
                radialTransferBoost: 0.65,
                cameraZoomBias: -0.16
            )
        case .processing:
            return MitraStateVisualProfile(
                primaryColor: blue * 1.15,
                secondaryColor: cyan,
                ringSpeed1: 1.05,
                ringSpeed2: -1.25,
                ringSpeed3: 0.68,
                breathSpeed: 2.5,
                coreIntensity: 1.18,
                particleSpeed: 0.95,
                scanActive: 0.85,
                pulseBoost: 0.55,
                radialTransferBoost: 0.95,
                cameraZoomBias: -0.10
            )
        case .executing:
            return MitraStateVisualProfile(
                primaryColor: cyan,
                secondaryColor: blue,
                ringSpeed1: 0.88,
                ringSpeed2: -1.02,
                ringSpeed3: 0.54,
                breathSpeed: 2.1,
                coreIntensity: 1.22,
                particleSpeed: 0.88,
                scanActive: 1.0,
                pulseBoost: 0.68,
                radialTransferBoost: 1.0,
                cameraZoomBias: -0.12
            )
        case .speaking:
            return MitraStateVisualProfile(
                primaryColor: verified,
                secondaryColor: cyan,
                ringSpeed1: 0.48,
                ringSpeed2: -0.34,
                ringSpeed3: 0.22,
                breathSpeed: 1.65,
                coreIntensity: 1.16,
                particleSpeed: 0.55,
                scanActive: 0.20,
                pulseBoost: 0.35,
                radialTransferBoost: 0.55,
                cameraZoomBias: -0.14
            )
        case .success:
            return MitraStateVisualProfile(
                primaryColor: verified,
                secondaryColor: ice,
                ringSpeed1: 0.64,
                ringSpeed2: -0.40,
                ringSpeed3: 0.26,
                breathSpeed: 1.4,
                coreIntensity: 1.32,
                particleSpeed: 0.68,
                scanActive: 0.0,
                pulseBoost: 0.82,
                radialTransferBoost: 0.45,
                cameraZoomBias: -0.08
            )
        case .error:
            return MitraStateVisualProfile(
                primaryColor: amber,
                secondaryColor: errRed,
                ringSpeed1: 0.16,
                ringSpeed2: -0.11,
                ringSpeed3: 0.06,
                breathSpeed: 2.0,
                coreIntensity: 1.02,
                particleSpeed: 0.20,
                scanActive: 0.0,
                pulseBoost: 0.32,
                radialTransferBoost: 0.15,
                cameraZoomBias: 0.0
            )
        }
    }
}

struct MitraVertex {
    var position: SIMD3<Float>
    var normal: SIMD3<Float>
    var uv: SIMD2<Float>
    var meta: SIMD4<Float>
}

struct MitraUniforms {
    var viewProjectionMatrix: simd_float4x4
    var modelMatrix: simd_float4x4
    var normalMatrix: simd_float4x4
    var cameraPosition: SIMD4<Float>
    var primaryColor: SIMD4<Float>
    var secondaryColor: SIMD4<Float>
    var paramsA: SIMD4<Float> // x: time, y: audioAmp, z: glowStrength, w: coreIntensity
    var paramsB: SIMD4<Float> // x: scanAngle, y: scanActive, z: pulseBoost, w: layerFlag
}

struct MitraParticleSeed {
    let streamIndex: Int
    let orbitRadius: Float
    let inclination: Float
    let ascendingNode: Float
    let initialPhase: Float
    let angularSpeed: Float
    let size: Float
    let tintMix: Float
    let isRadialTransfer: Bool
}

struct MitraMeshData {
    let vertices: [MitraVertex]
    let indices: [UInt32]
}

enum MitraGeometryBuilder {
    static func buildSphere(stacks: Int, slices: Int, radius: Float) -> MitraMeshData {
        var vertices = [MitraVertex]()
        var indices = [UInt32]()

        for i in 0...stacks {
            let v = Float(i) / Float(stacks)
            let phi = v * .pi
            for j in 0...slices {
                let u = Float(j) / Float(slices)
                let theta = u * 2.0 * .pi
                let nx = sin(phi) * cos(theta)
                let ny = cos(phi)
                let nz = sin(phi) * sin(theta)
                let normal = SIMD3<Float>(nx, ny, nz)
                vertices.append(MitraVertex(
                    position: normal * radius,
                    normal: normal,
                    uv: SIMD2<Float>(u, v),
                    meta: SIMD4<Float>(u, v, theta, phi)
                ))
            }
        }

        let stride = slices + 1
        for i in 0..<stacks {
            for j in 0..<slices {
                let a = UInt32(i * stride + j)
                let b = UInt32((i + 1) * stride + j)
                let c = UInt32((i + 1) * stride + j + 1)
                let d = UInt32(i * stride + j + 1)
                indices.append(contentsOf: [a, b, d, b, c, d])
            }
        }
        return MitraMeshData(vertices: vertices, indices: indices)
    }

    /// Geodesic icosahedron polyhedron + glowing edge lattice lines for the inner intelligence nucleus.
    static func buildGeodesicNucleus(radius: Float, subdivisions: Int = 1) -> (solid: MitraMeshData, wireframeLines: [MitraVertex]) {
        let t: Float = (1.0 + sqrt(5.0)) * 0.5
        var baseVerts: [SIMD3<Float>] = [
            SIMD3<Float>(-1,  t,  0), SIMD3<Float>( 1,  t,  0), SIMD3<Float>(-1, -t,  0), SIMD3<Float>( 1, -t,  0),
            SIMD3<Float>( 0, -1,  t), SIMD3<Float>( 0,  1,  t), SIMD3<Float>( 0, -1, -t), SIMD3<Float>( 0,  1, -t),
            SIMD3<Float>( t,  0, -1), SIMD3<Float>( t,  0,  1), SIMD3<Float>(-t,  0, -1), SIMD3<Float>(-t,  0,  1)
        ].map { simd_normalize($0) }

        var faces: [(Int, Int, Int)] = [
            (0,11,5), (0,5,1), (0,1,7), (0,7,10), (0,10,11),
            (1,5,9), (5,11,4), (11,10,2), (10,7,6), (7,1,8),
            (3,9,4), (3,4,2), (3,2,6), (3,6,8), (3,8,9),
            (4,9,5), (2,4,11), (6,2,10), (8,6,7), (9,8,1)
        ]

        var midpointCache = [UInt64: Int]()
        func midpoint(_ i1: Int, _ i2: Int) -> Int {
            let a = UInt64(min(i1, i2)), b = UInt64(max(i1, i2))
            let key = (a << 32) | b
            if let existing = midpointCache[key] { return existing }
            let mid = simd_normalize((baseVerts[i1] + baseVerts[i2]) * 0.5)
            let idx = baseVerts.count
            baseVerts.append(mid)
            midpointCache[key] = idx
            return idx
        }

        for _ in 0..<max(0, subdivisions) {
            var nextFaces = [(Int, Int, Int)]()
            for f in faces {
                let a = midpoint(f.0, f.1)
                let b = midpoint(f.1, f.2)
                let c = midpoint(f.2, f.0)
                nextFaces.append((f.0, a, c))
                nextFaces.append((f.1, b, a))
                nextFaces.append((f.2, c, b))
                nextFaces.append((a, b, c))
            }
            faces = nextFaces
        }

        var solidVerts = [MitraVertex]()
        var solidIndices = [UInt32]()
        var edgeSet = Set<UInt64>()
        var lineVerts = [MitraVertex]()

        for (faceIdx, f) in faces.enumerated() {
            let p0 = baseVerts[f.0] * radius
            let p1 = baseVerts[f.1] * radius
            let p2 = baseVerts[f.2] * radius
            let fn = simd_normalize(simd_cross(p1 - p0, p2 - p0))
            let base = UInt32(solidVerts.count)
            let meta = SIMD4<Float>(Float(faceIdx) / Float(faces.count), 0, 0, 1)
            solidVerts.append(MitraVertex(position: p0, normal: fn, uv: SIMD2<Float>(0, 0), meta: meta))
            solidVerts.append(MitraVertex(position: p1, normal: fn, uv: SIMD2<Float>(1, 0), meta: meta))
            solidVerts.append(MitraVertex(position: p2, normal: fn, uv: SIMD2<Float>(0.5, 1), meta: meta))
            solidIndices.append(contentsOf: [base, base + 1, base + 2])

            for (ea, eb) in [(f.0, f.1), (f.1, f.2), (f.2, f.0)] {
                let lo = min(ea, eb), hi = max(ea, eb)
                let key = (UInt64(lo) << 32) | UInt64(hi)
                if edgeSet.insert(key).inserted {
                    let va = baseVerts[lo] * (radius * 1.012)
                    let vb = baseVerts[hi] * (radius * 1.012)
                    lineVerts.append(MitraVertex(position: va, normal: baseVerts[lo], uv: .zero, meta: SIMD4<Float>(1, 0, 0, 1)))
                    lineVerts.append(MitraVertex(position: vb, normal: baseVerts[hi], uv: SIMD2<Float>(1, 0), meta: SIMD4<Float>(1, 1, 0, 1)))
                }
            }
        }
        return (MitraMeshData(vertices: solidVerts, indices: solidIndices), lineVerts)
    }

    static func buildTorus(
        majorRadius: Float,
        minorRadius: Float,
        majorSegments: Int,
        minorSegments: Int,
        segmentCount: Int = 1,
        gapRatio: Float = 0.0
    ) -> MitraMeshData {
        var vertices = [MitraVertex]()
        var indices = [UInt32]()

        let arcs = max(1, segmentCount)
        let arcSpan = (2.0 * .pi) / Float(arcs)
        let activeSpan = arcSpan * max(0.2, 1.0 - gapRatio)
        let stepsPerArc = max(3, majorSegments / arcs)

        for segIdx in 0..<arcs {
            let arcStart = Float(segIdx) * arcSpan
            let baseVertex = UInt32(vertices.count)
            for i in 0...stepsPerArc {
                let localU = Float(i) / Float(stepsPerArc)
                let theta = arcStart + localU * activeSpan
                let cosT = cos(theta)
                let sinT = sin(theta)
                let globalU = theta / (2.0 * .pi)

                for j in 0...minorSegments {
                    let v = Float(j) / Float(minorSegments)
                    let phi = v * 2.0 * .pi
                    let cosP = cos(phi)
                    let sinP = sin(phi)

                    let r = majorRadius + minorRadius * cosP
                    let pos = SIMD3<Float>(r * cosT, minorRadius * sinP, r * sinT)
                    let normal = simd_normalize(SIMD3<Float>(cosP * cosT, sinP, cosP * sinT))
                    vertices.append(MitraVertex(
                        position: pos,
                        normal: normal,
                        uv: SIMD2<Float>(globalU, v),
                        meta: SIMD4<Float>(Float(segIdx) / Float(arcs), localU, theta, 1)
                    ))
                }
            }

            let stride = minorSegments + 1
            for i in 0..<stepsPerArc {
                for j in 0..<minorSegments {
                    let a = baseVertex + UInt32(i * stride + j)
                    let b = baseVertex + UInt32((i + 1) * stride + j)
                    let c = baseVertex + UInt32((i + 1) * stride + j + 1)
                    let d = baseVertex + UInt32(i * stride + j + 1)
                    indices.append(contentsOf: [a, b, d, b, c, d])
                }
            }
        }
        return MitraMeshData(vertices: vertices, indices: indices)
    }

    /// Mechanical radial indicator brackets / coupler nodes mounted along an orbital radius.
    static func buildMechanicalCouplers(radius: Float, count: Int, width: Float, height: Float, depth: Float) -> MitraMeshData {
        var vertices = [MitraVertex]()
        var indices = [UInt32]()

        for i in 0..<count {
            let angle = (Float(i) / Float(count)) * 2.0 * .pi
            let dir = SIMD3<Float>(cos(angle), 0, sin(angle))
            let tan = SIMD3<Float>(-sin(angle), 0, cos(angle))
            let up = SIMD3<Float>(0, 1, 0)
            let center = dir * radius

            // Chamfered mechanical block (6 faces, 24 verts)
            let hw = width * 0.5, hh = height * 0.5, hd = depth * 0.5
            let corners: [SIMD3<Float>] = [
                center - dir * hd - tan * hw - up * hh,
                center + dir * hd - tan * hw - up * hh,
                center + dir * hd + tan * hw - up * hh,
                center - dir * hd + tan * hw - up * hh,
                center - dir * hd - tan * hw + up * hh,
                center + dir * hd - tan * hw + up * hh,
                center + dir * hd + tan * hw + up * hh,
                center - dir * hd + tan * hw + up * hh
            ]
            let faceDefs: [(Int, Int, Int, Int, SIMD3<Float>)] = [
                (0, 1, 2, 3, -up), (4, 7, 6, 5, up),
                (1, 5, 6, 2, dir), (0, 3, 7, 4, -dir),
                (3, 2, 6, 7, tan), (0, 4, 5, 1, -tan)
            ]
            for (a, b, c, d, n) in faceDefs {
                let base = UInt32(vertices.count)
                let meta = SIMD4<Float>(Float(i) / Float(count), 1.0, angle, 1.0)
                vertices.append(MitraVertex(position: corners[a], normal: n, uv: SIMD2<Float>(0, 0), meta: meta))
                vertices.append(MitraVertex(position: corners[b], normal: n, uv: SIMD2<Float>(1, 0), meta: meta))
                vertices.append(MitraVertex(position: corners[c], normal: n, uv: SIMD2<Float>(1, 1), meta: meta))
                vertices.append(MitraVertex(position: corners[d], normal: n, uv: SIMD2<Float>(0, 1), meta: meta))
                indices.append(contentsOf: [base, base + 1, base + 2, base, base + 2, base + 3])
            }
        }
        return MitraMeshData(vertices: vertices, indices: indices)
    }

    static func buildTickRing(radius: Float, count: Int, length: Float, thickness: Float) -> MitraMeshData {
        var vertices = [MitraVertex]()
        var indices = [UInt32]()

        for i in 0..<count {
            let angle = (Float(i) / Float(count)) * 2.0 * .pi
            let dir = SIMD3<Float>(cos(angle), 0, sin(angle))
            let tangent = SIMD3<Float>(-sin(angle), 0, cos(angle)) * thickness
            let tickLen = (i % 8 == 0) ? length * 2.0 : ((i % 4 == 0) ? length * 1.4 : length)
            let p0 = dir * radius - tangent
            let p1 = dir * radius + tangent
            let p2 = dir * (radius + tickLen) + tangent
            let p3 = dir * (radius + tickLen) - tangent
            let n = SIMD3<Float>(0, 1, 0)
            let base = UInt32(vertices.count)
            let majorMark: Float = (i % 8 == 0) ? 1.0 : ((i % 4 == 0) ? 0.7 : 0.35)

            vertices.append(MitraVertex(position: p0, normal: n, uv: SIMD2<Float>(0, 0), meta: SIMD4<Float>(Float(i) / Float(count), majorMark, angle, 1)))
            vertices.append(MitraVertex(position: p1, normal: n, uv: SIMD2<Float>(1, 0), meta: SIMD4<Float>(Float(i) / Float(count), majorMark, angle, 1)))
            vertices.append(MitraVertex(position: p2, normal: n, uv: SIMD2<Float>(1, 1), meta: SIMD4<Float>(Float(i) / Float(count), majorMark, angle, 1)))
            vertices.append(MitraVertex(position: p3, normal: n, uv: SIMD2<Float>(0, 1), meta: SIMD4<Float>(Float(i) / Float(count), majorMark, angle, 1)))
            indices.append(contentsOf: [base, base + 1, base + 2, base, base + 2, base + 3])
        }
        return MitraMeshData(vertices: vertices, indices: indices)
    }

    static func buildCoronaQuad(size: Float) -> MitraMeshData {
        let h = size
        let n = SIMD3<Float>(0, 0, 1)
        let verts = [
            MitraVertex(position: SIMD3<Float>(-h, -h, 0), normal: n, uv: SIMD2<Float>(0, 0), meta: .zero),
            MitraVertex(position: SIMD3<Float>(h, -h, 0), normal: n, uv: SIMD2<Float>(1, 0), meta: .zero),
            MitraVertex(position: SIMD3<Float>(h, h, 0), normal: n, uv: SIMD2<Float>(1, 1), meta: .zero),
            MitraVertex(position: SIMD3<Float>(-h, h, 0), normal: n, uv: SIMD2<Float>(0, 1), meta: .zero)
        ]
        return MitraMeshData(vertices: verts, indices: [0, 1, 2, 0, 2, 3])
    }

    /// Structured guided data stream tracks + radial transfer channels (not random noise).
    static func generateParticleSeeds(count: Int) -> [MitraParticleSeed] {
        // 6 calibrated orbital stream planes + 20% radial transfer conduits
        let orbitalPlanes: [(radius: Float, inc: Float, node: Float, speed: Float)] = [
            (1.14, 0.36, 0.25, 0.62),
            (1.44, -0.52, 1.10, -0.48),
            (1.80, 0.18, 2.20, 0.34),
            (0.68, 1.05, 0.80, 0.78),
            (1.28, -0.88, 3.65, -0.54),
            (1.62, 0.65, 4.90, 0.42)
        ]
        var seeds = [MitraParticleSeed]()
        for i in 0..<count {
            let isTransfer = (i % 5 == 0)
            let streamIdx = i % orbitalPlanes.count
            let plane = orbitalPlanes[streamIdx]
            let trainSlot = Float(i / orbitalPlanes.count) / max(1.0, Float(count / orbitalPlanes.count))
            let phase = trainSlot * 2.0 * .pi
            seeds.append(MitraParticleSeed(
                streamIndex: streamIdx,
                orbitRadius: plane.radius + (Float(i % 3) - 1.0) * 0.015,
                inclination: plane.inc,
                ascendingNode: plane.node,
                initialPhase: phase,
                angularSpeed: plane.speed,
                size: isTransfer ? 5.8 : (3.8 + Float(i % 4) * 1.1),
                tintMix: Float(streamIdx) / Float(orbitalPlanes.count - 1),
                isRadialTransfer: isTransfer
            ))
        }
        return seeds
    }
}
