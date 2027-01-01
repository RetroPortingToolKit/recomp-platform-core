"""Read native title declarations and install a data-driven CMake entry point."""
import argparse
import json
from pathlib import Path


def project_file(root, name):
    """Resolve a declared file within the title, including a selected variant."""
    base = Path(root).resolve()
    path = (base / name).resolve()
    if path == base or not path.is_relative_to(base):
        raise ValueError(f"Project file must be inside {base}: {name}")
    return path


def read_manifest(path, *, format=None, optional=False):
    """The engine owns its schema, version and validation of individual fields."""
    path = Path(path)
    if optional and not path.exists():
        return {}
    kind = (format or path.suffix.lstrip(".")).lower()
    text = path.read_text(encoding="utf-8-sig")
    if kind == "json":
        result = json.loads(text)
    elif kind == "toml":
        import tomllib
        result = tomllib.loads(text)
    else:
        raise ValueError(f"Unsupported project format: {kind}")
    if not isinstance(result, dict):
        raise ValueError(f"Expected a project object in {path}")
    return result


def project_data(root, default, *, variant=None, optional=False):
    """A legacy fallback applies only when no explicit variant was requested."""
    return read_manifest(project_file(root, variant or default),
                         format=Path(default).suffix.lstrip("."),
                         optional=optional and not variant)


def checkout(root, relative, override=None):
    """A development override may be outside the title. Do not guess between pins."""
    if override is not None:
        return Path(override).resolve()
    relative = Path(relative)
    if not relative.parts or relative.anchor or ".." in relative.parts:
        raise ValueError(f"Invalid checkout path: {relative}")
    return (Path(root) / relative).resolve()


def install_entry(root, template, *, replacements=None):
    """Install an engine CMake entry once. Existing project files are never replaced."""
    source = Path(template).read_text(encoding="utf-8")
    for old, new in (replacements or {}).items():
        if old not in source:
            raise ValueError(f"Missing template field: {old}")
        source = source.replace(old, new)
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    target = root / "CMakeLists.txt"
    with target.open("x", encoding="utf-8", newline="\n") as output:
        output.write(source)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--template", type=Path, required=True)
    args = parser.parse_args()
    print(install_entry(args.root, args.template))
