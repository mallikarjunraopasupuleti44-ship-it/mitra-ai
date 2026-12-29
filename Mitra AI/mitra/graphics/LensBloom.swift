import Metal
import MetalPerformanceShaders

// Reuse private textures on one ordered command queue. The CAMetalLayer stays framebuffer-only.
final class LensBloom {
    private let device: MTLDevice
    private let extract, combine: MTLRenderPipelineState
    private let gaussian: MPSImageGaussianBlur
    private var scene, highlights, blurred: MTLTexture?

    init(device: MTLDevice, library: MTLLibrary) throws {
        self.device = device
        gaussian = MPSImageGaussianBlur(device:device,sigma:3.6)
        func pipeline(_ shader: String) throws -> MTLRenderPipelineState {
            let desc = MTLRenderPipelineDescriptor()
            desc.vertexFunction = library.makeFunction(name:"postVertex")
            desc.fragmentFunction = library.makeFunction(name:shader)
            desc.colorAttachments[0].pixelFormat = .bgra8Unorm
            return try device.makeRenderPipelineState(descriptor:desc)
        }
        extract = try pipeline("highlights")
        combine = try pipeline("composite")
    }

    func prepare(_ target: MTLTexture) -> MTLTexture? {
        if scene?.width != target.width || scene?.height != target.height {
            let desc = MTLTextureDescriptor.texture2DDescriptor(pixelFormat:target.pixelFormat,
                width:target.width,height:target.height,mipmapped:false)
            desc.usage = [.renderTarget,.shaderRead]
            desc.storageMode = .private
            scene = device.makeTexture(descriptor:desc)
            desc.width = max(1,target.width/4)
            desc.height = max(1,target.height/4)
            highlights = device.makeTexture(descriptor:desc)
            desc.usage = [.shaderRead,.shaderWrite]
            blurred = device.makeTexture(descriptor:desc)
        }
        return highlights == nil || blurred == nil ? nil : scene
    }

    func encode(_ buffer: MTLCommandBuffer, target: MTLTexture, strength: Float) {
        guard let scene, let highlights, let blurred else { return }
        func pass(_ pipeline: MTLRenderPipelineState, _ dest: MTLTexture, composite: Bool) {
            let descriptor = MTLRenderPassDescriptor()
            descriptor.colorAttachments[0].texture = dest
            descriptor.colorAttachments[0].loadAction = .dontCare
            descriptor.colorAttachments[0].storeAction = .store
            guard let encoder = buffer.makeRenderCommandEncoder(descriptor:descriptor) else { return }
            encoder.setRenderPipelineState(pipeline)
            encoder.setFragmentTexture(scene,index:0)
            if composite {
                var amount = strength
                encoder.setFragmentTexture(blurred,index:1)
                encoder.setFragmentBytes(&amount,length:MemoryLayout<Float>.stride,index:0)
            }
            encoder.drawPrimitives(type:.triangle,vertexStart:0,vertexCount:3)
            encoder.endEncoding()
        }
        pass(extract,highlights,composite:false)
        gaussian.encode(commandBuffer:buffer,sourceTexture:highlights,destinationTexture:blurred)
        pass(combine,target,composite:true)
    }
}
