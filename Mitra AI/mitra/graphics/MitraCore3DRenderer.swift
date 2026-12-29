import AppKit
import Metal
import MetalKit
import MetalPerformanceShaders
import SwiftUI
import simd

struct MitraParticleVertex {
    var positionSize: SIMD4<Float>
    var color: SIMD4<Float>
}

struct MitraProjectedAnchor: Identifiable {
    let id: String
    let label: String
    let point: CGPoint
}

private struct MeshBuffers {
    let vertexBuffer: MTLBuffer
    let indexBuffer: MTLBuffer
    let indexCount: Int
}

@MainActor final class MitraCore3DRenderer: NSObject, @preconcurrency CAMetalDisplayLinkDelegate {
    private let measurements = FrameMeasurements()
    let device: MTLDevice
    let commandQueue: MTLCommandQueue
    let camera = MitraCameraController()
    let audioController = MitraAudioReactiveController()
    let msaaSampleCount: Int

    private var bloom: LensBloom?
    private var spherePipeline: MTLRenderPipelineState!
    private var ringPipeline: MTLRenderPipelineState!
    private var particlePipeline: MTLRenderPipelineState!
    private var trailPipeline: MTLRenderPipelineState!
    private var coronaPipeline: MTLRenderPipelineState!
    private var depthWriteState: MTLDepthStencilState!
    private var depthReadOnlyState: MTLDepthStencilState!

    private var planes: MTLBuffer!
    private var bearings: MeshBuffers!
    private var alignment: Float = 0
    private var crystalMesh: MeshBuffers!
    private var vaneMesh: MeshBuffers!
    private var nucleusGimbalMesh: MeshBuffers!
    private var nucleusFinsMesh: MeshBuffers!
    private var bezel: MeshBuffers!
    private var conductor: MeshBuffers!
    private var keyStops: MeshBuffers!
    var progress: Float = 0
    var outcome: Date?
    var failed = false
    private var lightFront: Float = -1
    private var completion: Float = 0
    private var ignition: Float = 0

    // System B: Mechanical Orbital Assembly
    private var titaniumPrimaryMesh: MeshBuffers!
    private var primaryTrackMesh: MeshBuffers!
    private var segmentedStatorMesh: MeshBuffers!
    private var statorTrackMesh: MeshBuffers!
    private var outerTitaniumMesh: MeshBuffers!
    private var tickRingMesh: MeshBuffers!
    private var caliperCouplersMesh: MeshBuffers!

    // System C: Holographic Energy Field
    private var outerEnergyFieldMesh: MeshBuffers!
    private var coronaQuadMesh: MeshBuffers!

    // System D: Guided Particles & Trails
    private let maxParticles = 420
    private var particleSeeds = [MitraParticleSeed]()
    private let available = DispatchSemaphore(value: 3)
    private var streaming = [(MTLBuffer, MTLBuffer, MTLBuffer)]()
    private var slot = 0
    private var colorTarget: MTLTexture?
    private var depthTarget: MTLTexture?
    private var particleBuffer: MTLBuffer?
    private var trailBuffer: MTLBuffer?

    // System E: 360° Radial Voice Waveform Ring (72 precision bars)
    private let radialWaveCount = 144
    private var radialWaveBuffer: MTLBuffer?

    private var lastTimestamp: TimeInterval = ProcessInfo.processInfo.systemUptime
    private var lastAnchorTimestamp: TimeInterval = 0
    private var animTime: Float = 0
    private var ringAngle1: Float = 0
    private var ringAngle2: Float = 0
    private var ringAngle3: Float = 0
    private var scanAngle: Float = 0

    // Smoothly interpolated shader & motion parameters
    private var smoothedPrimary = SIMD3<Float>(0.329, 0.902, 1.0)
    private var smoothedSecondary = SIMD3<Float>(0.149, 0.471, 1.0)
    private var smoothedIntensity: Float = 0.86
    private var smoothedScanActive: Float = 0
    private var smoothedPulseBoost: Float = 0
    private var smoothedRingSpeed1: Float = 0.16
    private var smoothedRingSpeed2: Float = -0.11
    private var smoothedRingSpeed3: Float = 0.06
    private var smoothedParticleSpeed: Float = 0.24
    private var smoothedTransferBoost: Float = 0.10
    private var currentSubdivisions = 4

    var wakePulse: Date?
    var visualState: MitraVisualState = .idle
    var micLevel: Float = 0
    var speechLevel: Float = 0
    var micLive = false
    var isSpeaking = false
    var isFloatingMini = false
    var isDragging = false

    weak var settings: MitraGraphicsSettings?
    weak var monitor: MitraPerformanceMonitor?
    var onAnchorsUpdated: (([MitraProjectedAnchor]) -> Void)?

    init?(settings: MitraGraphicsSettings?, monitor: MitraPerformanceMonitor?) {
        guard let dev = MTLCreateSystemDefaultDevice(), let queue = dev.makeCommandQueue() else {
            return nil
        }
        self.device = dev
        self.commandQueue = queue
        self.settings = settings
        self.monitor = monitor
        self.msaaSampleCount = dev.supportsTextureSampleCount(4) ? 4 : 1
        super.init()

        do {
            try buildPipelines()
            buildMeshes(subdivisions: 4)
            particleSeeds = MitraGeometryBuilder.generateParticleSeeds(count: maxParticles)
            let stride = MemoryLayout<MitraParticleVertex>.stride
            for _ in 0..<3 {
                guard let p = device.makeBuffer(length: stride * maxParticles, options: .storageModeShared),
                      let t = device.makeBuffer(length: stride * maxParticles * 2, options: .storageModeShared),
                      let w = device.makeBuffer(length: stride * radialWaveCount * 2, options: .storageModeShared) else { return nil }
                streaming.append((p, t, w))
            }
            (particleBuffer, trailBuffer, radialWaveBuffer) = streaming[0]
        } catch {
            NSLog("MITRA Metal initialization failed: %@", String(describing:error))
            return nil
        }
    }

    private func buildPipelines() throws {
        let library = try MitraShaderLibrary.loadLibrary(device: device)

        if MPSSupportsMTLDevice(device) { bloom = try LensBloom(device:device,library:library) }
        let vDesc = MTLVertexDescriptor()
        vDesc.attributes[0].format = .float3
        vDesc.attributes[0].offset = MemoryLayout<MitraVertex>.offset(of: \.position) ?? 0
        vDesc.attributes[0].bufferIndex = 0
        vDesc.attributes[1].format = .float3
        vDesc.attributes[1].offset = MemoryLayout<MitraVertex>.offset(of: \.normal) ?? 16
        vDesc.attributes[1].bufferIndex = 0
        vDesc.attributes[2].format = .float2
        vDesc.attributes[2].offset = MemoryLayout<MitraVertex>.offset(of: \.uv) ?? 32
        vDesc.attributes[2].bufferIndex = 0
        vDesc.attributes[3].format = .float4
        vDesc.attributes[3].offset = MemoryLayout<MitraVertex>.offset(of: \.meta) ?? 48
        vDesc.attributes[3].bufferIndex = 0
        vDesc.layouts[0].stride = MemoryLayout<MitraVertex>.stride

        func makePipeline(vertex: String, fragment: String, additive: Bool, useVertexDesc: Bool = true) throws -> MTLRenderPipelineState {
            let desc = MTLRenderPipelineDescriptor()
            desc.vertexFunction = library.makeFunction(name: vertex)
            desc.fragmentFunction = library.makeFunction(name: fragment)
            if useVertexDesc { desc.vertexDescriptor = vDesc }
            desc.rasterSampleCount = msaaSampleCount
            desc.depthAttachmentPixelFormat = .depth32Float
            let att = desc.colorAttachments[0]!
            att.pixelFormat = .bgra8Unorm
            att.isBlendingEnabled = true
            att.rgbBlendOperation = .add
            att.alphaBlendOperation = .add
            att.sourceRGBBlendFactor = .sourceAlpha
            att.sourceAlphaBlendFactor = .one
            att.destinationRGBBlendFactor = additive ? .one : .oneMinusSourceAlpha
            att.destinationAlphaBlendFactor = .oneMinusSourceAlpha
            return try device.makeRenderPipelineState(descriptor: desc)
        }

        spherePipeline = try makePipeline(vertex: "coreSphereVertex", fragment: "coreSphereFragment", additive: false)
        ringPipeline = try makePipeline(vertex: "ringVertex", fragment: "ringFragment", additive: false)
        particlePipeline = try makePipeline(vertex: "particleVertex", fragment: "particleFragment", additive: true, useVertexDesc: false)
        trailPipeline = try makePipeline(vertex: "trailVertex", fragment: "trailFragment", additive: true, useVertexDesc: false)
        coronaPipeline = try makePipeline(vertex: "coronaVertex", fragment: "coronaFragment", additive: true)

        let dsWrite = MTLDepthStencilDescriptor()
        dsWrite.depthCompareFunction = .less
        dsWrite.isDepthWriteEnabled = true
        depthWriteState = device.makeDepthStencilState(descriptor: dsWrite)

        let dsRead = MTLDepthStencilDescriptor()
        dsRead.depthCompareFunction = .lessEqual
        dsRead.isDepthWriteEnabled = false
        depthReadOnlyState = device.makeDepthStencilState(descriptor: dsRead)
    }

    private func uploadMesh(_ mesh: MitraMeshData) -> MeshBuffers {
        let vb = device.makeBuffer(
            bytes: mesh.vertices,
            length: MemoryLayout<MitraVertex>.stride * mesh.vertices.count,
            options: .storageModeShared
        )!
        let ib = device.makeBuffer(
            bytes: mesh.indices,
            length: MemoryLayout<UInt32>.stride * mesh.indices.count,
            options: .storageModeShared
        )!
        return MeshBuffers(vertexBuffer: vb, indexBuffer: ib, indexCount: mesh.indices.count)
    }

    private func buildMeshes(subdivisions: Int) {
        currentSubdivisions = subdivisions
        let stacks = subdivisions >= 4 ? 48 : (subdivisions == 3 ? 34 : 22)
        let slices = stacks * 2
        let precision = subdivisions >= 3 ? 240 : 120
        // Static machined components never change with quality or animation.
        if crystalMesh == nil {
            let stone = MitraGeometryBuilder.crystal(vanes:false)
            let faces = MitraGeometryBuilder.planes(of:stone)
            precondition(faces.count == 48)
            planes = device.makeBuffer(bytes:faces, length:faces.count*MemoryLayout<SIMD4<Float>>.stride)
            crystalMesh = uploadMesh(stone)
            bearings = uploadMesh(MitraGeometryBuilder.bearings(radius:1.796,count:8,lift:0.058))
            vaneMesh = uploadMesh(MitraGeometryBuilder.crystal(vanes: true))
            func rim(_ r: Float, _ w: Float, _ h: Float, _ segments: Int, _ gap: Float) -> MeshBuffers {
                uploadMesh(MitraGeometryBuilder.race(radius: r, width: w, height: h, modules: segments, gap: gap, resolution: precision))
            }
            func track(_ r: Float, _ width: Float, _ segments: Int = 1) -> MeshBuffers {
                uploadMesh(MitraGeometryBuilder.buildTorus(majorRadius: r, minorRadius: width, majorSegments: precision,
                    minorSegments: 8, segmentCount: segments, gapRatio: segments == 1 ? 0 : 0.32))
            }
            nucleusGimbalMesh = rim(0.925,0.023,0.032,6,0.08)
            nucleusFinsMesh = uploadMesh(MitraGeometryBuilder.buildMechanicalCouplers(radius:0.923,count:6,width:0.060,height:0.088,depth:0.105))
            titaniumPrimaryMesh = rim(1.10,0.037,0.042,8,0.023)
            primaryTrackMesh = track(1.044,0.008,12)
            segmentedStatorMesh = rim(1.39,0.080,0.056,12,0.12)
            statorTrackMesh = track(1.28,0.009)
            conductor = rim(1.516,0.018,0.028,36,0.12)
            outerTitaniumMesh = rim(1.796,0.045,0.039,4,0.018)
            bezel = track(1.735,0.007,8)
            keyStops = rim(1.81,0.068,0.045,8,0.855)
            tickRingMesh = uploadMesh(MitraGeometryBuilder.buildTickRing(radius:1.86,count:192,length:0.042,thickness:0.0045))
            caliperCouplersMesh = uploadMesh(MitraGeometryBuilder.buildMechanicalCouplers(radius:1.795,count:8,width:0.128,height:0.116,depth:0.15))
        }
        // System C: Holographic Energy Field
        outerEnergyFieldMesh = uploadMesh(MitraGeometryBuilder.buildSphere(stacks: stacks, slices: slices, radius: 1.015))
        coronaQuadMesh = uploadMesh(MitraGeometryBuilder.buildCoronaQuad(size: 2.17))
    }

    private var rate = 0
    private var lastProfileChange: TimeInterval = 0
    private func renderPass(for target: MTLTexture) -> MTLRenderPassDescriptor? {
        if depthTarget?.width != target.width || depthTarget?.height != target.height {
            let desc = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .depth32Float,
                width: target.width, height: target.height, mipmapped: false)
            desc.usage = .renderTarget
            desc.storageMode = device.supportsFamily(.apple3) ? .memoryless : .private
            desc.sampleCount = msaaSampleCount
            if msaaSampleCount > 1 { desc.textureType = .type2DMultisample }
            depthTarget = device.makeTexture(descriptor: desc)
            if msaaSampleCount > 1 {
                desc.pixelFormat = target.pixelFormat
                colorTarget = device.makeTexture(descriptor: desc)
            }
        }
        guard depthTarget != nil, msaaSampleCount == 1 || colorTarget != nil else { return nil }
        let pass = MTLRenderPassDescriptor()
        let color = pass.colorAttachments[0]!
        color.texture = colorTarget ?? target
        color.resolveTexture = msaaSampleCount > 1 ? target : nil
        color.loadAction = .clear
        color.clearColor = MTLClearColorMake(0,0,0,0)
        color.storeAction = msaaSampleCount > 1 ? .multisampleResolve : .store
        pass.depthAttachment.texture = depthTarget
        pass.depthAttachment.loadAction = .clear
        pass.depthAttachment.storeAction = .dontCare
        return pass
    }

    // The display link supplies a ready drawable. Never block AppKit in nextDrawable().
    func metalDisplayLink(_ link: CAMetalDisplayLink, needsUpdate update: CAMetalDisplayLink.Update) {
        let now = ProcessInfo.processInfo.systemUptime
        guard monitor?.isWindowVisible != false, available.wait(timeout: .now()) == .success else { return }
        let dt = Float(min(0.05, max(0.001, now - lastTimestamp)))
        lastTimestamp = now
        let (resolved, amplitude, reduced) = stepSimulation(rawDt: dt)
        if rate != resolved.targetFPS {
            rate = resolved.targetFPS
            let hz = Float(rate)
            link.preferredFrameRateRange = CAFrameRateRange(minimum: hz, maximum: hz, preferred: hz)
        }
        let drawable = update.drawable
        let texture = drawable.texture
        let scene = resolved.profile == .eco ? nil : bloom?.prepare(texture)
        guard let pass = renderPass(for: scene ?? texture), let cmd = commandQueue.makeCommandBuffer(),
              let encoder = cmd.makeRenderCommandEncoder(descriptor: pass) else { available.signal(); return }
        slot = (slot + 1) % streaming.count
        (particleBuffer, trailBuffer, radialWaveBuffer) = streaming[slot]
        let pixels = CGSize(width: texture.width, height: texture.height)
        encodeScene(into: encoder, drawableSize: pixels, boundsSize: pixels, now: now,
                    resolved: resolved, audioAmp: amplitude, reduceMotion: reduced, emitAnchors: false)
        encoder.endEncoding()
        if scene != nil { bloom?.encode(cmd,target:texture,strength:resolved.glowMultiplier * (0.86+amplitude*0.42+alignment*0.68)) }
        cmd.addCompletedHandler { [available] _ in available.signal() }
        measurements.measure(cmd, drawable, start: now, mode: isDragging ? "DRAG" : visualState.rawValue, target: rate, monitor: monitor, input: micLive && micLevel > 0.09, output: isSpeaking && speechLevel > 0.09)
        cmd.present(drawable)
        cmd.commit()
    }

    func renderOffscreenFrame(descriptor rpd: MTLRenderPassDescriptor, size: CGSize, rawDt: Float = 1.0 / 60.0) -> Double {
        let start = ProcessInfo.processInfo.systemUptime
        let (resolved, audioAmp, reduceMotion) = stepSimulation(rawDt: rawDt)
        guard let cmdBuffer = commandQueue.makeCommandBuffer(),
              let encoder = cmdBuffer.makeRenderCommandEncoder(descriptor: rpd) else {
            return 0
        }
        encodeScene(
            into: encoder,
            drawableSize: size,
            boundsSize: size,
            now: start,
            resolved: resolved,
            audioAmp: audioAmp,
            reduceMotion: reduceMotion,
            emitAnchors: false
        )
        encoder.endEncoding()
        cmdBuffer.commit()
        cmdBuffer.waitUntilCompleted()
        let elapsed = ProcessInfo.processInfo.systemUptime - start
        monitor?.recordFrame(durationSeconds: max(elapsed, Double(rawDt)))
        return elapsed
    }

    private func stepSimulation(rawDt: Float) -> (ResolvedRenderProfile, Float, Bool) {
        let resolved = settings?.resolved(
            isLowPowerMode: monitor?.isLowPowerMode ?? false,
            isCharging: monitor?.isCharging ?? true,
            batteryPercent: monitor?.batteryPercent,
            thermalState: monitor?.thermalState ?? .nominal,
            measuredFPS: monitor?.fps ?? 60,
            isFloatingCompact: isFloatingMini,
            isMinimizedOrHidden: !(monitor?.isWindowVisible ?? true)
        ) ?? ResolvedRenderProfile(profile: .balanced, targetFPS: 60, particleRatio: 0.7, ringSegments: 64, sphereSubdivisions: 3, glowMultiplier: 0.7, trailEnabled: true)

        if resolved.sphereSubdivisions != currentSubdivisions, lastTimestamp - lastProfileChange > 5 {
            lastProfileChange = lastTimestamp
            buildMeshes(subdivisions: resolved.sphereSubdivisions)
        }

        let reduceMotion = settings?.reduceMotionActive ?? false
        let animMult = reduceMotion ? Float(0.05) : Float(settings?.animationIntensity ?? 0.85)
        let dt = rawDt * animMult

        let age = Float(wakePulse.map { Date().timeIntervalSince($0) } ?? 2)
        let burst: Float = !reduceMotion && age >= 0 && age < 0.86 ? sin(.pi * age / 0.86) : 0
        alignment = burst*burst
        let after = Float(outcome.map { Date().timeIntervalSince($0) } ?? 2)
        completion = !reduceMotion && after >= 0 && after < 1.4 ? sin(.pi * after / 1.4) : 0
        lightFront = age >= 0 && age < 0.9 && !reduceMotion ? 2.04 * (1 - age / 0.9) : -1
        ignition = reduceMotion ? 1 : min(1,ignition + rawDt * 1.35)
        let stateProfile = MitraStateVisualProfile.profile(for: visualState)
        let blendRate = min(1.0, rawDt * 4.5)
        let wakeColor = SIMD3<Float>(0.22, 0.94, 1.0)
        let target = stateProfile.primaryColor * (1 - burst) + wakeColor * burst
        let finishColor = failed ? SIMD3<Float>(1,0.54,0.18) : SIMD3<Float>(0.29,0.89,0.74)
        smoothedPrimary += (target * (1 - completion) + finishColor * completion - smoothedPrimary) * blendRate
        smoothedSecondary += (stateProfile.secondaryColor - smoothedSecondary) * blendRate
        smoothedIntensity += (stateProfile.coreIntensity - smoothedIntensity) * blendRate
        smoothedScanActive += (stateProfile.scanActive - smoothedScanActive) * blendRate
        smoothedPulseBoost += (stateProfile.pulseBoost + burst * 1.6 - smoothedPulseBoost) * blendRate
        smoothedRingSpeed1 += (stateProfile.ringSpeed1 - smoothedRingSpeed1) * blendRate
        smoothedRingSpeed2 += (stateProfile.ringSpeed2 - smoothedRingSpeed2) * blendRate
        smoothedRingSpeed3 += (stateProfile.ringSpeed3 - smoothedRingSpeed3) * blendRate
        smoothedParticleSpeed += (stateProfile.particleSpeed - smoothedParticleSpeed) * blendRate
        smoothedTransferBoost += (stateProfile.radialTransferBoost - smoothedTransferBoost) * blendRate

        audioController.update(
            micLevel: micLevel,
            speechLevel: speechLevel,
            micLive: micLive,
            isSpeaking: isSpeaking,
            sensitivity: Float(settings?.voiceVizSensitivity ?? 1.15),
            dt: rawDt,
            reduceMotion: reduceMotion
        )
        let audioAmp = audioController.combinedAmplitude

        camera.stateZoomBias = stateProfile.cameraZoomBias - 0.13 * burst
        camera.update(dt: rawDt, isDragging: isDragging, reduceMotion: reduceMotion, idleDriftEnabled: visualState == .idle || visualState == .wakeListening)

        if !reduceMotion {
            animTime += dt * stateProfile.breathSpeed
            ringAngle1 += dt * (smoothedRingSpeed1 + burst * 1.2) * (1.0 + audioAmp * 0.55)
            ringAngle2 += dt * (smoothedRingSpeed2 - burst * 0.75) * (1.0 + audioAmp * 0.75)
            ringAngle3 += dt * smoothedRingSpeed3
            scanAngle += dt * 1.85
        }

        return (resolved, audioAmp, reduceMotion)
    }

    private func encodeScene(
        into encoder: MTLRenderCommandEncoder,
        drawableSize: CGSize,
        boundsSize: CGSize,
        now: TimeInterval,
        resolved: ResolvedRenderProfile,
        audioAmp: Float,
        reduceMotion: Bool,
        emitAnchors: Bool
    ) {
        let aspect = Float(drawableSize.width / max(1.0, drawableSize.height))
        let viewMat = camera.viewMatrix
        let fov: Float = isFloatingMini ? 46 : 42
        let projMat = camera.projectionMatrix(aspect: aspect, fovDegrees: fov / max(0.4, min(1,aspect)))
        let vpMat = projMat * viewMat
        let camPos = SIMD4<Float>(camera.cameraPosition, 1.0)
        let glowStrength = resolved.glowMultiplier

        func makeUniforms(model: simd_float4x4, layerFlag: Float) -> MitraUniforms {
            MitraUniforms(
                viewProjectionMatrix: vpMat,
                modelMatrix: model,
                normalMatrix: model,
                cameraPosition: camPos,
                primaryColor: SIMD4<Float>(smoothedPrimary, lightFront),
                secondaryColor: SIMD4<Float>(smoothedSecondary, progress),
                paramsA: SIMD4<Float>(animTime, audioAmp, glowStrength, smoothedIntensity * (0.25 + 0.75 * ignition)),
                paramsB: SIMD4<Float>(scanAngle, smoothedScanActive, smoothedPulseBoost, layerFlag)
            )
        }

        // 1. Subtle Volumetric Corona Billboard
        encoder.setDepthStencilState(depthReadOnlyState)
        encoder.setRenderPipelineState(coronaPipeline)
        let billboardMat = MitraCameraController.rotationMatrix(angle: camera.yaw + camera.hoverNormalized.x * 0.12, axis: SIMD3<Float>(0, 1, 0))
            * MitraCameraController.rotationMatrix(angle: -(camera.pitch + camera.hoverNormalized.y * 0.09), axis: SIMD3<Float>(1, 0, 0))
        var coronaUniforms = makeUniforms(model: billboardMat, layerFlag: 0)
        encoder.setVertexBuffer(coronaQuadMesh.vertexBuffer, offset: 0, index: 0)
        encoder.setVertexBytes(&coronaUniforms, length: MemoryLayout<MitraUniforms>.stride, index: 1)
        encoder.setFragmentBytes(&coronaUniforms, length: MemoryLayout<MitraUniforms>.stride, index: 1)
        encoder.drawIndexedPrimitives(type: .triangle, indexCount: coronaQuadMesh.indexCount, indexType: .uint32, indexBuffer: coronaQuadMesh.indexBuffer, indexBufferOffset: 0)

        let x = SIMD3<Float>(1,0,0), y = SIMD3<Float>(0,1,0), z = SIMD3<Float>(0,0,1)
        func spin(_ angle: Float, _ axis: SIMD3<Float>) -> simd_float4x4 {
            MitraCameraController.rotationMatrix(angle:angle, axis:axis)
        }
        func rotor(_ tilt: Float, _ roll: Float, _ angle: Float) -> simd_float4x4 {
            let tiltNow = tilt + (1.41 - tilt)*alignment
            return spin(roll*(1-alignment),z) * spin(tiltNow,x) * spin(angle,y)
        }
        let stone = spin(animTime * 0.19,y)
        encoder.setDepthStencilState(depthWriteState)
        encoder.setRenderPipelineState(spherePipeline)
        encoder.setFragmentBuffer(planes,offset:0,index:2)
        drawMesh(encoder:encoder,mesh:crystalMesh,uniforms:makeUniforms(model:stone,layerFlag:2))
        // Depth-tested metal before the optical layer. Recesses and keys
        // share each rotor's rigid transform.
        encoder.setRenderPipelineState(ringPipeline)
        func mount(_ mesh: MeshBuffers, _ transform: simd_float4x4, _ material: Float) {
            drawMesh(encoder:encoder,mesh:mesh,uniforms:makeUniforms(model:transform, layerFlag:material))
        }
        let inner = rotor(0.65,-0.94,-ringAngle1)
        mount(nucleusGimbalMesh,inner,1)
        mount(nucleusFinsMesh,inner,6)
        let ring1Model = rotor(1.23,0.63,ringAngle1 * 0.55)
        mount(titaniumPrimaryMesh,ring1Model,1)
        mount(primaryTrackMesh,ring1Model,5)
        let ring2Model = rotor(0.80,0.88,ringAngle2 * 0.68)
        mount(segmentedStatorMesh,ring2Model,2)
        mount(statorTrackMesh,ring2Model,5)
        mount(conductor,ring2Model,1)
        let ring3Model = rotor(1.17,-0.48,ringAngle3 * 0.36)
        mount(outerTitaniumMesh,ring3Model,3)
        mount(caliperCouplersMesh,ring3Model,6)
        mount(bezel,ring3Model,5)
        mount(keyStops,ring3Model,2)
        mount(bearings,ring3Model,1)
        mount(tickRingMesh,ring3Model,4)
        encoder.setDepthStencilState(depthReadOnlyState)
        encoder.setRenderPipelineState(spherePipeline)
        drawMesh(encoder:encoder,mesh:vaneMesh,uniforms:makeUniforms(model:spin(-animTime*0.10,y),layerFlag:0))
        encoder.setCullMode(.back)
        drawMesh(encoder:encoder, mesh:outerEnergyFieldMesh, uniforms:makeUniforms(model:spin(animTime*0.055,y),layerFlag:1))
        encoder.setCullMode(.none)

        // 5. SYSTEM E: 360° Radial Voice Waveform Integrated Directly Around the Core
        updateAndDrawRadialWaveform(
            encoder: encoder,
            vpMat: vpMat,
            ringTilt: ring1Model,
            audioAmp: audioAmp
        )

        // 6. SYSTEM D: Guided Data Stream Particles & Radial Conduit Transfers
        let activeParticles = max(36, Int(Float(maxParticles) * resolved.particleRatio))
        updateAndDrawParticles(
            encoder: encoder,
            count: activeParticles,
            uniforms: makeUniforms(model: matrix_identity_float4x4, layerFlag: 0),
            speedMult: smoothedParticleSpeed,
            audioAmp: audioAmp,
            transferBoost: smoothedTransferBoost,
            drawTrails: resolved.trailEnabled && !reduceMotion
        )

        if emitAnchors, camera.activePreset == .coreDetail, !isFloatingMini, now - lastAnchorTimestamp >= 0.08, let onAnchorsUpdated {
            lastAnchorTimestamp = now
            let anchorsWorld: [(String, String, SIMD3<Float>)] = [
                ("core", "REACTOR // \(visualState.rawValue)", (ring1Model * SIMD4<Float>(1.16, 0.18, 0, 1)).xyz),
                ("orbit", isSpeaking ? "VOICE OUTPUT // LIVE" : (micLive ? "INPUT AUDIO // LIVE" : "ORBITAL TELEMETRY"), (ring3Model * SIMD4<Float>(-1.82, 0.12, 0.35, 1)).xyz)
            ]
            let projected = anchorsWorld.compactMap { item -> MitraProjectedAnchor? in
                guard let pt = camera.project(worldPoint: item.2, viewportSize: boundsSize) else { return nil }
                return MitraProjectedAnchor(id: item.0, label: item.1, point: pt)
            }
            onAnchorsUpdated(projected)
        }
    }

    private func drawMesh(encoder: MTLRenderCommandEncoder, mesh: MeshBuffers, uniforms: MitraUniforms) {
        var u = uniforms
        encoder.setVertexBuffer(mesh.vertexBuffer, offset: 0, index: 0)
        encoder.setVertexBytes(&u, length: MemoryLayout<MitraUniforms>.stride, index: 1)
        encoder.setFragmentBytes(&u, length: MemoryLayout<MitraUniforms>.stride, index: 1)
        encoder.drawIndexedPrimitives(type: .triangle, indexCount: mesh.indexCount, indexType: .uint32, indexBuffer: mesh.indexBuffer, indexBufferOffset: 0)
    }

    private func updateAndDrawRadialWaveform(
        encoder: MTLRenderCommandEncoder,
        vpMat: simd_float4x4,
        ringTilt: simd_float4x4,
        audioAmp: Float
    ) {
        guard let wBuf = radialWaveBuffer else { return }
        let ptr = wBuf.contents().bindMemory(to: MitraParticleVertex.self, capacity: radialWaveCount * 2)
        let bins = audioController.waveformBins
        let activeAudio = micLive || isSpeaking
        let baseRadius: Float = 1.16

        let colRGB: SIMD3<Float> = isSpeaking
            ? SIMD3<Float>(0.286, 0.910, 0.749)
            : (micLive ? SIMD3<Float>(0.329, 0.902, 1.0) : smoothedPrimary)

        for i in 0..<radialWaveCount {
            let angle = (Float(i) / Float(radialWaveCount)) * 2.0 * .pi
            // Mirror 28 audio bins cleanly around the 360° circle
            let halfIdx = i < radialWaveCount / 2 ? i : (radialWaveCount - 1 - i)
            let binIdx = min(bins.count - 1, (halfIdx * bins.count) / (radialWaveCount / 2))
            let binVal = activeAudio ? bins[binIdx] : 0.0
            let barLen: Float = activeAudio ? (0.025 + binVal * 0.30 + audioAmp * 0.06) : 0.018
            let alpha: Float = activeAudio ? min(0.95, 0.45 + binVal * 0.6) : 0.16

            let dir = SIMD3<Float>(cos(angle), 0, sin(angle))
            let pIn = (ringTilt * SIMD4<Float>(dir * baseRadius, 1.0)).xyz
            let pOut = (ringTilt * SIMD4<Float>(dir * (baseRadius + barLen), 1.0)).xyz

            ptr[i * 2] = MitraParticleVertex(positionSize: SIMD4<Float>(pIn, 1), color: SIMD4<Float>(colRGB * 0.85, alpha * 0.65))
            ptr[i * 2 + 1] = MitraParticleVertex(positionSize: SIMD4<Float>(pOut, 1), color: SIMD4<Float>(colRGB, alpha))
        }

        encoder.setRenderPipelineState(trailPipeline)
        var u = MitraUniforms(
            viewProjectionMatrix: vpMat,
            modelMatrix: matrix_identity_float4x4,
            normalMatrix: matrix_identity_float4x4,
            cameraPosition: .zero,
            primaryColor: .zero,
            secondaryColor: .zero,
            paramsA: .zero,
            paramsB: .zero
        )
        encoder.setVertexBuffer(wBuf, offset: 0, index: 0)
        encoder.setVertexBytes(&u, length: MemoryLayout<MitraUniforms>.stride, index: 1)
        encoder.drawPrimitives(type: .line, vertexStart: 0, vertexCount: radialWaveCount * 2)
    }

    private func updateAndDrawParticles(
        encoder: MTLRenderCommandEncoder,
        count: Int,
        uniforms: MitraUniforms,
        speedMult: Float,
        audioAmp: Float,
        transferBoost: Float,
        drawTrails: Bool
    ) {
        guard let pBuf = particleBuffer, let tBuf = trailBuffer else { return }
        let pPtr = pBuf.contents().bindMemory(to: MitraParticleVertex.self, capacity: count)
        let tPtr = tBuf.contents().bindMemory(to: MitraParticleVertex.self, capacity: count * 2)

        for i in 0..<count {
            let s = particleSeeds[i]
            let colorRGB = simd_mix(smoothedSecondary, smoothedPrimary, SIMD3<Float>(repeating: s.tintMix))

            let pos: SIMD3<Float>
            let tailPos: SIMD3<Float>
            let alpha: Float

            if s.isRadialTransfer {
                // Guided radial conduit transfer between orbital ring (r=1.82) and inner nucleus (r=0.48)
                let cycle = fract(s.initialPhase / (2.0 * .pi) + animTime * (0.28 + transferBoost * 0.45))
                let r = 0.48 + (1.0 - cycle) * 1.32
                let rTail = min(1.85, r + 0.14 * max(0.4, transferBoost))
                let theta = s.initialPhase + animTime * s.angularSpeed * 0.35
                pos = rotateOrbitPoint(x: r * cos(theta), z: r * sin(theta), inc: s.inclination, node: s.ascendingNode)
                tailPos = rotateOrbitPoint(x: rTail * cos(theta), z: rTail * sin(theta), inc: s.inclination, node: s.ascendingNode)
                alpha = sin(cycle * .pi) * (0.35 + transferBoost * 0.55)
            } else {
                let theta = s.initialPhase + animTime * s.angularSpeed * speedMult
                let radius = s.orbitRadius * (1.0 + audioAmp * 0.06)
                pos = rotateOrbitPoint(x: radius * cos(theta), z: radius * sin(theta), inc: s.inclination, node: s.ascendingNode)
                let tailTheta = theta - s.angularSpeed * 0.16 * max(0.45, speedMult)
                tailPos = rotateOrbitPoint(x: radius * cos(tailTheta), z: radius * sin(tailTheta), inc: s.inclination, node: s.ascendingNode)
                alpha = Float(0.48 + 0.42 * sin(animTime * 2.0 + s.initialPhase))
            }

            pPtr[i] = MitraParticleVertex(
                positionSize: SIMD4<Float>(pos, s.size * (1.0 + audioAmp * 0.35)),
                color: SIMD4<Float>(colorRGB, alpha)
            )
            if drawTrails {
                tPtr[i * 2] = MitraParticleVertex(positionSize: SIMD4<Float>(tailPos, 1), color: SIMD4<Float>(colorRGB, 0.0))
                tPtr[i * 2 + 1] = MitraParticleVertex(positionSize: SIMD4<Float>(pos, 1), color: SIMD4<Float>(colorRGB, alpha * 0.58))
            }
        }

        var u = uniforms
        if drawTrails {
            encoder.setRenderPipelineState(trailPipeline)
            encoder.setVertexBuffer(tBuf, offset: 0, index: 0)
            encoder.setVertexBytes(&u, length: MemoryLayout<MitraUniforms>.stride, index: 1)
            encoder.drawPrimitives(type: .line, vertexStart: 0, vertexCount: count * 2)
        }

        encoder.setRenderPipelineState(particlePipeline)
        encoder.setVertexBuffer(pBuf, offset: 0, index: 0)
        encoder.setVertexBytes(&u, length: MemoryLayout<MitraUniforms>.stride, index: 1)
        encoder.drawPrimitives(type: .point, vertexStart: 0, vertexCount: count)
    }

    private func rotateOrbitPoint(x: Float, z: Float, inc: Float, node: Float) -> SIMD3<Float> {
        let cosI = cos(inc), sinI = sin(inc)
        let y1 = -z * sinI
        let z1 = z * cosI
        let cosN = cos(node), sinN = sin(node)
        return SIMD3<Float>(x * cosN - z1 * sinN, y1, x * sinN + z1 * cosN)
    }

    private func fract(_ x: Float) -> Float {
        x - floor(x)
    }
}

final class InteractiveMetalView: NSView {
    private var link: CAMetalDisplayLink?
    private var scaleLimit: CGFloat = 2
    override func makeBackingLayer() -> CALayer { CAMetalLayer() }
    override func layout() {
        super.layout()
        updateResolution()
    }
    override func viewDidChangeBackingProperties() { super.viewDidChangeBackingProperties(); updateResolution() }
    private func updateResolution() {
        guard let surface = layer as? CAMetalLayer, bounds.width > 1, bounds.height > 1 else { return }
        let scale = min(scaleLimit, window?.backingScaleFactor ?? 2, 2160 / max(bounds.width,bounds.height))
        let size = CGSize(width: round(bounds.width * scale), height: round(bounds.height * scale))
        if surface.drawableSize != size { surface.drawableSize = size }
    }
    func start(_ controller: MitraCore3DRenderer) {
        renderer = controller
        wantsLayer = true
        guard let surface = layer as? CAMetalLayer else { return }
        surface.device = controller.device
        surface.pixelFormat = .bgra8Unorm
        surface.isOpaque = false
        surface.framebufferOnly = true
        surface.maximumDrawableCount = 3
        let clock = CAMetalDisplayLink(metalLayer: surface)
        clock.delegate = controller
        clock.preferredFrameLatency = 2
        clock.add(to: .main, forMode: .common)
        link = clock
    }
    func configure(visible: Bool, eco: Bool) {
        link?.isPaused = !visible
        let cap: CGFloat = eco ? 1.5 : 2
        if cap != scaleLimit { scaleLimit = cap; updateResolution() }
    }
    func stop() { link?.invalidate(); link = nil }

    weak var renderer: MitraCore3DRenderer?
    var onPrimaryClick: (() -> Void)?
    private var tracking: NSTrackingArea?
    private var pendingClick: Task<Void,Never>?
    private var dragDistance: CGFloat = 0

    override var acceptsFirstResponder: Bool { true }

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        if let tracking { removeTrackingArea(tracking) }
        let area = NSTrackingArea(
            rect: bounds,
            options: [.mouseMoved, .mouseEnteredAndExited, .activeInKeyWindow, .inVisibleRect],
            owner: self,
            userInfo: nil
        )
        addTrackingArea(area)
        tracking = area
    }

    override func mouseDown(with event: NSEvent) {
        dragDistance = 0
        if event.clickCount == 2 {
            pendingClick?.cancel()
            renderer?.camera.reset()
        }
    }

    override func mouseDragged(with event: NSEvent) {
        dragDistance += hypot(event.deltaX, event.deltaY)
        renderer?.isDragging = true
        renderer?.camera.orbit(deltaX: Float(event.deltaX), deltaY: Float(event.deltaY))
    }

    override func mouseUp(with event: NSEvent) {
        renderer?.isDragging = false
        if event.clickCount == 1 && dragDistance < 4 {
            pendingClick?.cancel()
            pendingClick = Task { [weak self] in
                try? await Task.sleep(for: .seconds(NSEvent.doubleClickInterval))
                guard !Task.isCancelled, self?.window?.isKeyWindow == true else { return }
                self?.onPrimaryClick?()
            }
        }
    }

    override func mouseMoved(with event: NSEvent) {
        let pt = convert(event.locationInWindow, from: nil)
        guard bounds.width > 1, bounds.height > 1 else { return }
        let nx = Float((pt.x / bounds.width) * 2.0 - 1.0)
        let ny = Float((pt.y / bounds.height) * 2.0 - 1.0)
        renderer?.camera.setHover(normalizedX: nx, normalizedY: ny)
    }

    override func mouseExited(with event: NSEvent) {
        renderer?.camera.setHover(normalizedX: 0, normalizedY: 0)
    }

    override func scrollWheel(with event: NSEvent) {
        renderer?.camera.zoom(delta: Float(event.scrollingDeltaY) * (event.hasPreciseScrollingDeltas ? 0.08 : 0.6))
    }
}

struct MitraCore3DView: NSViewRepresentable {
    let visualState: MitraVisualState
    var wakePulse: Date? = nil
    var progress: Float = 0
    var outcome: Date? = nil
    var failed = false
    var reset: UUID? = nil
    let micLevel: Float
    let speechLevel: Float
    let micLive: Bool
    let isSpeaking: Bool
    var isFloatingMini: Bool = false
    var cameraPreset: MitraCameraPreset = .orbit
    @ObservedObject var settings: MitraGraphicsSettings
    @ObservedObject var monitor: MitraPerformanceMonitor
    var onTapCore: (() -> Void)?
    var onAnchorsUpdated: (([MitraProjectedAnchor]) -> Void)?

    final class Coordinator {
        var renderer: MitraCore3DRenderer?
        var reset: UUID?
        var lastPreset: MitraCameraPreset = .orbit
    }

    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeNSView(context: Context) -> NSView {
        guard let renderer = MitraCore3DRenderer(settings: settings, monitor: monitor) else {
            return NSView()
        }
        context.coordinator.renderer = renderer
        context.coordinator.lastPreset = cameraPreset
        renderer.camera.applyPreset(cameraPreset)

        let view = InteractiveMetalView(frame: .zero)
        view.start(renderer)
        view.onPrimaryClick = onTapCore
        return view
    }

    static func dismantleNSView(_ nsView: NSView, coordinator: Coordinator) {
        (nsView as? InteractiveMetalView)?.stop()
        coordinator.renderer = nil
    }

    func updateNSView(_ nsView: NSView, context: Context) {
        guard let renderer = context.coordinator.renderer, let mtk = nsView as? InteractiveMetalView else { return }
        if context.coordinator.lastPreset != cameraPreset || context.coordinator.reset != reset {
            context.coordinator.reset = reset
            context.coordinator.lastPreset = cameraPreset
            renderer.camera.applyPreset(cameraPreset)
        }
        renderer.visualState = visualState
        renderer.wakePulse = wakePulse
        renderer.progress = progress
        renderer.outcome = outcome
        renderer.failed = failed
        renderer.micLevel = micLevel
        renderer.speechLevel = speechLevel
        renderer.micLive = micLive
        renderer.isSpeaking = isSpeaking
        renderer.isFloatingMini = isFloatingMini
        renderer.settings = settings
        renderer.monitor = monitor
        renderer.onAnchorsUpdated = onAnchorsUpdated
        mtk.onPrimaryClick = onTapCore
        mtk.configure(visible: monitor.isWindowVisible, eco: monitor.isLowPowerMode || isFloatingMini || settings.selectedProfile == .eco)
    }
}

private extension SIMD4 where Scalar == Float {
    var xyz: SIMD3<Float> { SIMD3<Float>(x, y, z) }
}
