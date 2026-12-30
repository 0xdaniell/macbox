//! Four scissored draws per frame through the same Metal runtime as Reims.
//! Verify the whole shared texture, including moving color boundaries.
use ash::vk;
use metal2vulkan_runtime::*;
use std::time::Instant;

const WIDTH: u32 = 1920;
const HEIGHT: u32 = 1080;
const PIXELS: usize = (WIDTH * HEIGHT) as usize;
const FORMAT: PixelFormat = PixelFormat::RGBA8Unorm;
const RGB: [[u8; 4]; 4] = [
    [255, 0, 0, 255],
    [0, 255, 0, 255],
    [0, 0, 255, 255],
    [255, 255, 0, 255],
];

fn main() {
    const FRAMES: usize = 104;
    let mode = std::env::args()
        .nth(2)
        .unwrap_or_else(|| "compare".to_owned());
    let depth = match mode.as_str() {
        "compare" | "serial" => 1,
        "overlap" => 2,
        _ => panic!("expected compare, serial or overlap"),
    };
    let air = std::fs::read(
        std::env::args_os()
            .nth(1)
            .expect("supply runtime_examples.air"),
    )
    .expect("read AIR fixture");
    let instance = Instance::new(&[]).expect("Vulkan loader");
    let (_, raw) = instance.raw();
    let physical = instance
        .physical_devices()
        .unwrap()
        .into_iter()
        .find(|gpu| {
            // SAFETY: enumerated from this live instance.
            let p = unsafe { raw.get_physical_device_properties(gpu.raw()) };
            if matches!(
                p.device_type,
                vk::PhysicalDeviceType::INTEGRATED_GPU | vk::PhysicalDeviceType::DISCRETE_GPU
            ) {
                eprintln!(
                    "adapter={} vendor={:#x} device={:#x}",
                    p.device_name_as_c_str().unwrap().to_string_lossy(),
                    p.vendor_id,
                    p.device_id
                );
                true
            } else {
                false
            }
        })
        .expect("no hardware GPU in selected Vulkan driver");
    let device = Device::new(&physical, DeviceOptions::default()).expect("Metal device");
    let start = Instant::now();
    let library = Library::from_air(&air).expect("Metal AIR library");
    let source =
        |name| StageSource::Function(FunctionDescriptor::new(library.function(name).unwrap()));
    let mut desc = RenderPipelineDescriptor::new(source("colored_vertex"));
    desc.fragment = Some(source("colored_fragment"));
    desc.color_attachments[0] = Some(ColorAttachmentDescriptor::new(FORMAT));
    let pipeline = device
        .new_render_pipeline_state(&desc, |_| Ok(Vec::new()))
        .expect("AIR pipeline");
    eprintln!("pipeline_us={}", start.elapsed().as_micros());

    let mut desc = TextureDescriptor::new(TextureType::Type2D, FORMAT, WIDTH, HEIGHT);
    desc.storage_mode = StorageMode::Shared;
    desc.usage = TextureUsage::RENDER_TARGET;
    let texture = device.new_texture_for_views(&desc).expect("shared texture");
    let mut pass = RenderPassDescriptor::default();
    pass.color_attachments[0].texture = Some(texture.clone());
    pass.color_attachments[0].load_action = LoadAction::Clear;
    let queue = device.new_command_queue(2).expect("queue");
    let mut pixels = vec![0; PIXELS * 4];
    let positions = [-1f32, -1., 3., -1., -1., 3.].map(f32::to_le_bytes);
    let colors = RGB.map(|rgba| rgba.map(|v| (v as f32 / 255.).to_le_bytes()).repeat(3));
    let bytes = pixels.len() as u64;
    let layout = BufferLayout {
        offset: 0,
        bytes_per_row: 4 * WIDTH as u64,
        bytes_per_image: bytes,
    };
    let region = Region {
        origin: [0; 3],
        size: [WIDTH, HEIGHT, 1],
    };
    let outputs: Vec<_> = (0..depth)
        .map(|_| {
            let block = device.take_block(MemoryClass::Shared, bytes).unwrap();
            let mapped = device.new_buffer(block.id, 0, bytes, Some(0)).unwrap();
            let ptr = mapped.contents().expect("CPU mapping");
            // SAFETY: the new shared buffer holds exactly this many bytes. No work is in flight.
            unsafe { std::ptr::write_bytes(ptr.as_ptr(), 0, pixels.len()) };
            mapped
        })
        .collect();

    let rows = HEIGHT as usize / 2;
    let submit = |frame: usize| {
        // Eight warm-up frames then 24 ABBA blocks in comparison mode.
        let blit = mode != "compare" || matches!(frame % 4, 1 | 2);
        let split = WIDTH as usize / 3 + (frame * 43 % 640);
        let start = Instant::now();
        let cmd = queue.command_buffer().expect("command buffer");
        let mut encoder = cmd.render_command_encoder(&pass).expect("encoder");
        encoder.set_render_pipeline_state(&pipeline).unwrap();
        encoder
            .set_vertex_bytes(positions.as_flattened(), 0)
            .unwrap();
        for q in 0..4 {
            let (x, width) = if q % 2 == 0 {
                (0, split)
            } else {
                (split, WIDTH as usize - split)
            };
            encoder.set_scissor_rect(ScissorRect {
                x: x as u64,
                y: (q / 2 * rows) as u64,
                width: width as u64,
                height: rows as u64,
            });
            encoder
                .set_vertex_bytes(colors[(q + frame) % 4].as_flattened(), 1)
                .unwrap();
            encoder
                .draw_primitives(PrimitiveType::Triangle, 0, 3, 1, 0)
                .unwrap();
        }
        encoder.end_encoding();
        if blit {
            let mut copy = cmd.blit_command_encoder().unwrap();
            copy.copy_from_texture_to_buffer(
                &texture,
                TexturePlace::default(),
                region.size,
                &outputs[frame % depth],
                layout,
            )
            .unwrap();
            copy.end_encoding();
        }
        cmd.commit().unwrap();
        (frame, cmd, start, split, blit)
    };

    println!("frame,method,gpu_ns,submit_wait_ns,read_ns,verified_at_ns,pixels_verified");
    let clock = Instant::now();
    let mut submitted = std::collections::VecDeque::new();
    for next in 0..FRAMES + depth - 1 {
        if next < FRAMES {
            submitted.push_back(submit(next));
        }
        if next + 1 < depth {
            continue;
        }
        let (frame, cmd, start, split, blit) = submitted.pop_front().unwrap();
        cmd.wait_until_completed().unwrap();
        assert_eq!(cmd.error(), None);
        let waited = start.elapsed();
        let read = Instant::now();
        let method = if blit {
            let ptr = outputs[frame % depth].contents().unwrap();
            // SAFETY: the mapped buffer is live, its GPU copy completed, and the next
            // submitted frame uses another slot. The CPU reads into a distinct Vec.
            let rgba = unsafe { std::slice::from_raw_parts(ptr.as_ptr(), pixels.len()) };
            pixels.copy_from_slice(rgba);
            "blit"
        } else {
            texture
                .get_bytes(&mut pixels, layout.bytes_per_row, bytes, region, 0, 0)
                .unwrap();
            "get_bytes"
        };
        let elapsed = read.elapsed();
        for (y, row) in pixels.chunks_exact(WIDTH as usize * 4).enumerate() {
            for (x, value) in row.chunks_exact(4).enumerate() {
                let q = 2 * (y / rows) + usize::from(x >= split);
                assert_eq!(
                    value,
                    &RGB[(q + frame) % 4],
                    "frame {frame} pixel ({x},{y})"
                );
            }
        }
        let gpu = cmd.gpu_end_time() - cmd.gpu_start_time();
        println!(
            "{frame},{method},{gpu},{},{},{},{PIXELS}",
            waited.as_nanos(),
            elapsed.as_nanos(),
            clock.elapsed().as_nanos()
        );
        // A stale frame or incomplete read must fail even when colors repeat.
        pixels.fill(0xCC);
    }
}
