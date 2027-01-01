#pragma once
#define RP_CONSOLE_MODE RP_DOCKED
#define RP_PORTS 7
#define RP_VALID_ROOT(path) (starts_with(path, "/dev_hdd0/game/") || \
    starts_with(path, "/dev_hdd0/tmp/") || \
    (starts_with(path, "/dev_usb00") && path[10] >= '0' && path[10] <= '7' && path[11] == '/' && path[12]))
extern int sysUtilCheckCallback(void);
#define RP_PUMP sysUtilCheckCallback
