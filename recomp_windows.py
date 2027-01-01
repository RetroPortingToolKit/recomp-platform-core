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


def imports(binary, objdump):
    text = subprocess.check_output([str(objdump), "-p", str(binary)], text=True, errors="replace")
    names = re.findall(r"^\s*DLL Name:\s*(.+?)\s*$", text, re.MULTILINE)
    for name in names:
        if not name or any(char in name for char in "/\\:") or name in (".", ".."):
            raise ValueError(f"Invalid import in {binary}: {name}")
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
