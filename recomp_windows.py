"""Windows runtime staging, with a native PowerShell and a cross-build CMake path."""
from __future__ import annotations

from collections import deque
import json
import os
from hashlib import sha256
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys

WINDOWS = Path(__file__).resolve().parent / "windows"
_POLICY = json.loads((WINDOWS / "RuntimePolicy.json").read_text(encoding="utf-8"))


def pe_machine(path: Path) -> int:
    with Path(path).open('rb') as stream:
        header = stream.read(64)
        if header[:2] != b'MZ' or len(header) < 64:
            raise ValueError(f'Invalid PE runtime image: {path.name}')
        offset = struct.unpack_from('<I', header, 0x3C)[0]
        stream.seek(offset)
        pe = stream.read(6)
    if len(pe) != 6 or pe[:4] != b'PE\0\0':
        raise ValueError(f'Invalid PE runtime image: {path.name}')
    return struct.unpack_from('<H', pe, 4)[0]


def windows_closure(stage: Path, cache: dict, runtime_dirs: list[Path]) -> None:
    objdump = cache.get('CMAKE_OBJDUMP')
    if not objdump or objdump.endswith('-NOTFOUND'):
        # Prefer the selected compiler's bin directory. Python can otherwise
        # find a Unix shell shim that native Windows CMake cannot execute.
        compiler = cache.get('CMAKE_C_COMPILER')
        names = ['x86_64-w64-mingw32-objdump', 'objdump', 'llvm-objdump']
        if os.name == 'nt':
            names = [name + '.exe' for name in names]
        paths = [None]
        if compiler and Path(compiler).is_absolute():
            paths.insert(0, str(Path(compiler).parent))
        objdump = next((found for path in paths for name in names
                        if (found := shutil.which(name, path=path))), None)
    if not objdump:
        raise ValueError('The Windows runtime closure requires MinGW objdump')
    roots = list(map(Path, runtime_dirs))
    compiler = cache.get('CMAKE_C_COMPILER')
    if compiler:
        roots.append(Path(compiler).parent)
    groups = {}
    expected = None
    for binary in sorted(Path(stage).rglob('*')):
        if binary.suffix.lower() not in ('.exe', '.dll') or not binary.is_file():
            continue
        machine = pe_machine(binary)
        if machine not in (0x8664, 0xAA64) or expected not in (None, machine):
            raise ValueError(f'Runtime architecture mismatch: {binary}')
        expected = machine
        groups.setdefault(binary.parent, []).append(binary)
    if not any(p.suffix.lower() == '.exe' for files in groups.values() for p in files):
        raise ValueError('Windows release stage has no executable')
    # Each directory has its own loader context. Include explicitly loaded plugins
    # even if none of the executables name them in their import table.
    for files in groups.values():
        subprocess.run(['cmake', '-DRECOMP_RUNTIME_EXE=' + str(files[0]),
                        '-DRECOMP_RUNTIME_EXTRA=' + ';'.join(map(str, files[1:])),
                        '-DRECOMP_RUNTIME_OBJDUMP=' + str(objdump),
                        '-DRECOMP_RUNTIME_SEARCH_DIRS=' + ';'.join(map(str, roots)),
                        '-P', str(WINDOWS / 'StageRuntime.cmake')], check=True)


def stage_runtime(stage, search_dirs):
    """Read PE imports natively, restricting resolution to the declared directories."""
    powershell = shutil.which("pwsh") or shutil.which("powershell")
    if powershell is None:
        raise RuntimeError("Windows runtime staging requires PowerShell")
    subprocess.run([
        powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
        str(WINDOWS / "stage_runtime_dlls.ps1"),
        "-StageDir", str(Path(stage).resolve()),
        "-SearchDirsJson", json.dumps([str(Path(p).resolve()) for p in search_dirs]),
    ], check=True, env={**os.environ, "RECOMP_PYTHON": sys.executable}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def imports(binary, objdump, *, encoding=None, stderr=None):
    text = subprocess.check_output([str(objdump), "-p", str(binary)], text=True, errors="replace",
                                   encoding=encoding, stderr=stderr)
    return parse_imports(text)


def _basename(name):
    if not name or name in (".", "..") or any(c in name for c in ":\\/"):
        raise ValueError(f"Invalid runtime basename: {name}")
    return name.casefold()


def parse_imports(text):
    names = re.findall(r"^[ \t]*DLL Name:[ \t]*(.*?)[ \t]*\r?$", text, re.MULTILINE | re.IGNORECASE)
    for name in names:
        _basename(name)
    return names


def is_system_dll(name, system32=None):
    """Use the target baseline when cross-building. Never borrow an installed CRT."""
    key = _basename(name)
    if re.match(_POLICY["api"], key) or re.match(_POLICY["system"], key):
        return True
    if re.match(_POLICY["redistributable"], key):
        return False
    return system32 is not None and (Path(system32) / name).is_file()


def _walk_imports(binaries, reader, resolve, *, stage=None, expected=None):
    """Traverse what was actually staged, once per loader directory and DLL name."""
    pending = deque(map(Path, binaries))
    seen, visited, machines = set(), set(), {}
    while pending:
        binary = pending.popleft()
        if binary in visited:
            continue
        visited.add(binary)
        target = stage if stage is not None else binary.parent
        machine = pe_machine(binary)
        if machine != machines.setdefault(target, expected if expected is not None else machine):
            raise ValueError(f"Runtime architecture mismatch: {binary}")
        for name in reader(binary):
            key = target, _basename(name)
            if key in seen:
                continue
            dependency = resolve(binary, name, target)
            seen.add(key)
            if dependency is not None:
                pending.append(dependency)


def _digest(path):
    digest = sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.digest()


def _copy_runtime(source, target, copy_file=shutil.copy2):
    if target.is_symlink():
        raise ValueError(f"Refusing linked runtime destination: {target}")
    if source.resolve() != target.resolve() and (
            not target.is_file() or _digest(source) != _digest(target)):
        copy_file(source, target)


def stage_runtime_files(stage, files):
    """Preflight all explicit inputs before adding any file to the stage."""
    stage, seen = Path(stage), set()
    for name, source in files.items():
        key = _basename(name)
        target = stage / name
        if key in seen or target.exists() or target.is_symlink():
            raise FileExistsError(target)
        if not Path(source).is_file():
            raise FileNotFoundError(source)
        seen.add(key)
    for name, source in files.items():
        shutil.copy2(source, stage / name)


def stage_sdk_dlls(stage, bin_dir, seeds=()):
    """Prefer existing local files. Named seeds come from the selected SDK."""
    stage, bin_dir = Path(stage), Path(bin_dir)
    for name in seeds:
        _basename(name)
        _copy_runtime(bin_dir / name, stage / name)
    binaries = (p for p in stage.iterdir() if p.is_file() and p.suffix.lower() in (".exe", ".dll"))
    stage_sdk_imports(binaries, bin_dir, local_first=True)


def stage_sdk_imports(binaries, bin_dir, *, objdump=None, copy_file=shutil.copy2, local_first=False):
    """Follow SDK imports per loader directory. Engines own non-SDK dependencies."""
    bin_dir = Path(bin_dir)
    tool = objdump or bin_dir / "objdump.exe"

    def resolve(binary, name, directory):
        if is_system_dll(name):
            return None
        target, source = directory / name, bin_dir / name
        if target.is_symlink():
            raise ValueError(f"Refusing linked runtime destination: {target}")
        if local_first and target.is_file():
            return target
        if source.is_file():
            _copy_runtime(source, target, copy_file)
            return target

    _walk_imports(binaries, lambda path: imports(path, tool), resolve)


def pe_import_names(path, tool, env=None):
    raw = subprocess.check_output([str(tool), '--coff-imports', str(path)], text=True, env=env)
    found = sorted(set(re.findall(r'^  Name: (.+)$', raw, re.M)))
    if not found:
        raise ValueError(f'Cannot decode PE imports: {path}')
    return found


def redistributable_files(binaries, tool, vs_root, env=None):
    """Resolve actual MSVC imports from the installed redistributable toolchain."""
    if vs_root is None:
        raise ValueError('Supply --vs-root or use a Visual Studio developer terminal to stage the runtime')
    redist = Path(vs_root) / 'VC/Redist/MSVC'
    versions = [path for path in redist.iterdir() if path.is_dir() and re.fullmatch(r'\d+(?:\.\d+)+', path.name)]
    if not versions:
        raise ValueError('Installed Visual Studio redistributables were not found')
    version = max(versions, key=lambda path: tuple(map(int, path.name.split('.'))))
    candidates = {}
    for path in (version / 'x64').glob('Microsoft.VC*.CRT/*.dll'):
        name = path.name.casefold()
        if name in candidates:
            raise ValueError(f'Ambiguous installed runtime dependency: {path.name}')
        candidates[name] = path
    if not candidates:
        raise ValueError('Installed x64 Visual Studio CRT redistributables were not found')
    required = {}

    def resolve(binary, name, directory):
        key = name.casefold()
        if key in candidates:
            required[key] = candidates[key]
            return candidates[key]
        if key != 'msvcp_win.dll' and (
                key.startswith(('msvcp', 'vcruntime', 'concrt', 'vccorlib')) or key == 'ucrtbased.dll'):
            raise ValueError(f'Runtime import has no installed redistributable: {name}')

    _walk_imports(binaries, lambda path: pe_import_names(path, tool, env), resolve,
                  stage=version, expected=0x8664)
    return required


def stage_import_closure(binaries, stage, objdump, directories, *, allowed=None, system32=None):
    """Resolve explicit search roots in order, separately from OS-provided imports.

    With an allowlist, only named runtime dependencies belong to the engine.
    Otherwise require every non-system import to come from a declared root.
    """
    stage = Path(stage)
    directories = tuple(map(Path, directories))
    if allowed is None and system32 is None:
        raise ValueError("Provide the system directory or the set of managed runtime DLLs")
    managed = None if allowed is None else {_basename(name) for name in allowed}
    copied = set()

    def resolve(binary, name, directory):
        if managed is None and is_system_dll(name):
            return None
        if managed is not None and name.casefold() not in managed:
            return None
        source = next((folder / name for folder in directories if (folder / name).is_file()), None)
        if source is None:
            if managed is None and is_system_dll(name, system32):
                return None
            raise ValueError(f"Missing runtime dependency: {name} required by {binary.name}")
        destination = directory / name
        _copy_runtime(source, destination)
        copied.add(name)
        return destination

    _walk_imports(binaries, lambda path: imports(path, objdump), resolve, stage=stage)
    return copied
