// Tiny AArch64 input and display fixture for QEMU virt, loaded at 0x40080000.
// No firmware, guest OS, interrupt controller, driver stack or virtual GPU.
// Polling consumes one core, so this test cannot measure a desktop's idle CPU.
typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;
typedef unsigned long u64;
#define BE(x) __builtin_bswap32(x)
#define BE64(x) __builtin_bswap64(x)
#define REG(x) (*(volatile u32 *)(u64)(x))
#define UART REG(0x09000000)
#define FWC 0x09020000
#define barrier() __asm__ volatile("dmb sy" ::: "memory")

// fw_cfg 0x19 is the file directory. The descriptor and RAMFB fields use big endian.
static void read_cfg(void *p, unsigned n) {
    u8 *b = p;
    while (n--)
        *b++ = *(volatile u8 *)FWC;
}

static volatile u32 *pixels = (volatile u32 *)0x42000000;
static int screen(void) {
    *(volatile u16 *)(FWC + 8) = 0x1900;
    u32 count;
    read_cfg(&count, 4);
    for (unsigned i = 0; i < BE(count); ++i) {
        struct {
            u32 size;
            u16 id, res;
            char name[56];
        } file;
        read_cfg(&file, sizeof file);
        unsigned k = 0;
        while (k < sizeof "etc/ramfb" && file.name[k] == "etc/ramfb"[k])
            k++;
        if (k != sizeof "etc/ramfb")
            continue;
        // Configure 640 x 480 XRGB8888 via synchronous fw_cfg DMA select + write.
        struct __attribute__((packed)) {
            u64 addr;
            u32 format, flags, w, h, stride;
        } fb = {BE64((u64)pixels), BE(0x34325258), 0, BE(640), BE(480), BE(640 * 4)};
        volatile struct {
            u32 ctl, len;
            u64 addr;
        } dma = {BE((__builtin_bswap16(file.id) << 16) | 24), BE(sizeof fb), BE64((u64)&fb)};
        barrier();
        *(volatile u64 *)(FWC + 16) = BE64((u64)&dma);
        barrier();
        return dma.ctl == 0;
    }
    return 0;
}

// Virtio input event queue. All addresses fit in the low 32 bits of guest RAM.
#define N 32
struct event {
    u16 type, code;
    u32 value;
};
static volatile struct event events[N];
static volatile struct {
    u64 addr;
    u32 len;
    u16 flags, next;
} desc[N];
static volatile struct {
    u16 flags, idx, ring[N];
} avail;
static volatile struct {
    u16 flags, idx;
    struct {
        u32 id, len;
    } ring[N];
} used;
#define V(off) REG(base + (off))

// Encode each ASCII bit as a band that Chromium can read independently of serial.
static void draw(unsigned col, char c) {
    for (int y = 0; y < 28; y++)
        for (int x = 0; x < 12; x++)
            pixels[(y + 4) * 640 + col * 16 + x] = (c & (1 << (y / 4))) ? 0x00ffffff : 0x00305a84;
    UART = c;
}

void start(void) {
    if (!screen()) {
        UART = 'F';
        for (;;) {
        }
    }

    // The launch command fixes the keyboard at virtio-mmio-bus.0.
    const u64 base = 0x0a000000;
    // Reset, acknowledge the device and negotiate VIRTIO_F_VERSION_1.
    V(0x70) = 0;
    V(0x70) = 1;
    V(0x70) = 3;
    V(0x24) = 1;
    V(0x20) = 1;
    V(0x70) = 11;
    // Select event queue 0, attach the split ring and offer writable buffers.
    V(0x30) = 0;
    V(0x38) = N;
    V(0x80) = (u64)&desc;
    V(0x90) = (u64)&avail;
    V(0xa0) = (u64)&used;
    for (int i = 0; i < N; i++) {
        desc[i].addr = (u64)&events[i];
        desc[i].len = sizeof events[i];
        desc[i].flags = 2;
        avail.ring[i] = i;
    }
    avail.idx = N;
    avail.flags = 1;
    barrier();
    V(0x44) = 1;
    V(0x70) = 15;
    V(0x50) = 0;

    draw(0, '>');
    // Linux EV_KEY codes for the lowercase letters used in the smoke test.
    static const char abc[] = "                qwertyuiop    asdfghjkl     zxcvbnm";
    unsigned col = 1;
    u16 next = 0;
    for (;;) {
        if (next == used.idx)
            continue;
        barrier();
        unsigned i = used.ring[next++ % N].id;
        unsigned code = events[i].code;

        if (events[i].type == 1 && events[i].value == 1 && code < sizeof abc - 1)
            draw(col++ % 40, abc[code]);
        avail.ring[avail.idx % N] = i;
        barrier();
        avail.idx++;
        barrier();
        V(0x50) = 0;
    }
}

__asm__(".section .text.boot,\"ax\"\n.global _start\n_start:\nmov x0, #0x41000000\nmov sp,x0\nbl "
        "start\n");
