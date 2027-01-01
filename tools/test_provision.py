#!/usr/bin/env python3
"""Checks how a missing program gets installed, with stand-ins for Homebrew, apt and curl."""
import os
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "lib"))
import provision  # noqa: E402

GH = {"program": "gh", "what": "gh", "brew": ["gh"], "from": "https://cli.github.com"}
CLAUDE = {"program": "claude", "what": "Claude Code", "brew": ["--cask", "claude-code"], "script": "https://example.test/install.sh", "from": "https://example.test"}
FFMPEG = {"program": "ffmpeg", "what": "ffmpeg", "brew": ["ffmpeg"], "apt": ["ffmpeg"], "from": "https://ffmpeg.org"}


class Provision(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.folder.name)
        (self.root / "bin").mkdir()
        self.saved = (os.environ["PATH"], provision.KEPT)
        os.environ["PATH"] = str(self.root / "bin")

    def tearDown(self):
        os.environ["PATH"], provision.KEPT = self.saved
        self.folder.cleanup()

    def program(self, name, body):
        path = self.root / "bin" / name
        path.write_text("#!/bin/sh\n" + body)
        path.chmod(0o755)

    def calls(self):
        path = self.root / "calls"
        return path.read_text().splitlines() if path.exists() else []

    def test_homebrew_is_used_where_the_machine_has_it(self):
        self.program("brew", f"""echo "brew $*" >> {self.root}/calls\n: > {self.root}/bin/gh\n""")
        self.assertEqual(provision.way(GH), ("Homebrew", ["brew", "install", "gh"]))
        self.assertEqual(provision.way(CLAUDE), ("Homebrew", ["brew", "install", "--cask", "claude-code"]))
        self.assertIsNone(provision.install(GH, lambda: (self.root / "bin" / "gh").exists()))
        self.assertEqual(self.calls(), ["brew install gh"])

    def test_a_program_s_own_installer_is_used_without_homebrew_and_apt_for_the_rest(self):
        self.assertEqual(provision.way(CLAUDE), ("its own installer", "https://example.test/install.sh"))
        self.assertIsNone(provision.way(GH))
        self.program("apt-get", f"""echo "apt-get $*" >> {self.root}/calls\n""")
        words, command = provision.way(FFMPEG)
        self.assertEqual((words, command[-4:]), ("apt", ["apt-get", "install", "-y", "ffmpeg"]))
        self.program("curl", f"""while [ "$1" != "-o" ]; do shift; done\nprintf ': > {self.root}/bin/claude\\n' > "$2"\n""")
        self.program("bash", 'exec /bin/sh "$@"\n')
        self.assertIsNone(provision.install(CLAUDE, lambda: (self.root / "bin" / "claude").exists()))

    def test_a_machine_with_no_way_to_install_says_where_to_get_it(self):
        self.assertEqual(provision.install(GH, lambda: False), "this machine has no way to install it. Get it from https://cli.github.com")

    def test_an_installer_that_fails_or_leaves_nothing_behind_is_reported(self):
        self.program("brew", "echo 'Error: No available formula' >&2\nexit 1\n")
        self.assertEqual(provision.install(GH, lambda: False), "brew install gh ended with exit 1; its own messages are above")
        self.program("brew", "exit 0\n")
        self.assertEqual(provision.install(GH, lambda: False), "Homebrew ran, but there is still no gh on this machine")

    def test_the_folders_installers_use_are_searched_from_then_on(self):
        (self.root / "local").mkdir()
        provision.KEPT = (str(self.root / "local"), str(self.root / "bin"), str(self.root / "absent"))
        self.assertEqual(provision.widen_path(), [str(self.root / "local")])
        self.assertEqual(os.environ["PATH"].split(os.pathsep), [str(self.root / "bin"), str(self.root / "local")])
        self.assertEqual(provision.widen_path(), [])


if __name__ == "__main__":
    unittest.main()
