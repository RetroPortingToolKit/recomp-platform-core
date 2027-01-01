#include "backend.h"

void rp_init(RpHost *h, RpCallbacks callbacks)
{
    rp_prepare();
    *h = (RpHost){ .callbacks = callbacks, .mode = rp_mode() };
    rp_touch(false);
    if (callbacks.display) callbacks.display(callbacks.user, h->mode);
}

void rp_gameplay(RpHost *h, bool active)
{
    if (h->stopping || h->gameplay == active) return;
    h->gameplay = active;
    rp_touch(active && !h->suspended);
}

void rp_suspend(RpHost *h, bool suspended)
{
    if (h->stopping || h->suspended == suspended) return;
    h->suspended = suspended;
    rp_touch(h->gameplay && !suspended);
    if (h->callbacks.suspend)
        h->callbacks.suspend(h->callbacks.user, suspended);
}

void rp_stop(RpHost *h)
{
    if (h->stopping) return;
    h->stopping = true;
    rp_touch(false);
    if (h->callbacks.quit) h->callbacks.quit(h->callbacks.user);
}

#ifdef RECOMP_NATIVE_CONSOLE
void rp_console_focus(RpHost *h, bool active) { rp_suspend(h, !active); }
void rp_console_exit(RpHost *h) { rp_stop(h); }
#else
void rp_event(RpHost *h, const SDL_Event *event)
{
    switch (event->type) {
    case SDL_APP_WILLENTERBACKGROUND:
    case SDL_APP_DIDENTERBACKGROUND: rp_suspend(h, true); break;
    case SDL_APP_DIDENTERFOREGROUND: rp_suspend(h, false); break;
    case SDL_APP_TERMINATING:
    case SDL_QUIT: rp_stop(h); break;
    }
}

#endif

bool rp_poll(RpHost *h)
{
    if (!h->stopping) rp_update(h);
    if (h->stopping) return false;
    RpDisplay mode = rp_mode();
    if (mode != h->mode) {
        h->mode = mode;
        if (h->callbacks.display) h->callbacks.display(h->callbacks.user, mode);
    }
    return true;
}
