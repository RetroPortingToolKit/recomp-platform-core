#pragma once
#define RP_CONSOLE_MODE RP_DOCKED
#define RP_PORTS 4
#define RP_VALID_ROOT(path) (starts_with(path, "E:\\") || \
    starts_with(path, "F:\\") || \
    starts_with(path, "G:\\"))
