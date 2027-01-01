"""Developer-side CMake plans. Engines own their target flags and run the returned argv."""
import os
from pathlib import Path
import re
import shutil


def job_count(jobs=None, *, env=None, default=1):
    """An explicit worker count takes precedence over the inherited CMake budget."""
    if jobs is None:
        jobs = (os.environ if env is None else env).get("CMAKE_BUILD_PARALLEL_LEVEL") or default
    if not re.fullmatch(r"[1-9][0-9]*", str(jobs)):
        raise ValueError("Build jobs must be a positive integer")
    return int(jobs)


def build_environment(jobs, env=None):
    child = dict(os.environ if env is None else env)
    child["CMAKE_BUILD_PARALLEL_LEVEL"] = str(job_count(jobs, env=child))
    return child


def configuration(profile, *, quick="Release", human=False):
    """Select the CMake configuration. Engine flags still determine actual optimization."""
    if profile in ("review", "release"):
        return "Release"
    if profile == "quick" and not human:
        return quick
    raise ValueError(f"Unsupported build profile for this purpose: {profile}")


_PATH_KEYS = {"CMAKE_HOME_DIRECTORY", "CMAKE_CACHEFILE_DIR", "CMAKE_TOOLCHAIN_FILE", "CMAKE_SYSROOT",
              "CMAKE_SYSROOT_COMPILE", "CMAKE_SYSROOT_LINK", "CMAKE_ANDROID_NDK",
              "ANDROID_NDK", "CMAKE_CUDA_HOST_COMPILER"}
_TOOLS = {"CMAKE_MAKE_PROGRAM", "CMAKE_C_COMPILER", "CMAKE_CXX_COMPILER",
          "CMAKE_ASM_COMPILER", "CMAKE_RC_COMPILER", "CMAKE_CUDA_COMPILER"}
_KEYS = _PATH_KEYS | _TOOLS | {
    "CMAKE_GENERATOR", "CMAKE_GENERATOR_INSTANCE", "CMAKE_GENERATOR_PLATFORM", "CMAKE_GENERATOR_TOOLSET",
    "CMAKE_SYSTEM_NAME", "CMAKE_SYSTEM_PROCESSOR", "CMAKE_OSX_ARCHITECTURES",
    "CMAKE_OSX_SYSROOT", "CMAKE_C_COMPILER_TARGET", "CMAKE_CXX_COMPILER_TARGET",
    "ANDROID_ABI", "CMAKE_ANDROID_ARCH_ABI", "CMAKE_VS_WINDOWS_TARGET_PLATFORM_VERSION",
}


def _cache(build):
    cache = Path(build) / "CMakeCache.txt"
    if not cache.is_file():
        return {}
    result = {}
    for line in cache.read_text(encoding="utf-8", errors="replace").splitlines():
        if line and not line.startswith(("#", "//")) and "=" in line:
            name, value = line.split("=", 1)
            result[name.split(":", 1)[0]] = value
    return result


def _equivalent(key, old, new, env):
    if old == new:
        return True
    if key in _TOOLS and not os.path.dirname(new):
        new = shutil.which(new, path=env.get("PATH", "")) or new
    if key not in (_PATH_KEYS | _TOOLS) and key != "CMAKE_OSX_SYSROOT":
        return False
    if not old or not new:
        return False
    try:
        return os.path.samefile(old, new)
    except OSError:
        return Path(old).resolve() == Path(new).resolve()


def _definitions(args):
    switches = {"-G": "CMAKE_GENERATOR", "-A": "CMAKE_GENERATOR_PLATFORM",
                "-T": "CMAKE_GENERATOR_TOOLSET", "--toolchain": "CMAKE_TOOLCHAIN_FILE"}
    result = {}
    items = iter(args)
    for arg in items:
        if arg.startswith(("-S", "-B")) or arg in ("--fresh", "--build"):
            raise ValueError(f"Pass source and build directories separately: {arg}")
        if arg in switches:
            result[switches[arg]] = next(items, "")
        elif arg[:2] in switches:
            result[switches[arg[:2]]] = arg[2:]
        elif arg.startswith("--toolchain="):
            result["CMAKE_TOOLCHAIN_FILE"] = arg.split("=", 1)[1]
        elif arg.startswith("-D"):
            definition = arg[2:] or next(items, "")
            name, sep, value = definition.partition("=")
            if sep:
                result[name.split(":", 1)[0]] = value
    return result


def configure_command(cmake, source, build, flags=(), *, generator="Ninja", config=None,
                      env=None, identity_keys=(), cache_dir=None):
    """Plan without writing to the tree. cache_dir addresses native paths for cross tools."""
    args = [str(item) for item in flags]
    values = _definitions(args)
    if generator:
        if "CMAKE_GENERATOR" in values:
            raise ValueError("Specify the generator once")
        args[:0] = ["-G", generator]
        values["CMAKE_GENERATOR"] = generator
    if config:
        if values.get("CMAKE_BUILD_TYPE", config) != config:
            raise ValueError("CMAKE_BUILD_TYPE conflicts with the selected profile")
        if "CMAKE_BUILD_TYPE" not in values:
            args.append("-DCMAKE_BUILD_TYPE=" + config)
    child = os.environ if env is None else env
    cache = _cache(build if cache_dir is None else cache_dir)
    values["CMAKE_HOME_DIRECTORY"] = str(source)
    values["CMAKE_CACHEFILE_DIR"] = str(build)
    for key in ("CMAKE_TOOLCHAIN_FILE", "CMAKE_GENERATOR", "CMAKE_GENERATOR_PLATFORM",
                "CMAKE_GENERATOR_TOOLSET"):
        if key in child and child[key]:
            values.setdefault(key, child[key])
    # CMake reads CC and CXX only on the initial configure. A new explicit
    # selection in the child environment must not be silently ignored later.
    for variable, key in (("CC", "CMAKE_C_COMPILER"), ("CXX", "CMAKE_CXX_COMPILER")):
        value = child.get(variable)
        if value and key not in values and key in cache and not values.get("CMAKE_TOOLCHAIN_FILE"):
            # Compound wrapper commands are left to callers with explicit flags.
            if not any(c.isspace() for c in value) or Path(value).is_file():
                values[key] = value
    for key in sorted((_KEYS | set(identity_keys)) & cache.keys() & values.keys()):
        old = cache[key]
        if old.endswith("-NOTFOUND"):
            continue
        if not _equivalent(key, old, values[key], child):
            raise ValueError(f"{key} changed in {build} ({old} -> {values[key]}). "
                             "Select a separate build directory.")
    return [str(cmake), "-S", str(source), "-B", str(build), *args]


def build_command(cmake, build, targets=(), *, jobs=None, config=None, extra=()):
    """One build invocation, including multiple targets and optional native flags."""
    if isinstance(targets, str):
        targets = [targets]
    args = [cmake, "--build", build]
    if config:
        args.extend(["--config", config])
    if targets:
        args.extend(["--target", *targets])
    args.extend(["--parallel", str(job_count(jobs)), *extra])
    return [str(arg) for arg in args]
