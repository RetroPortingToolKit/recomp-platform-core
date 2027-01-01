#ifndef RECOMP_PLATFORM_H
#define RECOMP_PLATFORM_H
#include <stddef.h>
#include <stdbool.h>
#ifdef RECOMP_NATIVE_CONSOLE
#include <stdint.h>
#else
#include <SDL.h>
#endif

#ifdef __cplusplus
extern "C" {
#endif

/* One instance per launcher/game session. Call on the SDL thread. Engine
 * pause, save formats and simulation clocks remain owned by the engine. */
typedef enum RpDisplay { RP_MOBILE, RP_HANDHELD, RP_DOCKED } RpDisplay;
typedef struct RpCallbacks {
    void *user;
    void (*suspend)(void *user, bool suspended);
    void (*display)(void *user, RpDisplay mode);
    void (*quit)(void *user);
    void (*quick_slot)(void *user, bool save);
} RpCallbacks;

typedef struct RpHost {
    RpCallbacks callbacks;
    RpDisplay mode;
    bool suspended, gameplay, stopping;
} RpHost;

/* After SDL init, before opening the launcher. Call rp_poll once per
 * iteration, including in menus. Feed rp_event every SDL event without
 * consuming it. Stop using the host after false from rp_poll. */
void rp_init(RpHost *host, RpCallbacks callbacks);
#ifdef RECOMP_NATIVE_CONSOLE
/* Before rp_init, supply an existing writable per-title directory and
 * a non-consuming view of the launcher's current controller slots. */
bool rp_console_bind(const char *directory, bool (*connected)(int));
void rp_console_focus(RpHost *host, bool active);
void rp_console_exit(RpHost *host);
#else
void rp_event(RpHost *host, const SDL_Event *event);
#endif
bool rp_poll(RpHost *host);
void rp_gameplay(RpHost *host, bool active);

/* Matches recomp-ui's LauncherAndroidOpenFile. +1 selected, 0 cancelled,
 * -1 unavailable (use the in-app browser). Never opens a desktop dialog. */
int rp_pick_file(const char *title, const char *const *patterns, int count,
                 char *out, size_t capacity);
/* Sample the optional touch mask on the game thread. Physical input and
 * SDL-key controls continue through the engine's normal input mapper. */
#ifdef RECOMP_NATIVE_CONSOLE
uint32_t rp_touch_buttons(void);
#else
Uint32 rp_touch_buttons(void);
#endif
bool rp_controller_connected(int device_index);
unsigned rp_window_flags(unsigned requested);
const char *rp_data_root(void);

#ifdef __cplusplus
}
#endif
#endif
