#pragma once
#define RP_CONSOLE_MODE RP_HANDHELD
#define RP_PORTS 1
#define RP_VALID_ROOT(path) (starts_with(path, "ux0:data/") || \
    starts_with(path, "ux0:/data/") || \
    starts_with(path, "uma0:/data/") || \
    starts_with(path, "uma0:data/"))
