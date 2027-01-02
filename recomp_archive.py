"""Create a verified ZIP or tar.gz from an engine's finished player stage."""
import argparse
import gzip
import hashlib
import io
import os
import tarfile
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
import shutil
import stat
import time
from pathlib import Path, PurePosixPath
import zipfile

import recomp_closure


def _name(value):
    name = str(value).replace("\\", "/")
    part = PurePosixPath(name)
    if "\x00" in name or not part.parts or part.is_absolute() or ".." in part.parts or ":" in name:
        raise ValueError(f"Invalid archive path: {value}")
    return part.as_posix()


DEVELOPER_LEVEL = 1
RELEASE_LEVEL = 6


def _digest(stream):
    result = hashlib.sha256()
    while block := stream.read(1024 * 1024):
        result.update(block)
    return result.hexdigest()


def sha256(path):
    with Path(path).open("rb") as stream:
        return _digest(stream)


@dataclass(frozen=True)
class _Link:
    target: str


@dataclass
class Payload:
    entries: dict
    version: str
    sources: dict
    notices: tuple
    hashes: dict

    def manifest(self):
        return dict(version=self.version, sources=self.sources, notices=list(self.notices),
                    files=[dict(path=name, sha256=digest) for name, digest in self.hashes.items()])


def payload(entries, *, version="", sources=None, notices=(), hashes=None):
    """Freeze the member order and expected digests before opening any output."""
    selected = {}
    files = set()
    parents = set()
    for key, source in entries.items() if hasattr(entries, "items") else entries:
        name = _name(key)
        folder = str(key).endswith("/")
        if folder and source != b"":
            raise ValueError(f"Expected an empty directory marker: {key}")
        if name in files or name + "/" in selected or (not folder and name in parents):
            raise ValueError(f"Duplicate archive path: {name}")
        ancestors = {str(item) for item in PurePosixPath(name).parents}
        if ancestors & files:
            raise ValueError(f"Parent is a file: {name}")
        parents.update(ancestors)
        if not folder:
            files.add(name)
        selected[name + "/" if folder else name] = source if isinstance(source, (bytes, _Link)) else Path(source)
    required = tuple(_name(n) for n in notices)
    if not files.issuperset(required):
        raise ValueError("Missing required notices: " + ", ".join(sorted(set(required) - files)))
    if hashes is not None and set(hashes) != set(selected):
        raise ValueError("Archive inputs differ from the staged manifest")
    expected = {}
    for name, source in selected.items():
        if hashes is not None:
            expected[name] = hashes[name]
        elif isinstance(source, _Link):
            expected[name] = hashlib.sha256(source.target.encode()).hexdigest()
        elif isinstance(source, bytes):
            expected[name] = hashlib.sha256(source).hexdigest()
        else:
            expected[name] = sha256(source)
    return Payload(selected, str(version), dict(sources or {}), required, expected)


def stage_payload(stage, *, files=None, preserve_links=False, **metadata):
    stage = Path(stage).resolve(strict=True)
    if files is None:
        files = sorted(p.relative_to(stage) for p in stage.rglob("*")
                       if p.is_file() or (preserve_links and p.is_symlink()))

    def entries():
        for relative in files:
            name = _name(relative)
            path = stage / name
            if not path.resolve(strict=True).is_relative_to(stage):
                raise ValueError(f"File outside stage: {name}")
            if preserve_links and path.is_symlink():
                target = os.readlink(path)
                if os.name == "nt":
                    target = target.replace("\\", "/")
                if target.startswith("/") or ":" in target or "\\" in target:
                    raise ValueError(f"Expected a relative link: {name}")
                depth = len(PurePosixPath(name).parts) - 1
                for component in PurePosixPath(target).parts:
                    depth += -1 if component == ".." else 1
                    if depth < 0:
                        raise ValueError(f"Link escapes stage: {name}")
                yield name, _Link(target)
                continue
            if not path.is_file():
                raise ValueError(f"Invalid staged file: {name}")
            yield name, path
    return payload(entries(), **metadata)


def _check_programs(data, player_supplied, linux_floor):
    """Every writer refuses a package whose programs need a library that is not there."""
    recomp_closure.check_package(
        {name: source.target if isinstance(source, _Link) else source
         for name, source in data.entries.items() if not name.endswith("/")},
        player_supplied=player_supplied, linux_floor=linux_floor)


def write_zip(stage, output, *, prefix="", level=None, exclusive=True, hashes=None, files=None, epoch=None,
              player_supplied=None, linux_floor=None):
    """Preserve caller order and compression. Read back the final member names and contents."""
    data = stage_payload(stage, files=hashes if files is None else files, hashes=hashes)
    write_entries(output, data, exclusive=exclusive, level=level, prefix=prefix, epoch=epoch,
                  player_supplied=player_supplied, linux_floor=linux_floor)


def write_mapped_zip(output, files, extras, *, level=6, exclusive=True, strict_timestamps=True,
                     player_supplied=None, linux_floor=None):
    """Store (archive name, Path) pairs followed by generated text or bytes."""
    entries = {}
    for name, value in files:
        if name in entries:
            raise ValueError(f"Duplicate archive path: {name}")
        entries[name] = Path(value)
    for name, value in extras:
        if name in entries:
            raise ValueError(f"Duplicate archive path: {name}")
        entries[name] = value.encode("utf-8") if isinstance(value, str) else value
    write_entries(output, entries, level=level, exclusive=exclusive,
                  strict_timestamps=strict_timestamps, player_supplied=player_supplied,
                  linux_floor=linux_floor)


@contextmanager
def _pending(output, exclusive):
    output = Path(output)
    if exclusive and os.path.lexists(output):
        raise FileExistsError(output)
    pending = output.with_name(".pack-" + uuid.uuid4().hex)
    pending.touch(exist_ok=False)
    try:
        yield pending
        if not exclusive:
            os.replace(pending, output)
        elif os.name == "nt":
            os.rename(pending, output)  # Windows rename never replaces an existing path.
        else:
            try:
                os.link(pending, output)
            except FileExistsError:
                raise
            except OSError:  # Filesystems without hard links.
                with pending.open("rb") as src, output.open("xb") as dst:
                    try:
                        shutil.copyfileobj(src, dst)
                        dst.close()
                    except BaseException:
                        output.unlink()
                        raise
    finally:
        pending.unlink(missing_ok=True)


def write_entries(output, entries, *, level=None, exclusive=True, prefix="", info_factory=None,
                  strict_timestamps=True, hashes=None, epoch=None, player_supplied=None, linux_floor=None):
    """Write ordered Path or bytes entries or an already checked Payload."""
    data = entries if isinstance(entries, Payload) else payload(entries, hashes=hashes)
    if hashes is not None and hashes != data.hashes:
        raise ValueError("Conflicting manifest")
    _check_programs(data, player_supplied, linux_floor)
    level = RELEASE_LEVEL if level is None else level
    root = _name(prefix) + "/" if prefix else ""
    with _pending(output, exclusive) as pending:
        with zipfile.ZipFile(pending, "w", zipfile.ZIP_DEFLATED,
                             compresslevel=level, strict_timestamps=strict_timestamps) as archive:
            for name, source in data.entries.items():
                if isinstance(source, _Link):
                    raise ValueError("Preserved links require tar.gz")
                if epoch is not None:
                    if isinstance(source, bytes) or info_factory is not None:
                        raise ValueError("Epoch mode requires plain file entries")
                    mode = 0o755 if source.stat().st_mode & stat.S_IXUSR else 0o644
                    info = zipfile.ZipInfo(root + name, time.gmtime(epoch)[:6])
                    info.create_system = 3
                    info.compress_type = zipfile.ZIP_DEFLATED
                    info.external_attr = (stat.S_IFREG | mode) << 16
                elif info_factory is not None:
                    info = info_factory(root + name, source)
                elif isinstance(source, bytes):
                    archive.writestr(root + name, source)
                    continue
                else:
                    archive.write(source, root + name)
                    continue
                if isinstance(source, bytes):
                    archive.writestr(info, source, compresslevel=level)
                else:
                    info.file_size = source.stat().st_size
                    if hasattr(info, "compress_level"):
                        info.compress_level = level
                    else:  # Python through 3.12
                        info._compresslevel = level
                    with source.open("rb") as src, archive.open(info, "w", force_zip64=epoch is not None) as dst:
                        shutil.copyfileobj(src, dst)
        with zipfile.ZipFile(pending) as archive:
            if archive.namelist() != [root + name for name in data.hashes]:
                raise ValueError("Archive member list changed")
            for name in data.hashes:
                with archive.open(root + name) as stream:
                    if _digest(stream) != data.hashes[name]:
                        raise ValueError(f"Archive content differs: {name}")


def write_tar_gz(output, data, *, prefix="", level=RELEASE_LEVEL, epoch=None,
                 exclusive=True, directories=None, numeric_owner=False,
                 normalize_modes=False, executable_mask=stat.S_IXUSR, gzip_epoch=None,
                 preamble=b"", player_supplied=None, linux_floor=None):
    """Pass the stage root as directories to retain directory entries and modes."""
    _check_programs(data, player_supplied, linux_floor)
    root = _name(prefix) + "/" if prefix else ""
    with _pending(output, exclusive) as pending:
        expected = {}
        links = {}
        with pending.open("wb") as header:
            header.write(preamble)
        with open(pending, "ab") as raw, gzip.GzipFile(
                filename="", fileobj=raw, mode="wb", compresslevel=level,
                mtime=epoch if gzip_epoch is None else gzip_epoch) as gz, \
                tarfile.open(fileobj=gz, mode="w|", dereference=True) as archive:
            if directories is not None:
                stage = Path(directories)
                dirs = ([stage] if root else []) + sorted(p for p in stage.rglob("*") if p.is_dir())
                for path in dirs:
                    if path.is_symlink() and isinstance(data.entries.get(path.relative_to(stage).as_posix()), _Link):
                        continue
                    if path.is_symlink() or not path.resolve().is_relative_to(stage.resolve()):
                        raise ValueError(f"Linked directory: {path}")
                    name = root.rstrip("/") if path == stage else root + _name(path.relative_to(stage))
                    info = archive.gettarinfo(str(path), name)
                    _tar_metadata(info, epoch, numeric_owner, normalize_modes, executable_mask)
                    archive.addfile(info)
                    expected[name] = None
            for name, source in data.entries.items():
                member = (root + name).rstrip("/")
                if member in expected:
                    raise ValueError(f"Duplicate archive path: {name}")
                expected[member] = None if name.endswith("/") else data.hashes[name]
                if isinstance(source, _Link):
                    info = tarfile.TarInfo(member)
                    info.type, info.mode, info.linkname = tarfile.SYMTYPE, 0o777, source.target
                    links[member] = source.target
                    stream = io.BytesIO()
                elif isinstance(source, bytes):
                    info = tarfile.TarInfo(root + name)
                    if name.endswith("/"):
                        info.type, info.mode = tarfile.DIRTYPE, 0o755
                    info.size = len(source)
                    stream = io.BytesIO(source)
                else:
                    info = archive.gettarinfo(str(source), root + name)
                    if not info.isfile():
                        raise ValueError(f"Expected regular file: {name}")
                    stream = source.open("rb")
                with stream:
                    _tar_metadata(info, epoch, numeric_owner, normalize_modes, executable_mask)
                    archive.addfile(info, stream)

        with _gzip_payload(pending, preamble) as gz, tarfile.open(fileobj=gz, mode="r|") as archive:
            for member in archive:
                if member.name not in expected:
                    raise ValueError(f"Unexpected archive member: {member.name}")
                digest = expected.pop(member.name)
                if member.name in links:
                    if (not member.issym() or member.linkname != links[member.name]
                            or hashlib.sha256(member.linkname.encode()).hexdigest() != digest):
                        raise ValueError(f"Archive link differs: {member.name}")
                    continue
                if digest is None and member.isdir():
                    continue
                if not member.isfile() or digest is None:
                    raise ValueError(f"Wrong archive member type: {member.name}")
                with archive.extractfile(member) as stream:
                    if _digest(stream) != digest:
                        raise ValueError(f"Archive content differs: {member.name}")
            while gz.read(1024 * 1024):  # Validate the gzip trailer too.
                pass
            if expected:
                raise ValueError(f"Missing archive member: {next(iter(expected))}")


@contextmanager
def _gzip_payload(path, preamble):
    with path.open("rb") as raw:
        if raw.read(len(preamble)) != preamble:
            raise ValueError("Archive preamble differs")
        with gzip.GzipFile(fileobj=raw, mode="rb") as stream:
            yield stream


def _tar_metadata(info, epoch, numeric_owner, normalize_modes, executable_mask):
    if normalize_modes and not info.issym():
        info.mode = 0o755 if info.isdir() or info.mode & executable_mask else 0o644
    if epoch is not None or numeric_owner:
        info.uid = info.gid = 0
        info.uname = info.gname = ""
    if epoch is not None:
        info.mtime = epoch


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--prefix", default="")
    parser.add_argument("--level", type=int)
    recomp_closure.add_arguments(parser)
    args = parser.parse_args()
    write_zip(args.stage, args.output, prefix=args.prefix, level=args.level, **recomp_closure.options(args))
