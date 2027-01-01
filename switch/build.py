"""Build a Switch homebrew target using the selected devkitPro environment."""
import os
import subprocess
import sys

from recomp_build import build_command, build_environment, configure_command


def build_nro(cmake, toolchain, env, host_path, source, build, target, jobs,
              definitions=(), extra=()):
    """Use switch_toolchain's paths and environment for both CMake steps."""
    env = build_environment(jobs, env)
    directory = host_path(build)
    flags = ["-DCMAKE_TOOLCHAIN_FILE=" + toolchain, "-DBUILD_TESTING=OFF", *definitions]
    if os.name == "nt":
        # Use MSYS Ninja for devkitPro and native Python for host DLLs.
        flags.extend(["-DCMAKE_MAKE_PROGRAM=/usr/bin/ninja",
                        "-DPython3_EXECUTABLE=" + host_path(sys.executable)])
    command = configure_command(cmake, host_path(source), directory, [*flags, *extra],
                                config="Release", env=env, cache_dir=build)
    subprocess.run(command, env=env, check=True)
    subprocess.run(build_command(cmake, directory, target + "_nro", jobs=jobs), env=env, check=True)
