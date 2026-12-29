// An independent host producer to measure streaming without the VGA refresh limit.
#include <SDL.h>
#include <fcntl.h>
#include <stdint.h>
#include <sys/mman.h>
#include <unistd.h>
enum { W = 1280, H = 800 };
int main(void) {
    int fd = open("mem", O_RDWR);
    if (fd < 0)
        return 2;
    uint32_t *shared =
        mmap(NULL, 4096 + W * H * 4, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 8 << 20);
    if (shared == MAP_FAILED || SDL_Init(SDL_INIT_VIDEO))
        return 3;
    SDL_Window *win = SDL_CreateWindow("Test", 0, 0, W, H, SDL_WINDOW_BORDERLESS);
    if (!win)
        return 4;
    SDL_Renderer *renderer = SDL_CreateRenderer(win, -1, SDL_RENDERER_SOFTWARE);
    if (!renderer) {
        SDL_Log("renderer: %s", SDL_GetError());
        return 5;
    }
    SDL_Texture *t =
        SDL_CreateTexture(renderer, SDL_PIXELFORMAT_RGB888, SDL_TEXTUREACCESS_STREAMING, W, H);
    if (!t)
        return 6;
    SDL_ShowCursor(0);
    _Atomic uint32_t *seq = (void *)shared;
    seq[4] = 1;
    for (;;) {
        SDL_Event e;
        int dirty = 0;
        while (SDL_PollEvent(&e)) {
            if (e.type == SDL_QUIT)
                return 0;
            if (e.type == SDL_KEYDOWN && e.key.keysym.sym == SDLK_w) {
                SDL_memset(shared + 1024 + 64 * W, ++seq[2] % 2 ? 255 : 0, 40 * W * 4);
                dirty = 1;
            }
        }
        uint32_t next = seq[0];
        if (dirty || next != seq[1]) {
            SDL_UpdateTexture(t, NULL, shared + 1024, W * 4);
            SDL_RenderCopy(renderer, t, NULL, NULL);
            SDL_RenderPresent(renderer);
            seq[1] = next;
        } else
            SDL_Delay(2);
    }
}
