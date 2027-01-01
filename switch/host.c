#include "backend.h"
#include <switch.h>
#include <limits.h>
#include <unistd.h>

#if SDL_COMPILEDVERSION == SDL_VERSIONNUM(2,28,5)
// The devkitPro SDL2 backend registers ID 0 but emits finger events on ID 1.
// This SDK exports SDL_AddTouch. Other SDL versions use their own discovery.
extern int SDL_AddTouch(SDL_TouchID, SDL_TouchDeviceType, const char *);
#endif

static char launch_root[PATH_MAX];

void rp_switch_register_touch(void)
{
#if SDL_COMPILEDVERSION == SDL_VERSIONNUM(2,28,5)
    bool registered = false;
    for (int i = 0; i < SDL_GetNumTouchDevices(); ++i)
        if (SDL_GetTouchDevice(i) == 1) registered = true;
    if (!registered && SDL_AddTouch(1, SDL_TOUCH_DEVICE_DIRECT, "Touchscreen") < 0)
        SDL_LogWarn(SDL_LOG_CATEGORY_INPUT, "Cannot register touchscreen: %s", SDL_GetError());
#endif
}

void rp_prepare(void)
{
    if (!getcwd(launch_root, sizeof launch_root)) launch_root[0] = 0;
    rp_switch_register_touch();
    SDL_SetHintWithPriority(SDL_HINT_TOUCH_MOUSE_EVENTS, "1", SDL_HINT_OVERRIDE);
    SDL_StopTextInput();
}

RpDisplay rp_mode(void)
{
    return appletGetOperationMode() == AppletOperationMode_Console ? RP_DOCKED : RP_HANDHELD;
}

void rp_update(RpHost *host)
{
    // SDL pumps appletMainLoop and translates exit requests to SDL_QUIT.
    rp_suspend(host, appletGetFocusState() != AppletFocusState_InFocus);
}

bool rp_controller_connected(int index)
{
    if (index < 0 || index >= 8 || index >= SDL_NumJoysticks()) return false;
    // libnx reports handheld mode and the first paired controller as P1.
    PadState pad;
    if (index == 0) padInitializeDefault(&pad);
    else padInitialize(&pad, (HidNpadIdType)(HidNpadIdType_No1 + index));
    padUpdate(&pad);
    return padIsConnected(&pad);
}

unsigned rp_window_flags(unsigned flags)
{
    // The SDK has one surface. FULLSCREEN_DESKTOP prevents SDL_SetWindowSize
    // from updating it when a handheld moves into or out of the dock.
    return (flags & ~SDL_WINDOW_FULLSCREEN_DESKTOP) | SDL_WINDOW_RESIZABLE;
}

const char *rp_data_root(void)
{
    return launch_root[0] ? launch_root : NULL;
}

Uint32 rp_touch_buttons(void) { return 0; }
void rp_touch(bool enabled) { (void)enabled; }

int rp_pick_file(const char *title, const char *const *patterns, int count,
                 char *out, size_t capacity)
{
    (void)title; (void)patterns; (void)count;
    if (out && capacity) out[0] = 0;
    return -1; // recomp-ui owns the in-app SD browser.
}
