#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

typedef uint64_t loop(uint64_t, const uint32_t *);
extern loop integer __asm__("mb_integer");
extern loop branch __asm__("mb_branch");
extern loop load __asm__("mb_load");
extern loop fp64 __asm__("mb_fp64");
extern loop neon __asm__("mb_neon");
extern loop end __asm__("mb_end");

static uint64_t now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return (uint64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}

static void measure(const char *name, loop *run, uint64_t n, const uint32_t *data) {
    uint64_t answer = 0;
    for (int i = 0; i < 8; i++) {
        uint64_t t = now();
        uint64_t result = run(n, data);
        uint64_t ns = now() - t;
        if (i && result != answer) abort();
        answer = result;
        printf("MEASURE %s %d %" PRIu64 " %" PRIu64 "\n", name, i, ns, result);
    }
}

static void chain(uint32_t *data, unsigned n) {
    uint32_t state = 42;
    data[0] = 0;
    for (unsigned i = 1; i < n; i++) {
        state = state * 1664525u + 1013904223u;
        unsigned j = ((uint64_t)state * i) >> 32;
        data[i] = data[j];
        data[j] = i;
    }
}

int main(void) {
    uintptr_t begin = (uintptr_t)integer;
    size_t size = (uintptr_t)end - begin;
    if (!size || size > 4096) return 1;
    uint32_t code = 2166136261u;
    for (size_t i = 0; i < size; i++)
        code = (code ^ *(const unsigned char *)(begin + i)) * 16777619u;
    printf("KERNELS %zu %08" PRIx32 "\n", size, code);
    uint32_t *data = malloc(8388608);
    if (!data) return 1;
    measure("integer", integer, 32000000, NULL);
    measure("branch", branch, 8000000, NULL);
    measure("fp64", fp64, 24000000, NULL);
    measure("neon", neon, 32000000, NULL);
    chain(data, 4096);
    measure("load16k", load, 24000000, data);
    chain(data, 2097152);
    measure("load8m", load, 4000000, data);
    free(data);
    return 0;
}
