"""Deploy native executables and package staged Linux AppDirs with pinned tools."""
import argparse
import errno
import os
import shutil
import subprocess
import tempfile
import urllib.request
import hashlib
from pathlib import Path
import struct
import sys

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from recomp_build import job_count


def extract(source, expected, size):
    blob = source.read_bytes()
    if hashlib.sha256(blob).hexdigest() != expected:
        raise ValueError('AppImage tool differs from its pinned hash')
    if not 64 <= size < len(blob) or blob[:6] != b'\x7fELF\x02\x01':
        raise ValueError('Expected the pinned little-endian ELF64 runtime')
    runtime = bytearray(blob[:size])
    table = struct.unpack_from('<Q', runtime, 40)[0]
    stride, count, strings = struct.unpack_from('<HHH', runtime, 58)
    if stride < 64 or strings >= count or table + stride * count > size:
        raise ValueError('Invalid runtime section table')
    rows = [struct.unpack_from('<IIQQQQIIQQ', runtime, table + i * stride) for i in range(count)]
    names_offset, names_size = rows[strings][4:6]
    if names_offset + names_size > size:
        raise ValueError('Invalid runtime section names')
    names = runtime[names_offset:names_offset + names_size]
    for row in rows:
        if row[0] >= len(names):
            raise ValueError('Invalid runtime section name')
        name = names[row[0]:].split(b'\0', 1)[0]
        if name in (b'.upd_info', b'.sha256_sig', b'.sig_key', b'.digest_md5'):
            offset, length = row[4:6]
            if offset + length > size:
                raise ValueError('Invalid runtime metadata section')
            runtime[offset:offset + length] = bytes(length)
    return runtime


# Keep the tool and its digest together. The packer never chooses a runtime
# from the network. Consumers can provide their own pinned type-2 runtime.
APPIMAGETOOL = (
    "appimagetool-x86_64.AppImage",
    "https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage",
    "ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0",
)
LINUXDEPLOY = (
    "linuxdeploy-x86_64.AppImage",
    "https://github.com/linuxdeploy/linuxdeploy/releases/download/1-alpha-20251107-1/linuxdeploy-x86_64.AppImage",
    "c20cd71e3a4e3b80c3483cef793cda3f4e990aca14014d23c544ca3ce1270b4d",
)


def fetch(cache, spec):
    name, url, digest = spec
    if not name or Path(name).name != name or name in (".", ".."):
        raise ValueError("Expected one tool filename")
    path = cache / name

    def matches(candidate):
        return hashlib.sha256(candidate.read_bytes()).hexdigest() == digest

    if not path.is_file() or not matches(path):
        cache.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cache) as folder:
            partial = Path(folder) / name
            print(f"Fetching {url}", flush=True)
            with urllib.request.urlopen(url) as response, partial.open("wb") as out:
                shutil.copyfileobj(response, out)
            if not matches(partial):
                raise ValueError(f"SHA-256 mismatch for {name}")
            partial.replace(path)
    path.chmod(0o755)
    return path.resolve()


def embedded_runtime(tool, output):
    """Keep the original type-2 runtime bytes for architectures with pinned notices."""
    offset = int(subprocess.check_output([tool, "--appimage-offset"], text=True).strip())
    if not 4096 <= offset < tool.stat().st_size:
        raise ValueError("Invalid AppImage build-tool runtime")
    with tool.open("rb") as source:
        prefix = source.read(offset)
    if not prefix.startswith(b"\x7fELF"):
        raise ValueError("Invalid AppImage build-tool runtime")
    output.write_bytes(prefix)
    return output


def deploy_command(tool, appdir, executables=(), libraries=(), desktop=None, icon=None):
    cmd = [tool, "--appimage-extract-and-run", "--appdir", appdir.resolve()]
    for binary in executables:
        cmd.extend(["--executable", binary.resolve()])
    for library in libraries:
        cmd.extend(["--library", library.absolute()])
    if desktop:
        cmd.extend(["--desktop-file", desktop.resolve()])
    if icon:
        cmd.extend(["--icon-file", icon.resolve()])
    return cmd


def pack_command(packer, loader, appdir, output, *, no_appstream=False, processors=None,
                 extract_flag=True):
    command = [packer]
    if extract_flag:
        command.append("--appimage-extract-and-run")
    command.extend(["--runtime-file", loader])
    if no_appstream:
        command.append("--no-appstream")
    if processors is not None or os.environ.get("CMAKE_BUILD_PARALLEL_LEVEL"):
        processors = job_count(processors)
        command.extend(["--mksquashfs-opt", "-processors", "--mksquashfs-opt", str(processors)])
    return [*command, appdir.resolve(), output.resolve()]


def verify_image(image, loader):
    """Check the ELF identity and SquashFS boundary before publishing the file."""
    with Path(loader).open("rb") as src, Path(image).open("rb") as result:
        header = src.read(20)
        actual = result.read(20)
        if (len(header) < 20 or header[:4] != b"\x7fELF" or
                header[:7] != actual[:7] or header[16:] != actual[16:]):
            raise ValueError("AppImage does not match the selected runtime architecture")
        result.seek(Path(loader).stat().st_size)
        if result.read(4) != b"hsqs":
            raise ValueError("Missing SquashFS after the selected runtime")


def _check_launcher(appdir):
    launcher = Path(appdir) / "AppRun"
    if not launcher.is_file() or not os.access(launcher, os.X_OK):
        raise ValueError(f"Missing executable AppRun in {appdir}")


def pack_appdir(packer, loader, appdir, output, *, no_appstream=False, processors=None,
                extract_flag=True, env=None, cwd=None, log=None, replace=False):
    """Use the engine's pinned loader, environment and optional bounded processor count."""
    output = Path(output).absolute()
    if output.is_symlink() or (output.exists() and not replace):
        raise FileExistsError(output)
    _check_launcher(appdir)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as work:
        pending = Path(work) / output.name
        command = pack_command(Path(packer).resolve(), Path(loader).resolve(), Path(appdir), pending,
                               no_appstream=no_appstream, processors=processors,
                               extract_flag=extract_flag)
        if log is None:
            subprocess.run(command, env=env, cwd=cwd, check=True)
        else:
            with Path(log).open("wb") as stream:
                subprocess.run(command, env=env, cwd=cwd, check=True,
                               stdout=stream, stderr=subprocess.STDOUT)
        verify_image(pending, loader)
        pending.chmod(0o755)
        if replace:
            pending.replace(output)
        else:
            # A link gives atomic, no-clobber publication on native filesystems.
            # Some removable media and shared mounts cannot create hard links.
            try:
                os.link(pending, output)
            except OSError as error:
                if error.errno not in (errno.EPERM, errno.ENOSYS, errno.ENOTSUP):
                    raise
                with output.open("xb") as target:
                    try:
                        with pending.open("rb") as source:
                            shutil.copyfileobj(source, target)
                        target.flush()
                        output.chmod(0o755)
                    except BaseException:
                        output.unlink()
                        raise


def package(cache, appdir, output, runtime=None, no_appstream=False, processors=None):
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    _check_launcher(appdir)
    packer = fetch(cache, APPIMAGETOOL)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache) as folder:
        if runtime:
            loader = fetch(cache, runtime)
        else:
            size = int(subprocess.check_output([packer, "--appimage-offset"], text=True))
            loader = Path(folder) / "runtime-x86_64"
            loader.write_bytes(extract(packer, APPIMAGETOOL[2], size))
        pack_appdir(packer, loader, appdir, output, no_appstream=no_appstream, processors=processors,
                    env={**os.environ, "ARCH": "x86_64"})


def build_squashfs(root, partial, loader, scratch, *, processors=None):
    """Compose a deterministic zstd AppImage from a checked AppDir and pinned runtime."""
    packer = shutil.which("mksquashfs")
    if not packer:
        raise ValueError("Install mksquashfs (squashfs-tools) to write an AppImage")
    partial, loader = Path(partial), Path(loader)
    image = Path(scratch) / 'image.squashfs'
    # Fixed owner and times: the same stage gives the same file.
    subprocess.run([packer, str(root), str(image), '-root-owned', '-noappend', '-no-progress', '-quiet', '-no-xattrs',
                    '-comp', 'zstd', '-Xcompression-level', '19', '-b', '256K', '-mkfs-time', '0', '-all-time', '0',
                    '-processors', str(min(4, os.cpu_count() or 1, job_count(processors, default=4)))], check=True,
                   env={key: value for key, value in os.environ.items() if key != 'SOURCE_DATE_EPOCH'})
    with partial.open('wb') as stream:
        for part in (loader, image):
            with part.open('rb') as source:
                shutil.copyfileobj(source, stream, 1 << 20)
    verify_image(partial, loader)
    partial.chmod(0o755)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", required=True, type=Path)
    commands = parser.add_subparsers(dest="action", required=True)
    deploy = commands.add_parser("deploy")
    deploy.add_argument("--appdir", type=Path, required=True)
    deploy.add_argument("--executable", type=Path, action="append", default=[])
    deploy.add_argument("--library", type=Path, action="append", default=[])
    deploy.add_argument("--desktop-file", type=Path)
    deploy.add_argument("--icon-file", type=Path)
    pack = commands.add_parser("pack")
    pack.add_argument("appdir", type=Path)
    pack.add_argument("output", type=Path)
    pack.add_argument("--runtime", nargs=3, metavar=("FILE", "URL", "SHA256"))
    pack.add_argument("--processors", type=int)
    pack.add_argument("--no-appstream", action="store_true")
    args = parser.parse_args()
    if args.action == "deploy":
        if not args.executable and not args.library:
            parser.error("deploy requires --executable or --library")
        cmd = deploy_command(fetch(args.cache, LINUXDEPLOY), args.appdir, args.executable,
                             args.library, args.desktop_file, args.icon_file)
        subprocess.run(cmd, check=True)
    else:
        package(args.cache, args.appdir, args.output, args.runtime, args.no_appstream, args.processors)


if __name__ == "__main__":
    main()
