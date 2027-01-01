# PSP platform core

Experimental deployment target. Build the platform library independently of a game.
Use an optimized SDK configuration with `-DRECOMP_CONSOLE=psp -DCMAKE_BUILD_TYPE=Release`.
The parent engine adds this repository as a subdirectory and links `recomp::platform`.
Call `recomp_psp_package` in the directory defining the finished executable.

Use PSPSDK with psp-cmake. Call `recomp_psp_package(runner "Game title")`
for EBOOT.PBP. Optional PSPSDK icon and metadata arguments follow the title.
The executable owns PSP_MODULE_INFO and the exit callback. Queue callback
requests for the main loop. Use a 480 by 272 framebuffer.

Before `rp_init`, create a writable directory per title under `ms0:/`, `ef0:/`.
Call `rp_console_bind(directory, connected)` and handle false before continuing.
Use trusted SDK paths. This function copies the path and checks the device prefix
and length. The engine checks write access and owns transactional saves.
The controller callback must report the current state without reading input twice.
The host reports `RP_HANDHELD` and accepts indices 0 through 0.

On the game thread forward focus and quit requests to `rp_console_focus` and
`rp_console_exit`. Call `rp_poll` even in menus and while suspended. Flush saves
and shut down when it returns false. With SDL2 include `recomp_console_sdl.h`,
use `rp_sdl_connected` and forward each event to `rp_event`. Native applications
can omit SDL. Use the launcher's in-app browser for original images. Rendering,
audio, touch mapping, startup and compiled game code belong to the engine.
This branch provides no game, firmware or SDK.
