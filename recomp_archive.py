"""Create a verified ZIP from an engine's finished player stage."""
import argparse
import hashlib
from pathlib import Path, PurePosixPath
import zipfile


def _name(value):
    name = str(value).replace("\\", "/")
    part = PurePosixPath(name)
    if not part.parts or part.is_absolute() or ".." in part.parts or ":" in name:
        raise ValueError(f"Invalid archive path: {value}")
    return part.as_posix()


def write_zip(stage, output, *, prefix="", level=None, exclusive=True, hashes=None, files=None):
    """Preserve caller order and compression. Read back the final member names and contents."""
    stage = Path(stage)
    root = _name(prefix) + "/" if prefix else ""
    if files is None:
        files = hashes if hashes is not None else (
            p.relative_to(stage) for p in stage.rglob("*") if p.is_file())
    names = [_name(path) for path in files]
    if len(set(names)) != len(names):
        raise ValueError("Duplicate archive path")
    if hashes is not None and set(hashes) != set(names):
        raise ValueError("Archive inputs differ from the staged manifest")
    with zipfile.ZipFile(output, "x" if exclusive else "w", zipfile.ZIP_DEFLATED,
                         compresslevel=level) as archive:
        for name in names:
            archive.write(stage / name, root + name)
    with zipfile.ZipFile(output) as archive:
        if archive.namelist() != [root + name for name in names]:
            raise ValueError("Archive member list changed")
        for name in names:
            with archive.open(root + name) as stream:
                digest = hashlib.sha256()
                while block := stream.read(1024 * 1024):
                    digest.update(block)
            if hashes is not None and digest.hexdigest() != hashes[name]:
                raise ValueError(f"Archive content differs: {name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--prefix", default="")
    parser.add_argument("--level", type=int)
    args = parser.parse_args()
    write_zip(args.stage, args.output, prefix=args.prefix, level=args.level)
