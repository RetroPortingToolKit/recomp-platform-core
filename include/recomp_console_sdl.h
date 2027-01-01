#pragma once
#include <SDL.h>
#include "recomp_platform.h"

static inline bool rp_sdl_connected(int index)
{
    return index >= 0 && index < SDL_NumJoysticks();
}

static inline void rp_event(RpHost *host, const SDL_Event *event)
{
    switch (event->type) {
    case SDL_APP_WILLENTERBACKGROUND:
    case SDL_APP_DIDENTERBACKGROUND: rp_console_focus(host, false); break;
    case SDL_APP_DIDENTERFOREGROUND: rp_console_focus(host, true); break;
    case SDL_APP_TERMINATING:
    case SDL_QUIT: rp_console_exit(host); break;
    }
}
