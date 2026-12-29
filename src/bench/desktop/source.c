// Feed a reproducible document and moving window through the KVM guest's display.
#define _POSIX_C_SOURCE 200809L
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
enum { W = 1280, H = 800 };
static uint32_t document[H * 2][W];
static int64_t ns(clockid_t clock) {
    struct timespec t;
    clock_gettime(clock, &t);
    return t.tv_sec * 1000000000LL + t.tv_nsec;
}
int main(int argc, char **argv) {
    if (argc != 4)
        return 2;
    int fd = open(argv[1], O_RDWR);
    if (fd < 0)
        return 2;
    uint32_t *shared =
        mmap(NULL, 4096 + W * H * 4, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 8 << 20);
    if (shared == MAP_FAILED || shared[4] != 1)
        return 3;
    uint32_t *pixels = shared + 1024;
    _Atomic uint32_t *seq = (void *)shared;
    const int count = atoi(argv[2]), scroll = atoi(argv[3]);
    for (int y = 0; y < 2 * H; y++)
        for (int x = 0; x < W; x++) {
            int row = y / 22, col = x / 9;
            int ink = (x > 52 && col < 46 + row * 37 % 90 && x % 9 < 7 && y % 22 < 14 &&
                       (row + col) % 6 && (x * 3 + y * 5 + row * col) % 11 < 6);
            document[y][x] = row % 13 == 0 ? 0x3173c5 : ink ? 0x181e23 : 0xf4f6fa;
        }
    int64_t start = ns(CLOCK_MONOTONIC);
    uint32_t base = seq[0];
    for (int i = 0; i < count; i++) {
        int64_t tick = start + i * 1000000000LL / 60;
        struct timespec t = {tick / 1000000000, tick % 1000000000};
        clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &t, NULL);
        while (seq[0] != seq[1]) {
            if (ns(CLOCK_MONOTONIC) - tick > 1000000000LL)
                return 4;
        }
        memcpy(pixels, document[scroll ? i * 6 % H : 0], W * H * 4);
        memset(pixels + 64 * W, 0, 40 * W * 4);
        int left = i * 7 % (W - 192);
        for (int y = 300; y < 460; y++)
            for (int x = left; x < left + 192; x++)
                pixels[y * W + x] = 0xdb4845;
        uint64_t frame = base + i + 1;
        uint64_t marker = frame << 24 | ((ns(CLOCK_REALTIME) / 1000000) & 0xffffff);
        for (int b = 0; b < 40; b++)
            for (int y = 0; y < 24; y++)
                memset(pixels + ((b / 20) * 24 + y) * W + (b % 20) * 24,
                       (marker >> b) & 1 ? 255 : 0, 24 * 4);
        seq[0] = (uint32_t)frame;
    }
    fprintf(stderr, "sent %d in %.3f s\n", count, (ns(CLOCK_MONOTONIC) - start) / 1e9);
    return 0;
}
