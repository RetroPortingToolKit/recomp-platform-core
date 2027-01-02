"""Refuse a desktop package whose programs need a library that is not there.

Every Windows and Linux program or library in the package, recognized by its
content, must find each library it loads at start inside the package, where the
system's loader looks, or on a fixed list (windows/RuntimePolicy.json,
linux/RuntimePolicy.json). The build computer's own libraries never count.
Linux files must also start on the declared oldest system (glibc).

The package writers in recomp_archive.py, linux/appimage.py and
windows/Archive.ps1 run this check. Libraries that a program opens by name
while it runs, delay-loaded ones included, cannot be seen here.
"""
import argparse
from collections import deque
import io
import json
from pathlib import Path, PurePosixPath
import posixpath
import re
import struct
import sys

HERE = Path(__file__).resolve().parent
WINDOWS = json.loads((HERE / "windows/RuntimePolicy.json").read_text(encoding="utf-8"))
LINUX = json.loads((HERE / "linux/RuntimePolicy.json").read_text(encoding="utf-8"))
PE_MACHINES = {0x14C: "x86", 0x8664: "x64", 0xAA64: "arm64"}
ELF_MACHINES = {3: "x86", 62: "x64", 183: "arm64"}


class PackageError(ValueError):
    """The package would not start on a player's computer."""


class Program:
    """What the loader reads from one PE or ELF file."""

    def __init__(self, name, system, machine, main, needed):
        self.name, self.system, self.machine, self.main, self.needed = name, system, machine, main, needed
        self.soname, self.rpath, self.runpath = None, [], []
        self.versions, self.packaged = [], set()    # (library, symbol version); libraries found in the package

    @property
    def folder(self):
        return posixpath.dirname(self.name)


def _exact(stream, offset, size):
    stream.seek(offset)
    data = stream.read(size)
    if len(data) != size:
        raise ValueError("truncated file")
    return data


def _text(stream, offset):
    stream.seek(offset)
    data = b""
    while b"\0" not in data:
        block = stream.read(256)
        if not block or len(data) > 65536:
            raise ValueError("unterminated name")
        data += block
    return data[:data.index(b"\0")].decode("utf-8", "replace")


def read_pe(stream, name):
    """A Windows desktop program or library, or None for anything else that starts with MZ."""
    header = _exact(stream, 0, 64)
    at, = struct.unpack_from("<I", header, 0x3C)
    stream.seek(at)
    coff = stream.read(24)
    if len(coff) < 24 or coff[:4] != b"PE\0\0":
        if coff[:2] not in (b"NE", b"LE") and re.search(r"\.(dll|pyd)$", name, re.I):
            raise ValueError("no Windows program header")
        return None     # a DOS or 16-bit Windows program or plain data
    machine, sections = struct.unpack_from("<HH", coff, 4)
    size, flags = struct.unpack_from("<HH", coff, 20)
    optional = _exact(stream, at + 24, size)
    if not size or machine not in PE_MACHINES:
        return None     # an object file or another console
    if size < 96:
        raise ValueError("short program header")
    magic, = struct.unpack_from("<H", optional)
    subsystem, = struct.unpack_from("<H", optional, 68)
    if magic != (0x10B if machine == 0x14C else 0x20B):
        raise ValueError("wrong program header for its processor")
    if subsystem not in (2, 3):
        return None     # firmware, a driver or a console program
    directory = 112 if magic == 0x20B else 96
    count, = struct.unpack_from("<I", optional, directory - 4)
    if directory + 8 * count > size:
        raise ValueError("directory table outside the program header")
    table, = struct.unpack_from("<I", optional, directory + 8) if count > 1 else (0,)
    needed = []
    if table:
        rows = _exact(stream, at + 24 + size, 40 * sections)
        ranges = [struct.unpack_from("<IIII", rows, 40 * i + 8) for i in range(sections)]

        def offset(address):
            for virtual, start, raw, where in ranges:
                if start <= address < start + max(virtual, raw):
                    return address - start + where
            raise ValueError("import table outside the file")
        entry = offset(table)
        while True:
            row = struct.unpack("<5I", _exact(stream, entry, 20))
            if not row[3]:
                if row[4]:
                    raise ValueError("import without a name")
                break
            needed.append(_text(stream, offset(row[3])))
            entry += 20
    return Program(name, "windows", PE_MACHINES[machine], not flags & 0x2000, needed)


def read_elf(stream, name):
    """A Linux desktop program or library, or None for an ELF file of another system."""
    ident = _exact(stream, 0, 20)
    wide, order, system = ident[4], ident[5], ident[7]
    kind, machine = struct.unpack_from("<HH", ident, 16)
    if wide not in (1, 2) or order != 1 or system not in (0, 3) or kind not in (2, 3) or machine not in ELF_MACHINES:
        return None     # a console program, an object file or another Unix
    if wide == 2:
        table, = struct.unpack("<Q", _exact(stream, 32, 8))
        stride, count = struct.unpack("<HH", _exact(stream, 54, 4))
        header, tag = "<IIQQQQQQ", "<qQ"
    else:
        table, = struct.unpack("<I", _exact(stream, 28, 4))
        stride, count = struct.unpack("<HH", _exact(stream, 42, 4))
        header, tag = "<IIIIIIII", "<iI"
    rows = _exact(stream, table, stride * count)
    segments = []
    for i in range(count):
        row = struct.unpack_from(header, rows, i * stride)
        # type, file offset, address, size in the file
        segments.append((row[0], row[2], row[3], row[5]) if wide == 2 else (row[0], row[1], row[2], row[4]))
    interpreter = next((_text(stream, s[1]) for s in segments if s[0] == 3), None)
    notes = (_exact(stream, s[1], s[3]) for s in segments if s[0] == 4)
    if (interpreter or "").startswith("/system/") or any(b"Android\0" in note for note in notes):
        return None
    dynamic = next((s for s in segments if s[0] == 2), None)
    program = Program(name, "linux", ELF_MACHINES[machine], interpreter is not None or kind == 2, [])
    if dynamic is None:
        return program  # static

    def offset(address):
        for segment, where, start, size in segments:
            if segment == 1 and start <= address < start + size:
                return address - start + where
        raise ValueError("dynamic table outside the file")
    data = _exact(stream, dynamic[1], dynamic[3] - dynamic[3] % struct.calcsize(tag))
    tags = []
    for key, value in struct.iter_unpack(tag, data):
        if key == 0:
            break
        tags.append((key, value))
    strings = next((offset(value) for key, value in tags if key == 5), None)
    if strings is None:
        return program
    names = {key: [_text(stream, strings + value) for k, value in tags if k == key] for key in (1, 14, 15, 29)}
    program.needed = names[1]
    program.soname = next(iter(names[14]), None)
    program.main = program.main and not program.soname  # some libraries can also be run, such as libc.so.6
    program.runpath = [part for value in names[29] for part in value.split(":") if part]
    # DT_RPATH is ignored when DT_RUNPATH is present.
    program.rpath = [] if names[29] else [part for value in names[15] for part in value.split(":") if part]
    versions = next((value for key, value in tags if key == 0x6FFFFFFE), None)
    at = offset(versions) if versions else None
    while at is not None:
        _, entries, library, aux, following = struct.unpack("<HHIII", _exact(stream, at, 16))
        library, entry = _text(stream, strings + library), at + aux
        for _ in range(entries):
            _, _, _, label, step = struct.unpack("<IHHII", _exact(stream, entry, 16))
            program.versions.append((library, _text(stream, strings + label)))
            entry += step
        at = at + following if following else None
    return program


def read_program(stream, name):
    """Identify one file by content. None means that it is not a desktop program."""
    stream.seek(0)
    magic = stream.read(4)
    reader = read_pe if magic[:2] == b"MZ" else read_elf if magic == b"\x7fELF" else None
    try:
        return reader(stream, name) if reader else None
    except (ValueError, struct.error, OverflowError) as error:
        # Damaged sample data is not a program. A program that needs this file still finds it missing.
        if re.search(r"\.(exe|dll|pyd)$|\.so(\.[\d.]+)?$", name, re.I):
            raise PackageError(f"{name}: cannot read this program: {error}") from None
        return None


def _windows_system(name):
    key = name.casefold()
    return bool(re.match(WINDOWS["api"], key) or re.match(WINDOWS["system"], key))


def _check_windows(programs, allowed, opened):
    files = {p.name.casefold(): p for p in programs}
    homes = {p.folder for p in programs if p.main}
    interpreters = {p.folder for p in programs
                    if re.fullmatch(r"python3\d+\.dll", posixpath.basename(p.name), re.I)}
    for program in programs:
        # The loader searches the folder of the running program. A library in a
        # folder without one (a plugin, a Python module) is opened by the nearest
        # program above it, with its own folder searched. What the folder of a
        # Python interpreter between them holds is loaded already, and a Python
        # package adds its "<package>.libs" folder itself.
        folders = [program.folder]
        while folders[-1] and folders[-1] not in homes:
            folders.append(posixpath.dirname(folders[-1]))
        wheels = [f + ".libs" for f in folders] if program.name.casefold().endswith(".pyd") else []
        folders = [f for f in folders if f in (folders[0], folders[-1]) or f in interpreters] + wheels
        for name in program.needed:
            if _windows_system(name) or name.casefold() in allowed:
                continue
            found = [files.get(posixpath.join(folder, name).casefold()) for folder in folders]
            found = [p for p in found if p]
            if not program.main:
                found += [p for p in opened if posixpath.basename(p.name).casefold() == name.casefold()]
            if any(p.machine == program.machine for p in found):
                continue
            yield program, name, [p for p in programs if posixpath.basename(p.name).casefold() == name.casefold()]


def _expand(path, folder):
    """A loader search path as a folder of the package, or None when it is outside."""
    if not re.match(r"\$(ORIGIN\b|\{ORIGIN\})", path):
        return None
    path = re.sub(r"^\$\{?ORIGIN\}?", lambda _: folder, path)
    return None if "$" in path else posixpath.normpath(path.lstrip("/") or ".")


def _launcher_folders(names, scripts):
    """Package folders that a start script (AppRun, Run.sh) or a PyInstaller program puts on LD_LIBRARY_PATH."""
    folders = [posixpath.dirname(name) for name in names if posixpath.basename(name) == "base_library.zip"]
    for name, text in scripts:
        for value in re.findall(r"^[^#\n]*\bLD_LIBRARY_PATH=(.*)$", text, re.M):
            for part in re.findall(r"(?:\$\w+|\}|\))\"?/([\w.+/-]+)", value):
                folders.append(posixpath.normpath(posixpath.join(posixpath.dirname(name), part)))
    return folders


def _check_linux(programs, links, environment, allowed, opened):
    files = {p.name: p for p in programs}
    system = set(LINUX["system"])

    def lookup(program, name, chain):
        if "/" in name:     # a path, not a name to search for
            folder, name = posixpath.split(name)
            folders = [_expand(folder, program.folder)]
        else:
            folders = []
            if not program.runpath:
                folders += [_expand(path, p.folder) for p in chain for path in p.rpath]
            folders += environment
            folders += [_expand(path, program.folder) for path in program.runpath]
            if not chain[-1].main:
                folders.append(program.folder)
        for folder in folders:
            if folder is None:
                continue
            target = posixpath.normpath(posixpath.join(folder, name))
            for _ in range(8):
                if target not in links:
                    break
                target = posixpath.normpath(posixpath.join(posixpath.dirname(target), links[target]))
            found = files.get(target)
            if found and found.machine == program.machine:
                return found
        return None

    def walk(start, loaded):
        """Load start as the loader does, breadth first; a library already loaded is not searched again."""
        pending = deque([(start, (start,))])
        while pending:
            program, chain = pending.popleft()
            for name in program.needed:
                if name in loaded:
                    program.packaged.add(name)
                    continue
                found = None if name in LINUX["link_instead"] else lookup(program, name, chain)
                if found:
                    program.packaged.add(name)
                    loaded[name] = found
                    if found.soname:
                        loaded.setdefault(found.soname, found)
                    pending.append((found, (found, *chain)))
                elif name not in system and name not in allowed:
                    yield program, name, [p for p in programs if posixpath.basename(p.name) == posixpath.basename(name)]

    reached = set()
    together = {name: p for p in opened for name in (p.soname, posixpath.basename(p.name)) if name}
    for program in (p for p in programs if p.main):
        loaded = {}
        yield from walk(program, loaded)
        reached.update(p.name for p in loaded.values())
        together.update(loaded)
    # Nothing shows who opens a library that no program names (a plugin). It may
    # use what the programs have loaded and the libraries beside it.
    for program in programs:
        if not program.main and program.name not in reached:
            yield from walk(program, dict(together))


def _number(text):
    return tuple(map(int, text.split(".")))


def _floor_problems(programs, floor):
    """Symbol versions above the declared oldest system, and the newest glibc that any file needs."""
    if unknown := set(floor or ()) - set(LINUX["floor"]):
        raise ValueError("Unknown version family: " + ", ".join(sorted(unknown)))
    limits = {family: _number(value) for family, value in {**LINUX["floor"], **(floor or {})}.items()}
    newest, problems = (0,), []
    for program in programs:
        for version in dict.fromkeys(v for library, v in program.versions if library not in program.packaged):
            family, _, number = version.partition("_")
            if version.startswith("GLIBC_ABI_"):
                value = (2, 36)     # GLIBC_ABI_DT_RELR and its like have no number of their own
            elif re.fullmatch(r"\d+(\.\d+)*", number):
                value = _number(number)
            else:
                continue
            if family == "GLIBC":
                newest = max(newest, value)
            if family in limits and value > limits[family]:
                problems.append(f"{program.name}: needs {version}, newer than the declared "
                                f"{family} {'.'.join(map(str, limits[family]))}")
    return newest, problems


def check_package(entries, *, player_supplied=None, linux_floor=None, opened_first=()):
    """Check {name in the package: path, bytes, or link target as str}; return a summary.

    player_supplied names a library the player must install, with the reason:
    {"vulkan-1.dll": "installed with the graphics driver"}. Say so in the
    package's README too. linux_floor declares another oldest system, such as
    {"GLIBC": "2.31"}. opened_first names libraries of the package, by their
    place in it, that the program itself opens before any plugin that needs
    them: ["title/core/core.dll"]. Files of consoles and packages without programs pass.
    """
    allowed = dict(player_supplied or {})
    for name, reason in allowed.items():
        if not name or set(name) & set("*?/\\") or not isinstance(reason, str) or not reason.strip():
            raise ValueError(f"Name one library and say why the player has to supply it: {name!r}")
    programs, links, scripts, names = [], {}, [], []
    for name, source in entries.items():
        name = PurePosixPath(str(name).replace("\\", "/")).as_posix()
        names.append(name)
        if isinstance(source, str):
            links[name] = source
            continue
        if str(name).endswith("/") or (not isinstance(source, bytes) and not Path(source).is_file()):
            continue
        with io.BytesIO(source) if isinstance(source, bytes) else Path(source).open("rb") as stream:
            if stream.read(2) == b"#!":
                text = b"#!" + stream.read(65536)
                if b"LD_LIBRARY_PATH" in text:
                    scripts.append((name, text.decode("utf-8", "replace")))
                continue
            if program := read_program(stream, name):
                programs.append(program)
    windows = [p for p in programs if p.system == "windows"]
    linux = [p for p in programs if p.system == "linux"]
    opened = [p for p in programs if p.name in set(opened_first)]
    if absent := set(opened_first) - {p.name for p in opened}:
        raise PackageError("Not a library of the package: " + ", ".join(sorted(absent)))
    missing = {}
    for program, name, elsewhere in [
            *_check_windows(windows, {n.casefold() for n in allowed}, [p for p in opened if p.system == "windows"]),
            *_check_linux(linux, links, _launcher_folders(names, scripts), set(allowed),
                          [p for p in opened if p.system == "linux"])]:
        missing.setdefault((program.name, name), elsewhere)
    problems = []
    for (program, name), elsewhere in missing.items():
        where = ""
        if instead := LINUX["link_instead"].get(name):
            where = f"; link {instead} instead, a package cannot bring this one"
        elif elsewhere:
            where = "; the package has it only as " + ", ".join(f"{p.name} ({p.machine})" for p in elsewhere)
        problems.append(f"{program}: needs {name}, which is not in the package where the loader looks "
                        f"and not part of the system{where}")
    newest, old = _floor_problems(linux, linux_floor)
    problems += old
    if problems:
        raise PackageError("The package would not start on a player's computer:\n  " + "\n  ".join(problems))
    return dict(windows=len(windows), linux=len(linux), glibc=".".join(map(str, newest)) if newest > (0,) else None)


def folder_entries(folder):
    """The files and links of a staged folder, as check_package takes them."""
    folder = Path(folder).resolve(strict=True)
    entries = {}
    for path in sorted(folder.rglob("*")):
        name = path.relative_to(folder).as_posix()
        if path.is_symlink():
            entries[name] = str(path.readlink()).replace("\\", "/")
        elif path.is_file():
            entries[name] = path
    return entries


def check_folder(folder, **options):
    return check_package(folder_entries(folder), **options)


def summary(result):
    parts = [f"{result[key]} {key.capitalize()}" for key in ("windows", "linux") if result[key]]
    if not parts:
        return "no desktop programs to check"
    glibc = f", needs glibc {result['glibc']}" if result["glibc"] else ""
    return " and ".join(parts) + " programs and libraries have everything they load" + glibc


def add_arguments(parser):
    parser.add_argument("--player-supplied", action="append", default=[], metavar="LIBRARY=REASON",
                        help="a library that the player must install, and why")
    parser.add_argument("--linux-floor", action="append", default=[], metavar="FAMILY=VERSION",
                        help="declare another oldest system, such as GLIBC=2.31")
    parser.add_argument("--opened-first", action="append", default=[], metavar="PATH",
                        help="a library of the package that the program opens before the plugins that need it")


def options(args):
    supplied = {}
    for item in args.player_supplied:
        name, _, reason = item.partition("=")
        supplied[name] = reason
    floor = dict(item.partition("=")[::2] for item in args.linux_floor)
    return dict(player_supplied=supplied, linux_floor=floor, opened_first=args.opened_first)


def main():
    parser = argparse.ArgumentParser(description="Check that a staged package has every library its programs load.")
    parser.add_argument("folder", type=Path)
    add_arguments(parser)
    args = parser.parse_args()
    try:
        print(summary(check_folder(args.folder, **options(args))))
    except ValueError as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
