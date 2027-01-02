"""python -m unittest discover tests: the package check and every writer that runs it."""
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import recomp_archive
import recomp_closure
from linux import appimage
from programs import elf, pe
from recomp_closure import PackageError, check_package

LIBC = {"libc.so.6": ["GLIBC_2.2.5", "GLIBC_2.35"]}
NEW = {"libc.so.6": ["GLIBC_2.38"]}


class Check(unittest.TestCase):
    def refused(self, entries, *texts, **options):
        with self.assertRaises(PackageError) as caught:
            check_package(entries, **options)
        for text in texts:
            self.assertIn(text, str(caught.exception))
        return str(caught.exception)


class Windows(Check):
    def test_complete(self):
        result = check_package({"Game.exe": pe("KERNEL32.dll", "api-ms-win-crt-heap-l1-1-0.dll", "SDL2.dll"),
                                "sdl2.DLL": pe("user32.dll", "zlib1.dll", dll=True), "zlib1.dll": pe(dll=True)})
        self.assertEqual(result, dict(windows=3, linux=0, glibc=None))

    def test_missing_names_the_file_and_the_library(self):
        self.refused({"Game.exe": pe("SDL2.dll", "zlib1.dll"), "SDL2.dll": pe(dll=True)}, "Game.exe: needs zlib1.dll")

    def test_chain(self):
        text = self.refused({"Game.exe": pe("a.dll"), "a.dll": pe("b.dll", dll=True), "b.dll": pe("c.dll", dll=True)},
                            "b.dll: needs c.dll")
        self.assertNotIn("Game.exe", text)

    def test_programs_are_found_by_content(self):
        self.refused({"data/helper.bin": pe("gone.dll")}, "data/helper.bin: needs gone.dll")

    def test_wrong_folder(self):
        self.refused({"Game.exe": pe("a.dll"), "lib/a.dll": pe(dll=True)}, "the package has it only as lib/a.dll (x64)")
        self.refused({"Game.exe": pe(), "a.dll": pe(dll=True), "tools/helper.exe": pe("a.dll")}, "tools/helper.exe")

    def test_wrong_machine(self):
        self.refused({"Game.exe": pe("a.dll"), "a.dll": pe(dll=True, machine=0x14C)}, "only as a.dll (x86)")

    def test_plugin_uses_the_folder_of_its_program(self):
        check_package({"Game.exe": pe(), "a.dll": pe(dll=True), "mods/x/plugin.dll": pe("a.dll", dll=True)})

    def test_python_folders(self):
        check_package({"tool/tool.exe": pe(), "tool/_internal/python312.dll": pe("VCRUNTIME140.dll", dll=True),
                       "tool/_internal/VCRUNTIME140.dll": pe(dll=True),
                       "tool/_internal/numpy/core/m.pyd": pe("python312.dll", "blas.dll", dll=True),
                       "tool/_internal/numpy.libs/blas.dll": pe("VCRUNTIME140.dll", dll=True)})

    def test_this_computer_does_not_count(self):
        # A Visual C++ runtime, and a name that only a build computer's System32 has.
        with tempfile.TemporaryDirectory() as root, mock.patch.dict(os.environ, SystemRoot=root, PATH=root):
            (Path(root) / "System32").mkdir()
            for name in ("VCRUNTIME140.dll", "vendor.dll"):
                (Path(root) / "System32" / name).write_bytes(pe(dll=True))
                (Path(root) / name).write_bytes(pe(dll=True))
                self.refused({"Game.exe": pe(name)}, f"needs {name}")

    def test_player_supplied(self):
        game = {"Game.exe": pe("vulkan-1.dll")}
        self.refused(game, "vulkan-1.dll")
        check_package(game, player_supplied={"Vulkan-1.dll": "installed with the graphics driver"})
        for bad in ({"vulkan-1.dll": ""}, {"*.dll": "all"}, {"": "none"}):
            with self.assertRaisesRegex(ValueError, "Name one library"):
                check_package(game, player_supplied=bad)

    def test_opened_first(self):
        game = {"Game.exe": pe(), "title/core/core.dll": pe(dll=True), "title/game/game.dll": pe("Core.dll", dll=True)}
        self.refused(game, "title/game/game.dll: needs Core.dll", "only as title/core/core.dll")
        check_package(game, opened_first=["title/core/core.dll"])
        self.refused({**game, "title/core/core.dll": pe(dll=True, machine=0x14C)}, "needs Core.dll",
                     opened_first=["title/core/core.dll"])
        self.refused(game, "Not a library of the package: core.dll", opened_first=["core.dll"])
        # The program itself cannot start with a library that is opened later.
        self.refused({**game, "Game.exe": pe("core.dll")}, "Game.exe: needs core.dll",
                     opened_first=["title/core/core.dll"])
        game = {"Game": elf(main=True), "title/core/core.so": elf(), "title/game/game.so": elf("core.so")}
        self.refused(game, "title/game/game.so: needs core.so")
        check_package(game, opened_first=["title/core/core.so"])
        self.refused({**game, "Game": elf("core.so", main=True)}, "Game: needs core.so",
                     opened_first=["title/core/core.so"])

    def test_damaged(self):
        self.refused({"Game.exe": pe("a.dll")[:0x3F0]}, "Game.exe: cannot read this program")
        good = pe("a.dll", dll=True)
        # signature, header size, program kind, directory count, import table, import name
        for offset, value in ((0x42, 1), (0x54, 64), (0x58, 0x10B), (0x58, 0x999), (0xC4, 17), (0xD0, 0x9000),
                              (0x40C, 0x9000), (0x40C, 0)):
            data = bytearray(good)
            struct.pack_into("<I" if offset > 0x58 else "<H", data, offset, value)
            self.refused({"mod.dll": bytes(data), "a.dll": pe(dll=True)}, "mod.dll: cannot read this program")
        check_package({"old.dll": good[:0x40] + b"NE" + bytes(0x400)})  # 16-bit Windows


class Linux(Check):
    def test_complete(self):
        game = elf("libc.so.6", "libSDL2-2.0.so.0", "libGL.so.1", main=True, runpath="$ORIGIN/../lib", versions=LIBC)
        sdl = elf("libsamplerate.so.0", soname="libSDL2-2.0.so.0", runpath="${ORIGIN}")
        result = check_package({"usr/bin/game": game, "usr/lib/libSDL2-2.0.so.0.1": sdl,
                                "usr/lib/libSDL2-2.0.so.0": "libSDL2-2.0.so.0.1",
                                "usr/lib/libsamplerate.so.0": elf(soname="libsamplerate.so.0")})
        self.assertEqual(result, dict(windows=0, linux=3, glibc="2.35"))

    def test_a_library_that_not_every_desktop_has(self):
        game = elf("libc.so.6", "libOpenGL.so.0", main=True, runpath="$ORIGIN")
        self.refused({"game": game}, "game: needs libOpenGL.so.0", "link libGL.so.1")
        self.refused({"game": game, "libOpenGL.so.0": elf("libGLdispatch.so.0")}, "game: needs libOpenGL.so.0")

    def test_missing_and_chain(self):
        files = {"game": elf("liba.so", main=True, runpath="$ORIGIN"), "liba.so": elf("libb.so", runpath="$ORIGIN")}
        self.refused(files, "liba.so: needs libb.so")
        del files["liba.so"]
        self.refused(files, "game: needs liba.so")

    def test_search_path(self):
        library = {"lib/liba.so": elf()}
        for path in ({}, dict(runpath="$ORIGIN/lbi"), dict(runpath="/usr/lib/game"), dict(runpath="lib")):
            self.refused({"game": elf("liba.so", main=True, **path), **library}, "only as lib/liba.so (x64)")
        check_package({"game": elf("liba.so", main=True, rpath="/opt/x:$ORIGIN/lib"), **library})
        self.refused({"game": elf("liba.so", main=True, rpath="$ORIGIN/lib", runpath="$ORIGIN"), **library}, "liba.so")

    def test_rpath_reaches_the_libraries_of_a_library_and_runpath_does_not(self):
        libraries = {"lib/liba.so": elf("libb.so"), "lib/libb.so": elf()}
        check_package({"game": elf("liba.so", main=True, rpath="$ORIGIN/lib"), **libraries})
        self.refused({"game": elf("liba.so", main=True, runpath="$ORIGIN/lib"), **libraries}, "lib/liba.so: needs libb.so")

    def test_a_library_already_loaded_is_found_by_its_own_name(self):
        check_package({"game": elf("liba.so", "libb.so", main=True, runpath="$ORIGIN/lib"),
                       "lib/liba.so": elf("libb.so.1"), "lib/libb.so": elf(soname="libb.so.1")} | {"lib/libb.so.1": "libb.so"})
        check_package({"game": elf("libb.so", "liba.so", main=True, runpath="$ORIGIN/lib"),
                       "lib/libb.so": elf(soname="libb.so.1"), "lib/liba.so": elf("libb.so.1")})

    def test_start_script(self):
        files = {"usr/bin/game": elf("liba.so", main=True), "usr/lib/liba.so": elf()}
        self.refused(files, "liba.so")
        for folder in (b'"${HERE}/usr/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"', b'$HERE/usr/lib', b'"$(dirname "$0")/usr/lib"'):
            check_package({**files, "AppRun": b"#!/bin/sh\nexport LD_LIBRARY_PATH=" + folder + b"\nexec usr/bin/game\n"})
        self.refused({**files, "AppRun": b"#!/bin/sh\n# LD_LIBRARY_PATH=$HERE/usr/lib\n"}, "liba.so")

    def test_pyinstaller(self):
        files = {"tool/tool": elf(main=True), "tool/_internal/python3.12/lib-dynload/_ctypes.so": elf("libffi.so.8"),
                 "tool/_internal/libffi.so.8": elf()}
        self.refused(files, "_ctypes.so: needs libffi.so.8")
        check_package({**files, "tool/_internal/base_library.zip": b"PK"})

    def test_plugin(self):
        game = {"game": elf("libz2.so", main=True, runpath="$ORIGIN/lib"), "lib/libz2.so": elf(soname="libz2.so")}
        check_package({**game, "plugins/p.so": elf("libz2.so", "libown.so"), "plugins/libown.so": elf()})
        self.refused({**game, "plugins/p.so": elf("libgone.so")}, "plugins/p.so: needs libgone.so")

    def test_floor(self):
        for versions, text in ((NEW, "GLIBC_2.38, newer than the declared GLIBC 2.35"),
                               ({"libc.so.6": ["GLIBC_2.34", "GLIBC_ABI_DT_RELR"]}, "GLIBC_ABI_DT_RELR"),
                               ({"libstdc++.so.6": ["GLIBCXX_3.4.32"]}, "GLIBCXX_3.4.32"),
                               ({"libstdc++.so.6": ["CXXABI_1.3.15"]}, "CXXABI_1.3.15"),
                               ({"libgcc_s.so.1": ["GCC_14.0.0"]}, "GCC_14.0.0")):
            self.refused({"Game": elf(*versions, main=True, versions=versions)}, f"Game: needs {text}")
        game = {"Game": elf("libc.so.6", main=True, versions=NEW)}
        self.assertEqual(check_package(game, linux_floor={"GLIBC": "2.38"})["glibc"], "2.38")
        self.refused({"Game": elf(main=True, versions=LIBC)}, "2.31", linux_floor={"GLIBC": "2.31"})
        with self.assertRaisesRegex(ValueError, "Unknown version family"):
            check_package(game, linux_floor={"glibc": "2.38"})

    def test_floor_of_a_library_in_the_package(self):
        game = elf("libstdc++.so.6", main=True, runpath="$ORIGIN", versions={"libstdc++.so.6": ["GLIBCXX_3.4.33"]})
        self.refused({"Game": game}, "GLIBCXX_3.4.33")
        check_package({"Game": game, "libstdc++.so.6": elf(soname="libstdc++.so.6")})
        self.refused({"Game": game, "libstdc++.so.6": elf(versions=NEW)}, "libstdc++.so.6: needs GLIBC_2.38")


class Untouched(Check):
    def test_console_and_data_packages(self):
        big_endian = bytearray(elf("libgone.so", main=True))
        big_endian[5] = 2
        android = elf("libgone.so", "liblog.so", machine=40)
        result = check_package({"README.md": b"text", "boot.bin": b"MZ", "dos.exe": b"MZ" + bytes(80),
                                "notes.dat": b"\x7fELF" + bytes(8), "wiiu.elf": bytes(big_endian),
                                "app.so": android, "ps4.elf": elf("libgone.so", system=9),
                                "efi.efi": pe("gone.dll", subsystem=10), "default.exe": pe("gone.dll", subsystem=14)})
        self.assertEqual(result, dict(windows=0, linux=0, glibc=None))


class Writers(Check):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.stage = self.root / "stage"
        self.stage.mkdir()
        self.out = self.root / "out"

    def both(self, write, name, good, bad):
        """The writer refuses bad before it creates anything, and accepts good."""
        (self.stage / name).write_bytes(bad)
        with self.assertRaisesRegex(Exception, "gone"):
            write()
        self.assertFalse(self.out.exists())
        (self.stage / name).write_bytes(good)
        write()
        self.assertTrue(self.out.is_file())

    def test_zip(self):
        self.both(lambda: recomp_archive.write_zip(self.stage, self.out, prefix="Game"), "Game.exe", pe(), pe("gone.dll"))

    def test_mapped_zip(self):
        file = self.stage / "x"
        self.both(lambda: recomp_archive.write_mapped_zip(self.out, [("bin/Game.exe", file)], [("a.txt", "a")]),
                  "x", pe(), pe("gone.dll"))

    def test_entries(self):
        with self.assertRaisesRegex(PackageError, "gone.dll"):
            recomp_archive.write_entries(self.out, {"Game.exe": pe("gone.dll")})
        recomp_archive.write_entries(self.out, {"Game.exe": pe("gone.dll"), "empty/": b""},
                                     player_supplied={"gone.dll": "test"})

    def test_tar(self):
        self.both(lambda: recomp_archive.write_tar_gz(self.out, recomp_archive.stage_payload(self.stage), epoch=0),
                  "game", elf(main=True), elf("libgone.so", main=True))

    def test_command(self):
        (self.stage / "Game.exe").write_bytes(pe("gone.dll"))
        command = [sys.executable, str(ROOT / "recomp_archive.py"), str(self.stage), str(self.out)]
        refused = subprocess.run(command, capture_output=True, text=True)
        self.assertIn("Game.exe: needs gone.dll", refused.stderr)
        self.assertNotEqual(refused.returncode, 0)
        subprocess.run([*command, "--player-supplied", "gone.dll=test"], check=True)

    def test_appimage(self):
        """Both AppImage writers check before they start a packer."""
        run = self.stage / "AppRun"
        run.write_bytes(elf("libgone.so", main=True))
        run.chmod(0o755)
        with mock.patch.object(appimage.subprocess, "run", side_effect=AssertionError("packer started")), \
                mock.patch.object(appimage.shutil, "which", return_value="mksquashfs"):
            with self.assertRaisesRegex(PackageError, "AppRun: needs libgone.so"):
                appimage.pack_appdir(self.root, self.root, self.stage, self.out)
            with self.assertRaisesRegex(PackageError, "AppRun: needs libgone.so"):
                appimage.build_squashfs(self.stage, self.out, self.root, self.root)
            run.write_bytes(elf(main=True))
            with self.assertRaisesRegex(AssertionError, "packer started"):
                appimage.pack_appdir(self.root, self.root, self.stage, self.out)
            with self.assertRaisesRegex(AssertionError, "packer started"):
                appimage.build_squashfs(self.stage, self.out, self.root, self.root)

    @unittest.skipUnless(shutil.which("powershell") or shutil.which("pwsh"), "needs PowerShell")
    def test_powershell(self):
        def run(text):
            shell = shutil.which("powershell") or shutil.which("pwsh")
            script = self.root / "run.ps1"
            script.write_text("$ErrorActionPreference = 'Stop'\n" + text)
            result = subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                                    text=True, capture_output=True, env={**os.environ, "RECOMP_PYTHON": sys.executable})
            if result.returncode:
                raise RuntimeError(result.stdout + result.stderr)
        archive = f". '{ROOT / 'windows/Archive.ps1'}'\nNew-VerifiedReleaseArchive '{self.stage}' '{self.out}'"
        self.both(lambda: run(archive), "Game.exe", pe(), pe("gone.dll"))
        # A name that this computer's System32 has, and the fixed list does not.
        closure = f". '{ROOT / 'windows/RuntimeDllClosure.ps1'}'\nAssert-RuntimeDllClosure -StageDir '{self.stage}'"
        run(closure)
        if os.name == "nt":
            names = {p.name.lower() for p in (Path(os.environ["SystemRoot"]) / "System32").glob("*.dll")}
            only = next(n for n in sorted(names) if not recomp_closure._windows_system(n) and n.isascii())
            (self.stage / "Game.exe").write_bytes(pe(only))
            with self.assertRaises(RuntimeError) as caught:
                run(closure)
            self.assertIn(only, str(caught.exception).replace("\n", ""))
        run(archive.replace("Archive '", "Archive -PlayerSupplied @{'gone.dll'='a test'} '", 1)
            if (self.stage / "Game.exe").write_bytes(pe("gone.dll")) else "")


if __name__ == "__main__":
    unittest.main()
