"""Create an SD layout from one NRO and explicitly declared runtime inputs."""
import argparse
from pathlib import Path
import shutil
import struct
import tempfile


def check_nro(path):
    size = path.stat().st_size
    with path.open("rb") as src:
        src.seek(16)
        header = src.read(12)
        if len(header) != 12 or header[:4] != b"NRO0":
            raise ValueError("Expected an NRO executable")
        offset = struct.unpack_from("<I", header, 8)[0]
        if offset < 0x80 or offset + 56 > size:
            raise ValueError("Missing NRO asset header")
        src.seek(offset)
        magic, version, *parts = struct.unpack("<4sI6Q", src.read(56))
        if magic != b"ASET" or version != 0 or parts[3] != 0x4000:
            raise ValueError("Expected NRO application metadata")
        end = 56
        for start, length in sorted(zip(parts[::2], parts[1::2])):
            if not length:
                continue
            if start < end or offset + start + length > size:
                raise ValueError("Invalid or overlapping NRO asset range")
            end = start + length


def stage(nro, output, assets, licenses, docs=None):
    check_nro(nro)
    if nro.suffix.lower() != ".nro" or nro.stem in (".", ".."):
        raise ValueError("Specify a named .nro file")
    root = output / "switch"
    dest = root / nro.stem
    if dest.exists():
        raise FileExistsError(f"Use a new staging folder to preserve {dest}")
    directories = {"assets": assets, "licenses": licenses}
    if docs is not None:
        directories["docs"] = docs
    for source in directories.values():
        if not source.is_dir() or not any(source.iterdir()):
            raise ValueError(f"Missing or empty runtime directory {source}")
        if root.resolve().is_relative_to(source.resolve()):
            raise ValueError("Staging must be outside the input directories")
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        folder = Path(tmp) / nro.stem
        folder.mkdir()
        shutil.copyfile(nro, folder / nro.name)
        for name, source in directories.items():
            shutil.copytree(source, folder / name)
        shutil.copyfile(Path(__file__).resolve().parents[1] / "LICENSE",
                        folder / "licenses" / "recomp-platform-core.txt")
        folder.rename(dest)
    return dest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("nro", "output", "assets", "licenses", "docs"):
        parser.add_argument("--" + name, type=Path, required=name != "docs")
    print(stage(**vars(parser.parse_args())))
