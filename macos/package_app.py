"""Package an already-built macOS executable and optional launcher as an app."""
import argparse
from pathlib import Path
import plistlib
import shutil
import subprocess
import tempfile


def bundle_info(name, identifier, executable, version, minimum=None):
    info = {
        "CFBundleName": name,
        "CFBundleDisplayName": name,
        "CFBundleIdentifier": identifier,
        "CFBundleExecutable": executable,
        "CFBundlePackageType": "APPL",
        "CFBundleVersion": version,
        "CFBundleShortVersionString": version,
        "NSHighResolutionCapable": True,
    }
    if minimum is not None:
        info["LSMinimumSystemVersion"] = minimum
    return info


def write_bundle_info(app, name, identifier, executable, version, minimum=None, *, extra=None):
    """Share plist escaping and version fields, preserving engine-specific keys."""
    info = bundle_info(name, identifier, executable, version, minimum)
    if extra:
        info.update(extra)
    with (Path(app) / "Contents/Info.plist").open("wb") as stream:
        plistlib.dump(info, stream)


def bundle_libraries(executable, frameworks, *, overwrite=True):
    subprocess.run(["dylibbundler", "-od" if overwrite else "-cd", "-b", "-x", executable,
                    "-d", frameworks, "-p", "@executable_path/../Frameworks"], check=True)


def bundle(args):
    binary = args.binary.resolve(strict=True)
    app = args.app.resolve()
    if app.suffix != ".app" or app.exists():
        raise ValueError(f"Expected an unused .app destination: {app}")
    if args.dmg and args.dmg.exists():
        raise FileExistsError(args.dmg)
    name = app.stem
    if args.launcher and name.casefold() == binary.name.casefold():
        raise ValueError("Launcher and game must use distinct names")
    app.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=app.parent) as work:
        staged = Path(work) / app.name
        contents = staged / "Contents"
        programs = contents / "MacOS"
        frameworks = contents / "Frameworks"
        resources = contents / "Resources"
        for directory in (programs, frameworks, resources):
            directory.mkdir(parents=True)
        executable = programs / binary.name
        shutil.copy2(binary, executable)
        executable.chmod(0o755)
        if args.launcher:
            shutil.copy2(args.launcher, programs / name)
            (programs / name).chmod(0o755)
        for item in args.resource:
            target = resources / item.name
            if target.exists():
                raise FileExistsError(target)
            if item.is_dir():
                shutil.copytree(item, target)
            else:
                shutil.copy2(item, target)
        write_bundle_info(staged, name, args.identifier, name if args.launcher else binary.name,
                          args.version, args.minimum)
        bundle_libraries(executable, frameworks)
        sign_app(staged)
        staged.rename(app)
    create_disk_image(app, args.dmg)


def sign_app(app, binaries=(), *, shallow=False):
    for binary in binaries:
        subprocess.run(["codesign", "--force", "--sign", "-", binary], check=True)
    depth = [] if shallow else ["--deep"]
    strict = [] if shallow else ["--strict"]
    subprocess.run(["codesign", "--force", *depth, "--sign", "-", app], check=True)
    subprocess.run(["codesign", "--verify", "--deep", *strict, app], check=True)


def create_disk_image(app, dmg):
    name = app.stem
    if dmg:
        dmg.parent.mkdir(parents=True, exist_ok=True)
        if shutil.which("create-dmg"):
            result = subprocess.run(["create-dmg", "--volname", name, "--app-drop-link",
                                     "420", "180", dmg, app])
            if result.returncode == 0:
                return
        subprocess.run(["hdiutil", "create", "-volname", name, "-srcfolder", app,
                        "-ov", "-format", "UDZO", dmg], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--sign-existing", action="store_true")
    mode.add_argument("--write-plist", action="store_true")
    mode.add_argument("--relocate", action="store_true")
    parser.add_argument("--name")
    parser.add_argument("--executable")
    parser.add_argument("--shallow", action="store_true")
    parser.add_argument("--app", required=True, type=Path)
    parser.add_argument("--identifier")
    parser.add_argument("--version")
    parser.add_argument("--minimum", default="11.0")
    parser.add_argument("--launcher", type=Path)
    parser.add_argument("--resource", action="append", default=[], type=Path)
    parser.add_argument("--dmg", type=Path)
    args = parser.parse_args()
    if args.shallow and not args.sign_existing:
        parser.error("--shallow requires --sign-existing")
    if args.write_plist:
        if not (args.identifier and args.version and args.executable):
            parser.error("--write-plist requires --identifier, --version and --executable")
        write_bundle_info(args.app, args.name or args.app.stem, args.identifier,
                          args.executable, args.version, args.minimum)
    elif args.relocate:
        if not args.binary:
            parser.error("--relocate requires --binary")
        bundle_libraries(args.binary, args.app / "Contents/Frameworks")
    elif args.sign_existing:
        if args.dmg and args.dmg.exists():
            raise FileExistsError(args.dmg)
        if args.app.suffix != ".app" or not (args.app / "Contents/Info.plist").is_file():
            parser.error("Expected a staged .app bundle")
        sign_app(args.app, [args.binary] if args.binary else [], shallow=args.shallow)
        create_disk_image(args.app, args.dmg)
    elif args.binary and args.identifier and args.version:
        bundle(args)
    else:
        parser.error("Supply --binary, --identifier and --version or --sign-existing")
