"""The Linux release image: its recipe, its settings and how a build runs in it."""
import json
from pathlib import Path
import re
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import recomp_closure
from linux import release_container


class ReleaseContainer(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        game = self.root / "my game.rom"
        game.write_bytes(b"rom")
        self.args = SimpleNamespace(source=self.root / "source", work=self.root / "work", input=[game])
        (self.args.source / ".git").mkdir(parents=True)
        self.args.work.mkdir()

    def settings(self, text, recipe):
        path = self.root / "settings.json"
        path.write_text(text, encoding="utf-8")
        return release_container.read_settings(path, recipe)

    def test_runs_the_given_command_on_mounted_paths(self):
        command = release_container.run_command(self.args, "image", ["make", "package"])
        game = self.args.input[0].resolve()
        self.assertIn(f"type=bind,source={game},target=/input/my game.rom,readonly", command)
        self.assertEqual(command[-3:], ["image", "make", "package"])

    def test_refuses_what_would_fail_later(self):
        with self.assertRaisesRegex(ValueError, "build command"):
            release_container.run_command(self.args, "image", [])
        (self.args.source / ".git").rmdir()
        (self.args.source / ".git").write_text("gitdir: elsewhere")
        with self.assertRaisesRegex(ValueError, "worktree"):
            release_container.run_command(self.args, "image", ["true"])
        (self.args.source / ".git").unlink()
        self.args.input *= 2
        with self.assertRaisesRegex(ValueError, "same name"):
            release_container.run_command(self.args, "image", ["true"])

    def test_image_follows_the_recipe_and_the_settings(self):
        recipe = b"ARG BASE=x\nARG RUST=\n"
        values = self.settings(json.dumps({"RUST": "1.2.3"}), recipe)
        self.assertEqual(release_container.image_command("image", values)[-3:], ["--build-arg", "RUST=1.2.3", "-"])
        cases = (recipe, {}), (recipe, values), (b"ARG RUST=\n", values)
        self.assertEqual(len({release_container.image_name(*case) for case in cases}), 3)
        with self.assertRaisesRegex(ValueError, "no argument RUSTY"):
            self.settings(json.dumps({"RUSTY": "1.2.3"}), recipe)
        with self.assertRaisesRegex(ValueError, "object of strings"):
            self.settings(json.dumps({"RUST": 1}), recipe)

    def test_recipe_matches_the_oldest_supported_system(self):
        text = release_container.RECIPE.read_text(encoding="utf-8")
        floor = recomp_closure.LINUX["floor"]
        self.assertEqual(floor["GLIBC"], "2.35")
        self.assertRegex(text, r"ARG BASE=ubuntu:22\.04@sha256:[0-9a-f]{64}\n")
        self.assertIn(f"ARG GCC={floor['GCC'].partition('.')[0]}\n", text)
        self.assertNotIn("COPY", text)
        # Each download of a release build is pinned.
        self.assertEqual(len(re.findall(r"sha256sum -c -", text)), len(re.findall(r"curl -fsSL", text)))


if __name__ == "__main__":
    unittest.main()
