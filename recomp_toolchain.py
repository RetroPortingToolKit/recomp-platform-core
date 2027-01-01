"""Resolve host tools for an engine-selected CMake toolchain."""
import argparse
import os
from pathlib import Path
import shutil


def compiler_path(build, variable, executable):
    """Keep an existing compiler spelling when PATH names the same file.

    CMake treats a changed spelling as a toolchain switch and discards cached
    title inputs, even on Windows where gcc.exe and gcc.EXE are the same file.
    """
    compiler = Path(executable).resolve(strict=True)
    cache = build / 'CMakeCache.txt'
    if cache.is_file():
        for line in cache.read_text(encoding='utf-8').splitlines():
            if line.startswith(variable + ':') and '=' in line:
                previous = line.split('=', 1)[1]
                try:
                    if os.path.samefile(previous, compiler):
                        return previous
                except OSError:
                    pass
    return compiler.as_posix()


def prepend_path(env, *directories):
    """Return a child environment with caller-selected search order."""
    values = [os.fspath(d) for d in directories if d]
    if env.get("PATH"):
        values.append(env["PATH"])
    return {**env, "PATH": os.pathsep.join(values)}


def executable(name, bin_dir=None):
    """An explicit SDK is authoritative. Never fill gaps from a different SDK."""
    if bin_dir is None:
        found = shutil.which(name)
        if found:
            return Path(found)
    else:
        candidate = Path(bin_dir) / name
        if candidate.is_file():
            return candidate
    where = "PATH" if bin_dir is None else bin_dir
    raise ValueError(f"Missing build tool {name} in {where}")


def cmake_compilers(*, cc="gcc", cxx="g++", bin_dir=None, build=None, ninja=None):
    """Pass explicit names (including extensions for an explicit SDK) or None to omit a language."""
    result = []
    for variable, name in (("CMAKE_C_COMPILER", cc), ("CMAKE_CXX_COMPILER", cxx),
                           ("CMAKE_MAKE_PROGRAM", ninja)):
        if name is None:
            continue
        tool = executable(name, bin_dir)
        value = compiler_path(Path(build), variable, tool) if build is not None else tool.as_posix()
        result.append(f"-D{variable}={value}")
    return result


def optional_tools(*, ninja=True, ccache=True):
    result = []
    if ninja and (path := shutil.which("ninja")):
        result.append(f"-DCMAKE_MAKE_PROGRAM={Path(path).as_posix()}")
    if ccache and (path := shutil.which("ccache")):
        result.extend(f"-DCMAKE_{lang}_COMPILER_LAUNCHER={Path(path).as_posix()}"
                      for lang in ("C", "CXX"))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cc", default="gcc")
    parser.add_argument("--cxx", default="g++")
    parser.add_argument("--bin-dir", type=Path)
    parser.add_argument("--build", type=Path)
    parser.add_argument("--ninja")
    for flag in cmake_compilers(**vars(parser.parse_args())):
        print(flag)
