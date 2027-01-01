"""Create a verified ZIP from an engine's finished player stage."""
import argparse
import hashlib
import shutil
import stat
import time
from pathlib import Path, PurePosixPath
import zipfile


def _name(value):
    name = str(value).replace("\\", "/")
    part = PurePosixPath(name)
    if not part.parts or part.is_absolute() or ".." in part.parts or ":" in name:
        raise ValueError(f"Invalid archive path: {value}")
    return part.as_posix()


def write_zip(stage, output, *, prefix="", level=None, exclusive=True, hashes=None, files=None, epoch=None):
    """Preserve caller order and compression. Read back the final member names and contents."""
    stage = Path(stage)
    if files is None:
        files = hashes if hashes is not None else (
            p.relative_to(stage) for p in stage.rglob("*") if p.is_file())
    names = [_name(path) for path in files]
    if len(set(names)) != len(names):
        raise ValueError("Duplicate archive path")
    if hashes is not None and set(hashes) != set(names):
        raise ValueError("Archive inputs differ from the staged manifest")
    entries = {name: stage / name for name in names}
    write_entries(output, entries, exclusive=exclusive, level=level, hashes=hashes, prefix=prefix, epoch=epoch)


def write_mapped_zip(output, files, extras, *, level=6, exclusive=True, strict_timestamps=True):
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
                  strict_timestamps=strict_timestamps)


def write_entries(output, entries, *, level=None, exclusive=True, prefix="", info_factory=None,
                  strict_timestamps=True, hashes=None, epoch=None):
    """Write ordered Path or bytes entries. Verify names, CRCs and optional source hashes."""
    root = _name(prefix) + "/" if prefix else ""
    names, seen = [], set()
    pairs = entries.items() if hasattr(entries, "items") else entries
    with zipfile.ZipFile(output, "x" if exclusive else "w", zipfile.ZIP_DEFLATED,
                         compresslevel=level, strict_timestamps=strict_timestamps) as archive:
        for key, source in pairs:
            name = _name(key)
            if str(key).endswith("/"):
                name += "/"
            if name in seen:
                raise ValueError(f"Duplicate archive path: {name}")
            seen.add(name)
            names.append(name)
            if epoch is not None:
                if isinstance(source, bytes) or info_factory is not None:
                    raise ValueError("Epoch mode requires plain file entries")
                mode = 0o755 if Path(source).stat().st_mode & stat.S_IXUSR else 0o644
                info = zipfile.ZipInfo(root + name, time.gmtime(epoch)[:6])
                info.create_system = 3
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = (stat.S_IFREG | mode) << 16
                with Path(source).open("rb") as src, archive.open(info, "w", force_zip64=True) as dst:
                    shutil.copyfileobj(src, dst)
            elif info_factory is not None:
                info = info_factory(root + name, source)
                if isinstance(source, bytes):
                    archive.writestr(info, source, compresslevel=level)
                else:
                    with Path(source).open("rb") as src, archive.open(info, "w") as dst:
                        shutil.copyfileobj(src, dst)
            elif isinstance(source, bytes):
                archive.writestr(root + name, source)
            else:
                archive.write(source, root + name)
    with zipfile.ZipFile(output) as archive:
        if archive.namelist() != [root + name for name in names]:
            raise ValueError("Archive member list changed")
        for name in names:
            with archive.open(root + name) as stream:
                digest = hashlib.sha256() if hashes is not None else None
                while block := stream.read(1024 * 1024):
                    if digest is not None:
                        digest.update(block)
            if digest is not None and digest.hexdigest() != hashes[name]:
                raise ValueError(f"Archive content differs: {name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--prefix", default="")
    parser.add_argument("--level", type=int)
    args = parser.parse_args()
    write_zip(args.stage, args.output, prefix=args.prefix, level=args.level)
