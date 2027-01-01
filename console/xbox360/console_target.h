#pragma once
#define RP_CONSOLE_MODE RP_DOCKED
#define RP_PORTS 4
#define RP_VALID_ROOT(path) (starts_with(path, "uda:/") || \
    starts_with(path, "uda0:/") || \
    starts_with(path, "sda:/") || \
    starts_with(path, "sda0:/"))
extern void usb_do_poll(void);
#define RP_PUMP usb_do_poll
