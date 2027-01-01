"""Checks the Herdr uninstaller against a made-up home folder, so nothing real is removed."""
import contextlib
import importlib.machinery
import importlib.util
import io
import os
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
loader = importlib.machinery.SourceFileLoader("uninstall_herdr", str(HERE / "uninstall-herdr"))
spec = importlib.util.spec_from_loader("uninstall_herdr", loader)
uninstall = importlib.util.module_from_spec(spec)
loader.exec_module(uninstall)

FAKE_HC = """#!/bin/sh
printf '%s\\n' "$*" >> "$HOME/hc-calls"
case "$1" in ls) echo '{"terminals":[{"name":"builder-295-a1b2","state":"live"},{"name":"old","state":"finished"}]}';; esac
"""


class Uninstall(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.home = pathlib.Path(self.folder.name) / "home"
        self.before = (dict(os.environ), sys.argv, uninstall.input if hasattr(uninstall, "input") else None)
        os.environ.update(HOME=str(self.home), PATH="/usr/bin:/bin")
        for name in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME"):
            os.environ.pop(name, None)
        binaries = self.home / ".local" / "bin"
        binaries.mkdir(parents=True)
        bundle = self.home / "Library" / "Herdr Core.app" / "Contents" / "MacOS"
        bundle.mkdir(parents=True)
        (bundle / "herdr-core").write_text(FAKE_HC)
        (bundle / "herdr-core").chmod(0o755)
        (binaries / "herdr-core").symlink_to(bundle / "herdr-core")
        (binaries / "hc").symlink_to("herdr-core")
        app = self.home / "Applications" / "Herdr.app" / "Contents" / "MacOS"
        app.mkdir(parents=True)
        (app / "Herdr").write_text("app")
        (binaries / "herdr-app").symlink_to(app / "Herdr")
        for kept in (".config/herdr-app/mods", ".config/herdr-core", ".local/state/herdr-core/default", ".agent-hq/accounts"):
            (self.home / kept).mkdir(parents=True)
        (self.home / ".agent-hq" / "accounts" / "hq-agent.env").write_text("GH_TOKEN=x\n")
        (binaries / "gh").write_text("another program")

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.before[0])
        sys.argv = self.before[1]
        if self.before[2] is None and hasattr(uninstall, "input"):
            del uninstall.input
        self.folder.cleanup()

    def run_it(self, *flags, answer="y"):
        sys.argv = ["uninstall-herdr", *flags]
        uninstall.input = lambda prompt: answer
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = uninstall.main()
        return code, out.getvalue()

    def there(self, path):
        full = self.home / path
        return full.exists() or full.is_symlink()

    def test_it_removes_the_app_the_core_and_their_commands_and_keeps_everything_else(self):
        code, said = self.run_it()
        self.assertEqual(code, 0, said)
        for gone in ("Applications/Herdr.app", ".local/bin/herdr-app", ".local/bin/herdr-core", ".local/bin/hc", "Library/Herdr Core.app"):
            self.assertFalse(self.there(gone), gone)
        for kept in (".config/herdr-app/mods", ".config/herdr-core", ".local/state/herdr-core", ".local/bin/gh",
                     ".agent-hq/accounts/hq-agent.env"):
            self.assertTrue(self.there(kept), kept)
        self.assertIn("builder-295-a1b2", said)
        self.assertNotIn("old", said.split("which will end:")[1].splitlines()[0])
        self.assertIn("server stop", (self.home / "hc-calls").read_text())

    def test_purge_also_removes_herdr_s_settings_but_never_agent_hq_s_files(self):
        code, said = self.run_it("--purge", "--yes")
        self.assertEqual(code, 0, said)
        for gone in (".config/herdr-app", ".config/herdr-core", ".local/state/herdr-core"):
            self.assertFalse(self.there(gone), gone)
        self.assertTrue(self.there(".agent-hq/accounts/hq-agent.env"))

    def test_a_dry_run_and_a_no_remove_nothing_and_stop_nothing(self):
        for flags, answer in ((("--dry-run",), "y"), ((), "n"), ((), "")):
            code, said = self.run_it(*flags, answer=answer)
            self.assertTrue(self.there("Applications/Herdr.app") and self.there(".local/bin/hc"), said)
        self.assertNotIn("server stop", (self.home / "hc-calls").read_text())

    def test_another_program_called_hc_is_left_alone(self):
        (self.home / ".local/bin/hc").unlink()
        (self.home / ".local/bin/hc").write_text("someone else's hc")
        code, said = self.run_it("--yes")
        self.assertTrue(self.there(".local/bin/hc"))
        self.assertFalse(self.there(".local/bin/herdr-core"))

    def test_a_stale_lock_does_not_claim_the_lead_is_running(self):
        (self.home / ".agent-hq" / "lead.pid").write_text("999999999")
        code, said = self.run_it("--dry-run")
        self.assertNotIn("The lead is running", said)
        (self.home / ".agent-hq" / "lead.pid").write_text(str(os.getpid()))
        code, said = self.run_it("--dry-run")
        self.assertIn("The lead is running on this machine.", said)

    def test_a_machine_with_only_the_app_is_told_the_core_is_not_there(self):
        for path in (".local/bin/hc", ".local/bin/herdr-core"):
            (self.home / path).unlink()
        import shutil
        shutil.rmtree(self.home / "Library")
        code, said = self.run_it("--dry-run")
        self.assertIn("herdr-core is not installed here", said)
        self.assertIn("Applications/Herdr.app", said)

    def test_nothing_installed_is_not_an_error(self):
        self.run_it("--purge", "--yes")
        code, said = self.run_it("--yes")
        self.assertEqual(code, 0)
        self.assertIn("Nothing of Herdr's is installed here.", said)

    def test_an_unknown_flag_removes_nothing(self):
        code, said = self.run_it("--everything")
        self.assertEqual(code, 1)
        self.assertTrue(self.there("Applications/Herdr.app"))


if __name__ == "__main__":
    unittest.main()
