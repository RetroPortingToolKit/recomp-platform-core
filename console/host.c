#include "backend.h"
#include "console_target.h"

static char root[512];
static bool (*slot_connected)(int);

static bool starts_with(const char *s, const char *prefix)
{
    while (*prefix)
        if (*s++ != *prefix++) return false;
    return *s != 0;
}

bool rp_console_bind(const char *path, bool (*connected)(int))
{
    root[0] = 0;
    slot_connected = NULL;
    if (!path || !connected || !(RP_VALID_ROOT(path))) return false;
    size_t n = 0;
    while (path[n]) {
        if (n == sizeof root - 1) return false;
        n++;
    }
    for (size_t i = 0; i <= n; ++i) root[i] = path[i];
    slot_connected = connected;
    return true;
}

void rp_prepare(void) {}
const char *rp_data_root(void) { return root[0] ? root : NULL; }
RpDisplay rp_mode(void) { return RP_CONSOLE_MODE; }
bool rp_controller_connected(int i)
{
    return i >= 0 && i < RP_PORTS && slot_connected && slot_connected(i);
}
void rp_update(RpHost *h)
{
    (void)h;
#ifdef RP_PUMP
    RP_PUMP();
#endif
}
void rp_touch(bool enabled) { (void)enabled; }
uint32_t rp_touch_buttons(void) { return 0; }
unsigned rp_window_flags(unsigned requested) { return requested; }

int rp_pick_file(const char *title, const char *const *patterns, int count,
                 char *out, size_t capacity)
{
    (void)title;
    (void)patterns;
    (void)count;
    if (out && capacity) out[0] = 0;
    return -1; /* Use the launcher's own browser. */
}
