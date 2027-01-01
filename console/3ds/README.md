# Nintendo 3DS platform core

Experimental deployment target. Build the platform library independently of a game.
Use an optimized SDK configuration with `-DRECOMP_CONSOLE=3ds -DCMAKE_BUILD_TYPE=Release`.
The parent engine adds this repository as a subdirectory and links `recomp::platform`.
Call `recomp_3ds_package` in the directory defining the finished executable.

Select devkitPro cmake/3DS.cmake. Call `recomp_3ds_package(runner "Title" "Author")`
with optional ROMFS directory. Use the upper screen at 400 by 240. Call
`rp_poll` on the main thread after SDL events. SDL pumps APT and sends SDL_QUIT. With a native event loop call
`aptMainLoop()` once per frame and forward false to `rp_console_exit`.

Before `rp_init`, create a writable directory per title under `sdmc:/`.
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
