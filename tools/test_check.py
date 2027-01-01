#!/usr/bin/env python3
"""Checks the repo's check command against small trees with one thing wrong in each."""
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent


class Check(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.folder.name)
        (self.root / "tools" / "thing").mkdir(parents=True)
        shutil.copy(HERE / "check", self.root / "tools" / "check")
        (self.root / "tools" / "thing" / "settings.json").write_text('{"a": 1}\n')
        (self.root / "tools" / "thing" / "tool.py").write_text("print('fine')\n")
        (self.root / "tools" / "run").write_text("#!/usr/bin/env python3\nprint('fine')\n")
        (self.root / "README.md").write_text("See [the tool](tools/thing/tool.py) and [the web](https://example.com/x).\n")

    def tearDown(self):
        self.folder.cleanup()

    def check(self, *arguments):
        done = subprocess.run([sys.executable, str(self.root / "tools" / "check"), *arguments], capture_output=True, text=True)
        return done.returncode, done.stdout + done.stderr

    def test_a_clean_tree_passes(self):
        code, said = self.check("--quick")
        self.assertEqual(code, 0, said)
        self.assertIn("Every check passed.", said)
        self.assertNotIn("Tests", said)

    def test_each_kind_of_problem_is_named_and_fails_the_check(self):
        (self.root / "tools" / "thing" / "settings.json").write_text('{"a": 1,}\n')
        (self.root / "tools" / "run").write_text("#!/usr/bin/env python3\nprint('fine'\n")
        (self.root / "README.md").write_text("See [the tool](tools/thing/gone.py).\n")
        code, said = self.check("--quick")
        self.assertEqual(code, 1, said)
        self.assertIn("problem  tools/thing/settings.json:", said)
        self.assertIn("problem  tools/run:2:", said)
        self.assertIn("problem  README.md: links to tools/thing/gone.py, which isn't there", said)
        self.assertIn("3 of 3 checks failed.", said)

    def test_a_failing_test_fails_the_check_and_its_output_is_shown(self):
        (self.root / "tools" / "thing" / "test_tool.py").write_text(
            "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_it(self):\n        self.assertEqual(1, 2, 'one is not two')\n")
        code, said = self.check()
        self.assertEqual(code, 1, said)
        self.assertIn("Ran 1 test", said)
        self.assertIn("one is not two", said)
        (self.root / "tools" / "thing" / "test_tool.py").write_text(
            "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_it(self):\n        self.assertEqual(1, 1)\n")
        self.assertEqual(self.check()[0], 0)


if __name__ == "__main__":
    unittest.main()
