# PS3 platform core

Experimental deployment target. Build the platform library independently of a game.
Use an optimized SDK configuration with `-DRECOMP_CONSOLE=ps3 -DCMAKE_BUILD_TYPE=Release`.
The parent engine adds this repository as a subdirectory and links `recomp::platform`.
Call `recomp_ps3_package` in the directory defining the finished executable.

Use the included toolchain.cmake with PSL1GHT and PS3DEV set.
Use `recomp_ps3_package(runner)` for a homebrew SELF. Initialize pads first.
Include ps3_events.h and register rp_ps3_event with sysUtilRegisterCallback
using an available slot and the host pointer. Check the return code and
unregister before destroying the host. rp_poll pumps the callbacks. Pass
rp_ps3_connected to rp_console_bind. The runner must support big-endian
data access.

Before `rp_init`, create a writable directory per title under `/dev_hdd0/game/`, `/dev_hdd0/tmp/`, `/dev_usb000/ through /dev_usb007/`.
Call `rp_console_bind(directory, connected)` and handle false before continuing.
Use trusted SDK paths. This function copies the path and checks the device prefix
and length. The engine checks write access and owns transactional saves.
The controller callback must report the current state without reading input twice.
The host reports `RP_DOCKED` and accepts indices 0 through 6.

On the game thread forward focus and quit requests to `rp_console_focus` and
`rp_console_exit`. Call `rp_poll` even in menus and while suspended. Flush saves
and shut down when it returns false. With SDL2 include `recomp_console_sdl.h`,
use `rp_sdl_connected` and forward each event to `rp_event`. Native applications
can omit SDL. Use the launcher's in-app browser for original images. Rendering,
audio, touch mapping, startup and compiled game code belong to the engine.
This branch provides no game, firmware or SDK.
