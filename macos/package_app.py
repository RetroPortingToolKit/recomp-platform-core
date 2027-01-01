"""Package an already-built macOS executable and optional launcher as an app."""
import argparse
from pathlib import Path
import plistlib
import shutil
import subprocess
import tempfile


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
    info = {
        "CFBundleName": name,
        "CFBundleDisplayName": name,
        "CFBundleIdentifier": args.identifier,
        "CFBundleExecutable": name if args.launcher else binary.name,
        "CFBundlePackageType": "APPL",
        "CFBundleVersion": args.version,
        "CFBundleShortVersionString": args.version,
        "LSMinimumSystemVersion": args.minimum,
        "NSHighResolutionCapable": True,
    }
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
        with (contents / "Info.plist").open("wb") as stream:
            plistlib.dump(info, stream)
        subprocess.run(["dylibbundler", "-od", "-b", "-x", executable,
                        "-d", frameworks, "-p", "@executable_path/../Frameworks"], check=True)
        subprocess.run(["codesign", "--force", "--deep", "--sign", "-", staged], check=True)
        subprocess.run(["codesign", "--verify", "--deep", "--strict", staged], check=True)
        staged.rename(app)
    if args.dmg:
        args.dmg.parent.mkdir(parents=True, exist_ok=True)
        if shutil.which("create-dmg"):
            result = subprocess.run(["create-dmg", "--volname", name, "--app-drop-link",
                                     "420", "180", args.dmg, app])
            if result.returncode == 0:
                return
        subprocess.run(["hdiutil", "create", "-volname", name, "-srcfolder", app,
                        "-ov", "-format", "UDZO", args.dmg], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--app", required=True, type=Path)
    parser.add_argument("--identifier", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--minimum", default="11.0")
    parser.add_argument("--launcher", type=Path)
    parser.add_argument("--resource", action="append", default=[], type=Path)
    parser.add_argument("--dmg", type=Path)
    bundle(parser.parse_args())
