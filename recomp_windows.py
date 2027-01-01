"""Windows runtime staging, with a native PowerShell and a cross-build CMake path."""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import struct
import subprocess

WINDOWS = Path(__file__).resolve().parent / "windows"


def pe_machine(path: Path) -> int:
    with path.open('rb') as stream:
        header = stream.read(64)
        if header[:2] != b'MZ' or len(header) < 64:
            raise ValueError(f'Invalid PE runtime image: {path.name}')
        offset = struct.unpack_from('<I', header, 0x3C)[0]
        stream.seek(offset)
        pe = stream.read(6)
    if pe[:4] != b'PE\0\0':
        raise ValueError(f'Invalid PE runtime image: {path.name}')
    return struct.unpack_from('<H', pe, 4)[0]


def windows_closure(stage: Path, cache: dict, runtime_dirs: list[Path]) -> None:
    objdump = cache.get('CMAKE_OBJDUMP')
    if not objdump or objdump.endswith('-NOTFOUND'):
        objdump = shutil.which('x86_64-w64-mingw32-objdump') or shutil.which('objdump')
    if not objdump:
        raise ValueError('The Windows runtime closure requires MinGW objdump')
    compiler = cache.get('CMAKE_C_COMPILER')
    if compiler:
        runtime_dirs.append(Path(compiler).parent)
    queue = sorted(p for p in stage.rglob('*') if p.suffix.lower() in ('.exe', '.dll'))
    expected = pe_machine(next(p for p in queue if p.suffix.lower() == '.exe'))
    if expected not in (0x8664, 0xAA64):
        raise ValueError('Windows release target must be a supported 64-bit native image')
    visited = set()
    while queue:
        path = queue.pop(0)
        if path in visited:
            continue
        visited.add(path)
        if pe_machine(path) != expected:
            raise ValueError(f'Runtime architecture mismatch: {path.name}')
        command = ['cmake', '-DRECOMP_RUNTIME_EXE=' + str(path),
                   '-DRECOMP_RUNTIME_OBJDUMP=' + objdump,
                   '-DRECOMP_RUNTIME_SEARCH_DIRS=' + ';'.join(str(p) for p in runtime_dirs)]
        if path.suffix.lower() == '.dll':
            command.append('-DRECOMP_RUNTIME_LIBRARY=' + str(path))
        command += ['-P', str(WINDOWS / 'StageRuntime.cmake')]
        subprocess.run(command, check=True)
        queue += [p for p in stage.rglob('*.dll') if p not in visited and p not in queue]
    for path in stage.rglob('*'):
        if path.suffix.lower() in ('.exe', '.dll') and pe_machine(path) != expected:
            raise ValueError(f'Runtime architecture mismatch: {path.name}')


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
    ], check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def imports(binary, objdump, *, encoding=None, stderr=None):
    text = subprocess.check_output([str(objdump), "-p", str(binary)], text=True, errors="replace",
                                   encoding=encoding, stderr=stderr)
    return parse_imports(text)


def parse_imports(text):
    names = re.findall(r"^\s*DLL Name:\s*(.+?)\s*$", text, re.MULTILINE | re.IGNORECASE)
    for name in names:
        if not name or any(char in name for char in "/\\:") or name in (".", ".."):
            raise ValueError(f"Invalid PE import: {name}")
    return names


def stage_sdk_dlls(stage, bin_dir, seeds=()):
    """Follow SDK-owned dependencies only. Leave OS and declared external DLLs to the engine."""
    stage, bin_dir = Path(stage), Path(bin_dir)
    for name in seeds:
        shutil.copy2(bin_dir / name, stage / name)
    pending = [*stage.glob("*.exe"), *stage.glob("*.dll")]
    seen = set()
    while pending:
        binary = pending.pop()
        key = binary.name.casefold()
        if key in seen:
            continue
        seen.add(key)
        for name in imports(binary, bin_dir / "objdump.exe"):
            local, source = stage / name, bin_dir / name
            if not local.exists() and source.is_file():
                shutil.copy2(source, local)
            if local.is_file():
                pending.append(local)

def stage_runtime_files(stage, files):
    """Stage explicit runtime basenames without replacing earlier payloads."""
    stage = Path(stage)
    for name, source in files.items():
        target = stage / name
        if not name or Path(name).name != name or name in (".", "..") or any(c in name for c in ":\\/"):
            raise ValueError(f"Invalid runtime basename: {name}")
        if target.exists() or target.is_symlink():
            raise FileExistsError(target)
        shutil.copy2(source, target)


def stage_sdk_imports(binaries, bin_dir, *, objdump=None, copy_file=shutil.copy2):
    """Follow SDK imports per executable directory, preferring SDK redistributables."""
    bin_dir = Path(bin_dir)
    pending, seen = list(map(Path, binaries)), set()
    while pending:
        binary = pending.pop()
        for name in imports(binary, objdump or bin_dir / "objdump.exe"):
            key = binary.parent, name.casefold()
            if key in seen:
                continue
            seen.add(key)
            source = bin_dir / name
            if source.is_file():
                target = binary.parent / name
                copy_file(source, target)
                pending.append(target)


def pe_import_names(path, tool, env=None):
    raw = subprocess.check_output([str(tool), '--coff-imports', str(path)], text=True, env=env)
    found = sorted(set(re.findall(r'^  Name: (.+)$', raw, re.M)))
    if not (bool(found)):
        raise ValueError(f'Cannot decode PE imports: {path}')
    return found


def redistributable_files(binaries, tool, vs_root, env=None):
    """Resolve actual MSVC imports from the installed redistributable toolchain."""
    if not (vs_root is not None):
        raise ValueError('Supply --vs-root or use a Visual Studio developer terminal to stage the runtime')
    redist = Path(vs_root) / 'VC/Redist/MSVC'
    versions = [path for path in redist.iterdir() if path.is_dir() and re.fullmatch(r'\d+(?:\.\d+)+', path.name)]
    if not (bool(versions)):
        raise ValueError('Installed Visual Studio redistributables were not found')
    version = max(versions, key=lambda path: tuple(map(int, path.name.split('.'))))
    candidates = {}
    for path in (version / 'x64').glob('Microsoft.VC*.CRT/*.dll'):
        name = path.name.casefold()
        if not (name not in candidates):
            raise ValueError(f'Ambiguous installed runtime dependency: {path.name}')
        candidates[name] = path
    if not (bool(candidates)):
        raise ValueError('Installed x64 Visual Studio CRT redistributables were not found')
    pending, required = list(map(Path, binaries)), {}
    while pending:
        for name in pe_import_names(pending.pop(), tool, env):
            folded = name.casefold()
            if folded in candidates and folded not in required:
                required[folded] = candidates[folded]
                pending.append(candidates[folded])
            elif folded.startswith(('msvcp', 'vcruntime', 'concrt', 'vccorlib')) or folded == 'ucrtbased.dll':
                if not (folded in candidates):
                    raise ValueError(f'Runtime import has no installed redistributable: {name}')
    return required


def stage_import_closure(binaries, stage, objdump, directories, *, allowed=None, system32=None):
    """Resolve explicit search roots in order, separately from OS-provided imports.

    With an allowlist, only named runtime dependencies belong to the engine.
    Otherwise require every non-system import to come from a declared root.
    """
    stage = Path(stage)
    directories = tuple(map(Path, directories))
    pending, seen, copied = list(map(Path, binaries)), set(), set()
    if allowed is None and system32 is None:
        raise ValueError("Provide the system directory or the set of managed runtime DLLs")
    while pending:
        binary = pending.pop()
        for name in imports(binary, objdump):
            key = name.casefold()
            if key in seen or (allowed is not None and key not in allowed):
                continue
            seen.add(key)
            source = next((folder / name for folder in directories if (folder / name).is_file()), None)
            if source is None:
                if allowed is None and (key.startswith(("api-ms-", "ext-ms-")) or (Path(system32) / name).is_file()):
                    continue
                raise ValueError(f"Missing runtime dependency: {name}")
            destination = stage / name
            if destination.is_symlink():
                raise ValueError(f"Refusing linked runtime destination: {name}")
            if source.resolve() != destination.resolve() and (
                    not destination.is_file() or source.read_bytes() != destination.read_bytes()):
                shutil.copy2(source, destination)
            copied.add(name)
            pending.append(destination)
    return copied
