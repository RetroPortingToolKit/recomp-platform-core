"""Build a Switch homebrew target using the selected devkitPro environment."""
import os
import subprocess
import sys


def build_nro(cmake, toolchain, env, host_path, source, build, target, jobs,
              definitions=(), extra=()):
    """Use switch_toolchain's paths and environment for both CMake steps."""
    if int(jobs) < 1:
        raise ValueError("Switch build jobs must be positive")
    directory = host_path(build)
    command = [cmake, "-S", host_path(source), "-B", directory, "-G", "Ninja",
               "-DCMAKE_TOOLCHAIN_FILE=" + toolchain,
               "-DCMAKE_BUILD_TYPE=Release", "-DBUILD_TESTING=OFF", *definitions]
    if os.name == "nt":
        # Use MSYS Ninja for devkitPro and native Python for host DLLs.
        command.extend(["-DCMAKE_MAKE_PROGRAM=/usr/bin/ninja",
                        "-DPython3_EXECUTABLE=" + host_path(sys.executable)])
    subprocess.run([*command, *extra], env=env, check=True)
    subprocess.run([cmake, "--build", directory, "--target", target + "_nro",
                    "--parallel", str(jobs)], env=env, check=True)
