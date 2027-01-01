#pragma once
#include <io/pad.h>
#include <sysutil/sysutil.h>
#include "recomp_platform.h"

static inline bool rp_ps3_connected(int index)
{
    padInfo2 info;
    return index >= 0 && index < MAX_PORT_NUM && ioPadGetInfo2(&info) == 0
        && (info.port_status[index] & 1u);
}

static inline void rp_ps3_event(u64 event, u64 param, void *user)
{
    (void)param;
    RpHost *host = (RpHost *)user;
    switch (event) {
    case SYSUTIL_EXIT_GAME: rp_console_exit(host); break;
    case SYSUTIL_MENU_OPEN: rp_console_focus(host, false); break;
    case SYSUTIL_MENU_CLOSE: rp_console_focus(host, true); break;
    }
}
