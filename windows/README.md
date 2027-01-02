# Windows runtime staging

The engine declares the executable, plugin directories, dynamically loaded
libraries, target architecture, SDK roots and notices. Keep compiler tools and
other development files out of the stage. The helpers never launch the target.

## Select the entry point

| Existing need | Entry point | Resolution order |
| --- | --- | --- |
| Exact files or imported CMake targets | `recomp_copy_runtime_files`, `recomp_runtime_copy_command` | Copy declared sources to the target directory or explicit destination. Empty generated lists are valid. |
| Exclusive explicit stage | Python `stage_runtime_files` | Check every source and destination before copying. Never overwrite existing payloads. |
| Local MinGW SDK | Python `stage_sdk_dlls` | Explicit SDK seeds, then local files, then SDK. |
| SDK-owned dependencies | Python `stage_sdk_imports` | SDK first, beside each importing executable. Use `local_first=True` to keep staged dependencies. |
| Engine allowlist or declared roots | Python `stage_import_closure` | Ordered roots into one destination. An allowlist limits ownership. Otherwise provide the target system directory. |
| Native Windows | PowerShell `stage_runtime_dlls.ps1` or Python `stage_runtime` | Use files already beside the executable, then each declared search directory. Plugins belong to the nearest enclosing executable. |
| Cross-build or post-build | CMake `StageRuntime.cmake` or Python `windows_closure` | Local directory, optional runtime bin, then declared search directories. The Python wrapper appends the selected compiler directory. |
| Dedicated x64 MinGW release stage | CMake `recomp_stage_mingw_x64` | Prefer build output, then the selected MinGW bin. |
| MSVC x64 | Python `redistributable_files` | Follow the actual imports with LLVM in the newest installed versioned x64 CRT below the supplied Visual Studio root. |
| Declared compiler companions | PowerShell `Copy-RecompCompilerRuntime` | Prefer the build's own copies, then use the configured compiler for required GNU runtime files. |

## Release rules

* `RuntimePolicy.json` names Windows API sets, baseline OS libraries and compiler
  runtime families. Staging in a build folder can also consult System32. A
  finished package is checked against the fixed list only (see "Every package is
  checked" in the main README), so add a missing Windows library to the list.
  A cross build must use target imports and target directories.
* Declared root order breaks ties. Each loader directory gets its own closure.
  Do not use the host PATH to fill missing imports. Repeated explicit CMake
  inputs must have identical bytes if they share a Windows basename.
* Explicit and SDK-only staging do not prove a package is complete. Add
  libraries opened at runtime as seeds before checking the finished stage.
  Keep engine-specific checks for forwarded exports and private plugins.
* Run the full resolver for the declared layout or the engine's stricter
  verifier. CMake inspects the staged copies, including their transitive
  imports. PowerShell verifies the resulting files separately, defaults to
  x64 and supports `-ExpectedMachine` on `Assert-RuntimeDllClosure`.
  Python import traversal checks machine consistency per destination.
  An unresolved managed import, missing staged copy or mixed architecture
  fails qualification. Recheck the final layout if files are subsequently moved.
* Attach license and redistribution notices for every packaged third-party
  dependency, including explicit dynamic loads. Engines retain their release
  manifest and notice checks. Discovery of an installed file does not grant
  permission to ship it.
