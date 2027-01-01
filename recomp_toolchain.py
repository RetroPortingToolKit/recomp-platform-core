"""Compatibility entry point for engines using the platform core."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

_path = Path(__file__).resolve().parent / "toolchains/recomp_toolchain.py"
if not _path.is_file():
    raise ImportError("Initialize recomp-toolchain-core with git submodule update --init --recursive")
_spec = spec_from_file_location("_recomp_toolchain_core", _path)
_core = module_from_spec(_spec)
_spec.loader.exec_module(_core)

android_sdk = _core.android_sdk
cmake_compiler_args = _core.cmake_compiler_args
cmake_compilers = _core.cmake_compilers
compiler_name = _core.compiler_name
compiler_path = _core.compiler_path
executable = _core.executable
extract_pinned = _core.extract_pinned
file_sha256 = _core.file_sha256
fetch_pinned = _core.fetch_pinned
gradle_distribution = _core.gradle_distribution
host_cmake = _core.host_cmake
sdk_directory = _core.sdk_directory
optional_tools = _core.optional_tools
prepend_path = _core.prepend_path
switch_toolchain = _core.switch_toolchain

if __name__ == "__main__":
    _core.main()
