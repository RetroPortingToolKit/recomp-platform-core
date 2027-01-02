# Recomp platform cores

One SDL2 host interface with two independently compiled targets, `recomp-android-core`
and `recomp-switch-core`. The engine links `recomp::platform` and keeps its normal
recomp-ui launcher, native renderer, audio, game loop, image validation, saves,
mods and diagnostics. Neither library needs a game image to compile.

## Engine integration

On Android add the engine's SDL2 dependency first. On Switch use devkitPro's
NintendoSwitch toolchain and SDL2 port.

```cmake
if(ANDROID OR NINTENDO_SWITCH)
    add_subdirectory(external/recomp-platform-core)
    target_link_libraries(runner PRIVATE recomp::platform)
endif()
if(NINTENDO_SWITCH)
    recomp_switch_nro(runner "${GAME_TITLE}" "${GAME_AUTHOR}" "${GAME_VERSION}")
endif()
```

1. Call `rp_init` on the SDL thread after video and controller initialization.
   Keep host suspension separate from the player's pause state. The display
   callback receives the initial mode and subsequent dock changes. Use
   `rp_window_flags` for the window. On Switch start at 1280 by 720 handheld
   or 1920 by 1080 docked. Let SDL handle later resize events.
2. Check `rp_data_root()` for null before using it. The Switch backend captures
   the launch directory, so initialize before changing directories. Keep
   transactional writes in the engine's persistence path.
3. Register `launcher_set_android_open_file_picker(rp_pick_file)` before opening
   recomp-ui on Android. Validate the selected private copy through the normal
   game or donor loader. The Switch backend returns -1 to request an in-app
   browser. The launcher must provide that browser.
4. Forward each SDL event to `rp_event`. Call `rp_poll` after pumping events
   once per iteration, including in menus and while paused. Exit normally when
   it returns false. The engine owns final save flush and shutdown.
5. Set `rp_gameplay` true only while gameplay owns input. Clear it for menus.
   Filter SDL device indices with `rp_controller_connected` before assigning
   players. Keep physical controllers and keys on the normal input mapper.

## Android

Use the NDK, API 24 or newer, and the same SDL2 source for Java and native
code. The activity loads c++_shared, SDL2 and the engine shared library in
order. The engine exports SDL_main, starts its existing native launcher and
includes precompiled game code. Prepare host tools and generated sources on
the developer machine before running Gradle.

An existing Android application module can set `ext.recompApp` and apply
`android/application.gradle`. Set `platformRoot` to this checkout and
`nativeBuildRoot` to the engine's native build directory. For the standalone
project generate a JSON descriptor in the build tree and run Gradle 8.11.1
with JDK 17.

```sh
gradle -p "$PLATFORM_ROOT/android" --project-cache-dir "$BUILD/project-cache" \
  -PrecompAppFile="$BUILD/app.json" -PrecompOutput="$BUILD" assembleRelease
```

| Field | Purpose |
| --- | --- |
| namespace, applicationId | Java namespace and player package identity |
| title, versionName, versionCode | Display name, version string and positive integer version |
| target, cmake, sdlRoot | Native library base name, absolute CMakeLists.txt and SDL2 checkout paths |
| arguments, abis | Optional arrays of CMake arguments and ABIs, default arm64-v8a |
| assets, pad | Optional absolute paths to staged redistributable assets and control layout |
| activity, manifest | Optional custom activity class and manifest path |
| icon, orientation | Optional resource reference and Android orientation |

Custom manifests should retain the application metadata from
`android/AndroidManifest.xml` or override `getLibraries` and `padAsset`.
To sign, supply `-PrecompSigningProperties` with an absolute path to a
private properties file containing storeFile, storePassword, keyAlias and
keyPassword. Otherwise assembly is unsigned. Keep engine release checks
and the existing signing identity.

The optional pad uses fractions of the safe area for positions. Width and
height are multiples of a button. Give each button exactly one action.
Keys go through SDL. Read combined masks via `rp_touch_buttons()`. An
Android menu can call `nativeSlot(save)` for engines with a quick-slot callback.

```json
[
  {"label":"A", "key":"KEYCODE_Z", "x":0.88, "y":0.8},
  {"label":"B", "mask":1, "x":0.76, "y":0.8},
  {"label":"Menu", "menu":true, "x":0.08, "y":0.1, "width":1.4},
  {"label":"Pad", "toggle":true, "x":0.92, "y":0.1}
]
```

## Switch homebrew

Build the engine executable with devkitA64, libnx and SDL2.
`recomp_switch_nro` creates the NACP and NRO through the SDK. Optional
`ICON` and `ROMFS` arguments pass through to `nx_create_nro`.
The engine supplies graphics initialization, a Switch-capable file browser
and its platform-compatible save and execution paths.

For an SDL2/OpenGL recomp-ui launcher linked to `recomp::platform`, call
`recomp_switch_launcher_touch(target "${RECOMP_UI_ROOT}")` after adding the
UI sources. The adapter registers the handheld screen during menu startup,
maps one finger to taps and drags, and ignores duplicate SDL touch clicks.
It leaves gameplay input to the engine.

Stage the NRO and declared runtime directories into a fresh output folder
with Python 3.9 or newer. The tool validates NRO metadata and writes
`switch/<executable name>/`. Keep ROMs, saves, settings and private data out
of the supplied runtime directories.

```sh
python switch/stage.py --nro "$BUILD/runner.nro" --assets "$BUILD/assets" \
  --licenses "$BUILD/licenses" --output "$BUILD/sd"
```

## Sources and license

Android document import and SDL key controls derive from
[segagenesisrecomp](https://github.com/RetroPortingToolKit/segagenesisrecomp/tree/82fd9fae6ff0acd33cc60859b5962d83f40a56c2/platform/android).
The touch and command paths follow the
[SNES host](https://github.com/RetroPortingToolKit/snesrecomp/blob/6cbcf4ee7306ea3e97d1db6b15f6c92872c008d8/runner/src/desktop/android_host.c)
and [F-Zero touch layout](https://github.com/mstan/FZeroSNESRecomp/tree/1857065052347e2a2f196c73864d8384ceb9e6e1/android).
See [LICENSE](LICENSE) for the PolyForm Noncommercial terms. Keep engine
and dependency notices in each distribution.

## Desktop packaging

Run the packager on the target OS after the engine has built its optimized
executables. Engines own title metadata, writable paths, mod layouts and
which files and notices ship. The packagers require Python 3.10 or newer.

### Every package is checked

`write_zip`, `write_mapped_zip`, `write_entries`, `write_tar_gz`, the AppImage
writers and New-VerifiedReleaseArchive refuse a package that would not start
on a player's computer. `recomp_closure.py` reads each Windows and Linux x86
or Arm program and library by content, on any host. Each library it loads at
start must be in the package where the system's loader looks, or in
windows/RuntimePolicy.json or linux/RuntimePolicy.json. Libraries of the build
computer never count. Each list names its source: the Linux one holds only what
glibc or the default install of Ubuntu 22.04 desktop has, and it is the one list
for all engines. Linux files must also start on the declared oldest
system (glibc 2.35). Console files and packages without programs pass.

* `python3 recomp_closure.py STAGE` checks a folder. An engine with a writer
  of its own calls `recomp_closure.check_package(entries)` or `check_folder`.
* For a library that the player has to install, pass
  `player_supplied={"name.dll": "why"}` (`--player-supplied NAME=WHY`) and say
  so in the package's README. `linux_floor={"GLIBC": "2.31"}`
  (`--linux-floor GLIBC=2.31`) declares another oldest system.
* For a library of the package that the program itself opens before the
  plugins that need it, pass `opened_first=["title/core/core.dll"]`
  (`--opened-first PATH`).
* The check cannot see delay-loaded libraries and libraries a program opens by
  name. Engines add those themselves. AppRun and other start scripts
  should write `LD_LIBRARY_PATH="$HERE/usr/lib..."` so the folder can be read.

Run `python -m unittest discover tests` after a change.

### Linux x86-64

Build releases in the Ubuntu 22.04 image, so that they start on glibc 2.35.
`linux/release.Dockerfile` defines it with GCC 12, CMake, Python, SDL2 and
SDL3. `linux/release_container.py` runs the engine's or game's own build
command in it, on Windows or Linux with Docker:

```sh
python linux/release_container.py --source "$game" --work "$out" --settings settings.json \
  --input "$rom" -- bash tools/build-linux.sh --rom "/input/$(basename "$rom")" --out /work/out
```

The settings file holds the image's build arguments that an engine needs to
change, such as `{"EXTRA_PACKAGES": "libgtk-3-dev", "RUST": "1.97.1"}` or
another SDL version with its SHA-256. SDL is in `/opt/sdl`; ask for it with
`-DCMAKE_PREFIX_PATH=/opt/sdl`. Link `libGL.so.1`, not `libOpenGL.so.0`.

Use the optional deploy step to populate an AppDir from ELF executables.
Engines with an existing library closure can supply a complete AppDir directly.
Provide an executable AppRun, icon and desktop entry before packing.

```sh
python3 linux/appimage.py --cache "$build/tools" deploy --appdir "$appdir" --executable "$game"
python3 linux/appimage.py --cache "$build/tools" pack --no-appstream "$appdir" "$out"
```

Use a new output path. The default runtime comes from the pinned packer,
with tool-specific update and signature metadata cleared. Pass
`--runtime FILE URL SHA256` to use a separately pinned runtime with its own
notices. Keep the cache outside the AppDir.

### macOS

* Use `macos/package_app.py --binary FILE --app NAME.app --identifier ID --version VERSION`
  for an app. Add `--launcher FILE`, repeated `--resource PATH` or `--dmg PATH`
  as needed. Requires dylibbundler and Apple's signing tools. Signing is ad hoc.
* For a CMake-built app run `cmake -DRECOMP_APP_BUNDLE=PATH -DRECOMP_ADHOC_SIGN=ON -P macos/fixup_bundle.cmake`.
  Pass additional runtime libraries as a pipe-separated RECOMP_RUNTIME_LIBRARIES list.
* For a portable directory use `macos/bundle_runtime.py STAGE --executable NAME --build DIR --notices DIR`.
  Use `--skip NAME` for each independently signed helper.

The AppImage runtime extraction and portable macOS library handling originate
in RetroPortingToolKit/snesrecomp. The CMake bundle step comes from
RetroPortingToolKit/segagenesisrecomp. See LICENSE for the shared terms.

## Host toolchains and Windows packaging

Add this checkout to the build script's Python module search path. The
engine chooses the compiler family, SDK, build flags and runtime policy.
All helpers run on the developer host.

* `recomp_toolchain.cmake_compilers()` locates GCC and G++ on PATH.
  Pass cc and cxx to select other names, or None to omit a language.
  An explicit bin_dir takes exact filenames and never falls back to PATH.
  Pass build to preserve equivalent compiler paths in an existing CMake
  cache. optional_tools adds Ninja and ccache only when available.
* `recomp_windows.stage_runtime(stage, search_dirs)` stages and verifies
  PE dependencies on Windows via PowerShell. PowerShell callers can
  invoke windows/stage_runtime_dlls.ps1 or source RuntimeDllClosure.ps1.
* `recomp_windows.windows_closure(stage, cache, runtime_dirs)` uses CMake
  and objdump, including when cross-building. windows/StageRuntime.cmake
  also works in a CMake post-build command with RECOMP_RUNTIME_EXE,
  RECOMP_RUNTIME_OBJDUMP and RECOMP_RUNTIME_BIN.
* `recomp_windows.stage_sdk_dlls(stage, bin_dir, seeds)` follows imports
  available in a selected MinGW bin directory. Engines using this narrower
  strategy must stage other libraries themselves.
* `recomp_archive.write_zip(stage, output, prefix="", hashes=None)` packages
  files in sorted order unless given an explicit order or a digest map.
  ZIP and tar.gz writers stream files, read back every member and check
  its SHA-256 before publishing. Exclusive creation is the default.
  Set `exclusive=False` to replace an older output only after verification.

Use `stage_payload(stage, version=version, sources=pins, notices=required)`
for a finished player directory or `payload(entries, ...)` for mapped inputs.
Pass the result to `write_entries(output, data)` or `write_tar_gz(output, data)`.
`data.manifest()` provides relative paths, digests, required notices and
source identities for a private receipt. Engines validate revisions, select
redistributable files and notices, sign native products and choose editions.
No receipt or build tool is added to the player package automatically.

Choose `DEVELOPER_LEVEL` (1) for quick iterations. The release default is
6 for both formats. Explicit levels remain supported. Files retain their
timestamps unless given a fixed Unix `epoch` (1980 or later for ZIP).
Use stable input order for reproducibility. ZIP preserves executable bits
in fixed-time mode and supports ZIP64 and custom metadata. For tar.gz,
`directories=stage` includes directory entries before files, including
empty folders. The gzip header omits the output filename. Fixed-time tar
also clears owner identity. For portable tar files, `normalize_modes=True`
selects 0755 for directories and owner-executable files, 0644 otherwise.
`executable_mask=0o111` recognizes any executable bit. Use `gzip_epoch=0`
for a fixed gzip header independent of member times. A `preamble` of bytes
is checked before reading an embedded gzip stream. For tar only, pass
`preserve_links=True` to `stage_payload` to retain internal relative links
and verify the link text. Keep signed bundles in their native packager.

Compiler cache handling and CMake dependency staging originate in
segagenesisrecomp. Native PE staging comes from snesrecomp, and SDK
dependency discovery comes from gbarecomp. All three use the same license.

For an existing child environment, use `recomp_toolchain.prepend_path(env, *directories)`.
PowerShell builds can source windows/Toolchain.ps1 for Find-RecompMinGW
and Get-RecompCompilerArgs. Source windows/Archive.ps1 for verified
replacement of an existing release ZIP via New-VerifiedReleaseArchive.
These PowerShell functions derive from nesrecomp.

Use `write_entries(output, entries)` for an ordered mapping or stream of
(archive name, file path or bytes) pairs. A custom info_factory receives
the archive name and source. `write_mapped_zip(output, files, extras)`
writes mapped files followed by generated text or bytes.

Linux deploy accepts repeated --library paths alongside or in place of
--executable. Pass --processors N to pack to bound SquashFS parallelism.
For a pre-staged Mac app use --sign-existing --app PATH with optional --dmg.

## Build dependencies

Run `git submodule update --init --recursive` after changing the platform pin.
Compiler selection now lives in the pinned [toolchain core](https://github.com/RetroPortingToolKit/recomp-toolchain-core).
The existing Python and PowerShell imports forward to that checkout.
Archive-only builds do not need a local compiler.

* Include windows/Runtime.cmake and call `recomp_copy_runtime_files(target files...)`
  with declared DLL paths or CMake generator expressions. For a custom destination use
  `recomp_runtime_copy_command(out_var destination files...)` in a VERBATIM custom command.
* In recomp_windows, stage_runtime_files accepts a basename-to-path mapping.
  stage_sdk_imports stages SDK-first dependencies beside each input executable.
  redistributable_files resolves MSVC x64 dependencies through LLVM and the installed CRT.
* Pass -IncludeEmptyDirectories to New-VerifiedReleaseArchive to retain empty folders.
* linux.appimage.build_squashfs supports a pinned loader and fixed-time zstd packaging.
  macos.package_app.bundle_info is shared by engines which stage their own app directories.
  With --sign-existing, --binary signs a nested executable first. Use --shallow only
  for layouts which require top-level signing and non-strict deep verification.

SDK staging and deterministic SquashFS packaging derive from pspllr, MSVC
redistributable selection from ps2llr and shallow signing from psxrecomp.

For explicit runtime search order, stage_import_closure accepts directories plus
either an engine DLL allowlist or a Windows system directory. The Windows helpers
also support CMake runtime dependency sets (3dollr), compiler redistributable
staging in PowerShell (nesrecomp), and x64 MinGW stage validation with a separate
re-resolution of the finished payload (smsggrecomp). Engine scripts own notices
and any dynamically loaded libraries outside the executable's imports.

## Destination policies

On Linux use pack_appdir for an existing AppDir. It stages on the output
filesystem and checks ELF identity and the SquashFS offset before publishing.
The CLI refuses replacement. Explicit replacement keeps an old file until a
verified successor is ready. Use embedded_runtime for architecture-specific
loader notices, extract for the normalized x86-64 loader, or a verified
standalone loader. build_squashfs preserves fixed timestamps, zstd options
and bounded parallelism. Engine notice collection and final payload checks
remain with the caller.

For macOS, use write_bundle_info or --write-plist, then bundle_libraries or
--relocate if linking non-system libraries. Use the CLI minimum of 11.0 for standard bundles. Pass the actual deployment
target for builds with another minimum. When the linker alone specifies it,
leave the optional Python minimum unset. Sign nested executables first.
Use deep signing and strict verification by default. The PS1 bundle's symlinked
mod resources require --shallow with --sign-existing. A pre-staged launcher
can own its writable profile path and assets. SNES ships a loose directory
with a command launcher and uses bundle_runtime.py for its libraries.

For Android, use android_sdk to select one SDK and check the requested NDK,
or Get-RecompAndroidSdk in PowerShell. Use host_cmake for the native tool
version passed to Gradle. Keep the project's Gradle wrapper or pinned
distribution, ABI list, signing credentials and game data with the caller.
SDL2 apps can share the activity and JNI layer independently of the Gradle
plugin version. An existing wrapper can include just the Java source tree.

For Switch, pass the four results of switch_toolchain to switch.build.build_nro
followed by the source, build directory, executable target and job count.
Build host translators separately. Supply their paths and engine inputs in
definitions using the returned path converter. The SDK handles NACP metadata
and NRO construction. The SDL host owns applet events and the startup path.
Keep game settings, browser choices and title notices with the engine.

## Developer builds

Use recomp_build.configure_command(cmake, source, build, flags, config=...)
and build_command(cmake, build, targets, jobs=...) to produce argv lists.
The engine runs them in its existing working directory and child environment.
Pass the same absolute paths and environment to planning and execution.
The default generator is Ninja. Pass generator=None for CMake's own selection.
For native PowerShell use windows/Build.ps1 and Get-RecompBuildPlan with
-Source, -Build, -Generator, -ConfigureArgs, -Targets and -Jobs. Its Configure
and Build arrays omit the executable so existing launchers can run them.
Use -Configuration for multi-config builds and set CMAKE_BUILD_TYPE in the
configure arguments for single-config generators.

The engine selects a profile and supplies generation, toolchain and target
definitions. configuration(profile, quick=..., human=...) maps review and
release to Release. Quick is for engineering only. Some projects set their
own quick flags under Release, others need quick="Debug". Engines with two
profiles use release for human review. Inspect actual flags before handing
over a build. Keep optimized flags, architecture, ABI and SIMD decisions in
the engine. The normal execution path is HLE. Keep explicit LLE selections
distinct from the host build profile.

Separate the native tools tree from each cross build. Pass explicit compiler,
generator, SDK, architecture and toolchain choices on each configuration.
For custom cache variables use identity_keys. Cached sources, build locations
and requested identities are checked before reuse. Matching paths can retain
their existing spelling through the toolchain helpers. Use a separate tree
for incompatible selections. CMake owns the preset and any toolchain-internal
settings. Changing declarations or build profiles can reconfigure in place.
For an MSYS command use cache_dir to read the native path of the same tree.

A managed build starts in the existing host queue. Do not create nested
reservations. Use job_count for an explicit budget, inherited
CMAKE_BUILD_PARALLEL_LEVEL or the engine default, in that order. Propagate it
with build_environment to nested CMake builds and use the same count for
generator jobs and Gradle workers. Retain smaller per-tool bounds where
required. Deterministic SquashFS uses at most four processors. These helpers
do not select hosts or install tools, and do not run in the player launcher.

Pinned public tools use `recomp_toolchain.fetch_pinned` and
`extract_pinned` from the recursive toolchain dependency. AppImage keeps
its own filename, version, runtime selection and executable policy.
The shared downloader rechecks cache hits and stages replacements beside
the cached file. Initialize submodules recursively before using these tools.

## Title declarations

Use `recomp_project.project_data(root, "title.json")` with the engine's
actual filename. `variant=` selects an existing alternate declaration
inside that root. `optional=True` is for pre-manifest titles only.
`read_manifest(path)` accepts an explicitly selected JSON or TOML file.
`checkout(root, relative, override)` keeps an engine's own pinned location
and any explicit development override. Callers still verify gitlinks.

| Declaration | Owner |
| --- | --- |
| Game ID, name, target and version | Native title manifest or version file |
| Languages and compiler requirements | Engine CMake entry and build profile |
| Existing destinations | Engine platform adapters and title options |
| Engine, UI and shared dependencies | Declared paths and pinned gitlinks |
| Original inputs, config, hooks and source paths | Title data, validated by the engine |

Keep existing layouts, including root checkouts, `external/shared-cores`
and `third_party`. No second manifest or directory migration is required.
Use `python recomp_project.py TITLE --template ENGINE/templates/title/CMakeLists.txt.in`
when the engine provides a ready-to-install template. The entry calls
engine functions. Compile and package with the pinned engine tools.
