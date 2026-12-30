#if os(macOS)
import Foundation
import Metal

private let shader = """
    #include <metal_stdlib>
    using namespace metal;

    vertex float4 triangle(uint i [[vertex_id]]) {
        const float2 vertices[] = { {-1, -1}, {3, -1}, {-1, 3} };
        return float4(vertices[i], 0, 1);
    }

    fragment float4 tiles(float4 position [[position]], constant uint &frame [[buffer(0)]]) {
        const uint2 xy = uint2(position.xy);
        return float4((xy.x / 32u) % 2u, (xy.y / 32u) % 2u, frame % 2u, 1);
    }
    """

private enum Failure: Error {
    case noMetal, allocation, encoding, incomplete
}

private func elapsedMS(_ start: UInt64) -> Double {
    Double(DispatchTime.now().uptimeNanoseconds - start) / 1e6
}

func render() throws {
    let width = 1920, height = 1080, stride = width * 4
    guard let device = MTLCreateSystemDefaultDevice(),
          let queue = device.makeCommandQueue() else { throw Failure.noMetal }
    let start = DispatchTime.now().uptimeNanoseconds
    let library = try device.makeLibrary(source: shader, options: nil)
    let pipeline = MTLRenderPipelineDescriptor()
    pipeline.vertexFunction = library.makeFunction(name: "triangle")
    pipeline.fragmentFunction = library.makeFunction(name: "tiles")
    pipeline.colorAttachments[0].pixelFormat = .rgba8Unorm
    let state = try device.makeRenderPipelineState(descriptor: pipeline)
    let compileMS = elapsedMS(start)

    let desc = MTLTextureDescriptor.texture2DDescriptor(
        pixelFormat: .rgba8Unorm, width: width, height: height, mipmapped: false)
    desc.storageMode = .private
    desc.usage = .renderTarget
    guard let target = device.makeTexture(descriptor: desc),
          let buffer = device.makeBuffer(length: stride * height, options: .storageModeShared)
        else { throw Failure.allocation }
    let pass = MTLRenderPassDescriptor()
    pass.colorAttachments[0].texture = target
    pass.colorAttachments[0].loadAction = .clear
    pass.colorAttachments[0].storeAction = .store

    var samples: [Double] = []
    for i in 0..<10 {
        let begin = DispatchTime.now().uptimeNanoseconds
        guard let cmd = queue.makeCommandBuffer(),
              let encoder = cmd.makeRenderCommandEncoder(descriptor: pass)
            else { throw Failure.encoding }
        var frame = UInt32(i)
        encoder.setRenderPipelineState(state)
        encoder.setFragmentBytes(&frame, length: 4, index: 0)
        encoder.drawPrimitives(type: .triangle, vertexStart: 0, vertexCount: 3)
        encoder.endEncoding()
        guard let blit = cmd.makeBlitCommandEncoder() else { throw Failure.encoding }
        blit.copy(from: target, sourceSlice: 0, sourceLevel: 0,
                  sourceOrigin: MTLOrigin(x: 0, y: 0, z: 0),
                  sourceSize: MTLSize(width: width, height: height, depth: 1),
                  to: buffer, destinationOffset: 0, destinationBytesPerRow: stride,
                  destinationBytesPerImage: stride * height)
        blit.endEncoding()
        cmd.commit()
        cmd.waitUntilCompleted()
        guard cmd.status == .completed else { throw cmd.error ?? Failure.incomplete }
        samples.append(elapsedMS(begin))
        // Persist the last two opposite phases after timing, for an independent CPU oracle.
        if i >= 8 {
            try withExtendedLifetime(buffer) {
                let bytes = Data(bytesNoCopy: buffer.contents(), count: stride * height, deallocator: .none)
                try bytes.write(to: URL(fileURLWithPath: "frame\(i % 2).rgba"), options: .withoutOverwriting)
            }
        }
    }
    let result: [String: Any] = [
        "device": device.name, "pipeline_ms": compileMS, "render_readback_ms": samples,
    ]
    FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: result))
}
#endif
