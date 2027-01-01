#pragma once
#define RP_CONSOLE_MODE RP_HANDHELD
#define RP_PORTS 1
#define RP_VALID_ROOT(path) (starts_with(path, "ms0:/") || \
    starts_with(path, "ef0:/"))
