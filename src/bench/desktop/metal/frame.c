// Host-only test of Reims' QEMU display API, pinned to the 80d9283 wire layout.
// Build and measurements in docs/measurements/metal-2026-12-29.md.
#define _POSIX_C_SOURCE 200809L
#include <inttypes.h>
#include <pixman.h>
#include <reims_vgpu.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define REQUIRE(x) do { if (!(x)) { \
    fprintf(stderr, "line %d failed: %s\n", __LINE__, #x); exit(1); \
} } while (0)

enum { W = 1920, H = 1080, NPIX = W * H, LEN = NPIX * 4 };

static void check(RvgStatus status) {
    if (status != RVG_OK) {
        fprintf(stderr, "Reims: %s\n", rvg_status_message(status));
        exit(1);
    }
}

static uint64_t ns(void) {
    struct timespec ts;
    REQUIRE(clock_gettime(CLOCK_MONOTONIC, &ts) == 0);
    return ts.tv_sec * 1000000000ull + ts.tv_nsec;
}

static uint32_t color(unsigned frame, unsigned pixel) {
    return 0xff000000u | ((frame * 0x1030bu + pixel * 0x187u) & 0xffffffu);
}

static uint32_t *set_scanout(RvgGraphicsDevice *device) {
    enum { STATUS = 0x10, READY = 1, HEADER = 256, REPLY = 0x10000 };
    uint64_t size = 0;
    uint8_t *region = rvg_graphics_device_region(device, &size);
    REQUIRE(region && size >= LEN + RVG_GRAPHICS_ALLOCATIONS_OFFSET);

    // One little-endian SetScanout for display 0, sequence 1. Publish the
    // producer offset only after the entire command is in the control ring.
    uint32_t cmd[] = {2, 40, 1, 0, 0, W, H, 4 * W, RVG_GRAPHICS_ALLOCATIONS_OFFSET, 0};
    rvg_graphics_device_mmio_write_taking(device, STATUS, READY);
    memcpy(region + HEADER, cmd, sizeof cmd);
    atomic_store((_Atomic uint64_t *)region, sizeof cmd);
    rvg_graphics_device_mmio_write_taking(device, RVG_GRAPHICS_REG_DOORBELL,
                                          RVG_GRAPHICS_DOORBELL_CONTROL);
    uint32_t answer[6];
    uint8_t *reply = region + REPLY;
    uint64_t deadline = ns() + 1000000000;
    while (atomic_load((_Atomic uint64_t *)reply) < sizeof answer) {
        REQUIRE(ns() < deadline);
        nanosleep(&(struct timespec){0, 1000000}, NULL);
    }
    memcpy(answer, reply + HEADER, sizeof answer);
    REQUIRE(answer[0] == 0x100 && answer[1] == sizeof answer);
    REQUIRE(answer[2] == 1 && answer[3] == 0 && answer[4] == 0);
    return (uint32_t *)(region + RVG_GRAPHICS_ALLOCATIONS_OFFSET);
}

int main(int argc, char **argv) {
    if (argc != 2 || (strcmp(argv[1], "arm") && strcmp(argv[1], "intel"))) {
        fprintf(stderr, "usage: %s arm|intel\n", argv[0]);
        return 2;
    }
    RvgGraphicsDeviceConfig cfg = {
        .struct_size = sizeof cfg,
        .guest_arch = strcmp(argv[1], "intel") ? RVG_GUEST_ARCH_ARM64 : RVG_GUEST_ARCH_X86_64,
        .headless_mode_width = W, .headless_mode_height = H
    };
    RvgGraphicsDevice *device = NULL;
    check(rvg_graphics_device_create(&cfg, &device));

    // A second request with the same count on an idle black display is free.
    uint64_t count = 0;
    uint8_t *data = NULL, *slots[2] = {NULL, NULL}, *prior = NULL;
    uint32_t w = 0, h = 0;
    RvgDisplayFrame *frame = NULL, *held = NULL;
    check(rvg_graphics_device_display_frame_at(device, 0, &count, &frame, &data, &w, &h));
    REQUIRE(frame && w == W && h == H && data && count);
    rvg_display_frame_release(frame);
    frame = NULL;
    check(rvg_graphics_device_display_frame_at(device, 0, &count, &frame, &data, &w, &h));
    REQUIRE(!frame && !data && !w && !h);

    uint32_t *scanout = set_scanout(device);
    puts("frame,frame_ns,pixman_copy_ns,pixels,held_pixels");
    for (unsigned n = 0; n < 36; n++) {
        for (unsigned i = 0; i < NPIX; i++) scanout[i] = color(n, i);
        uint64_t before = ns(), last = count;
        check(rvg_graphics_device_display_frame_at(device, 0, &count, &frame, &data, &w, &h));
        uint64_t frame_ns = ns() - before;
        REQUIRE(frame && w == W && h == H && data && count > last && data != prior);
        if (n >= 2) REQUIRE(slots[n % 2] == data);
        slots[n % 2] = data;

        // The regular QEMU surface wraps the frame. QMP screendump separately
        // allocates a snapshot and copies the pixels under QEMU's global lock.
        pixman_image_t *surface = pixman_image_create_bits(PIXMAN_x8r8g8b8, W, H,
                                                           (uint32_t *)data, W * 4);
        REQUIRE(surface && pixman_image_get_data(surface) == (uint32_t *)data);
        before = ns();
        pixman_image_t *image = pixman_image_create_bits(PIXMAN_x8r8g8b8, W, H, NULL, 0);
        REQUIRE(image);
        pixman_image_composite(PIXMAN_OP_SRC, surface, NULL, image, 0, 0, 0, 0, 0, 0, W, H);
        uint64_t copy_ns = ns() - before;

        REQUIRE(memcmp(scanout, data, LEN) == 0);
        REQUIRE(memcmp(scanout, pixman_image_get_data(image), LEN) == 0);
        if (prior) {
            for (unsigned i = 0; i < NPIX; i++) REQUIRE(((uint32_t *)prior)[i] == color(n - 1, i));
        }
        printf("%u,%" PRIu64 ",%" PRIu64 ",%d,%d\n", n, frame_ns, copy_ns, NPIX, n ? NPIX : 0);
        pixman_image_unref(image);
        pixman_image_unref(surface);
        rvg_display_frame_release(held);
        prior = data;
        held = frame;
    }
    rvg_display_frame_release(held);
    rvg_graphics_device_release(device);
    REQUIRE(rvg_quiesce_for_exit(5000));
}
