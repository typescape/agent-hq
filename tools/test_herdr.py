"""Checks finding herdr-core, starting it and choosing what to install, with a stand-in for hc."""
import os
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "lib"))
import herdr  # noqa: E402

FAKE = """#!/bin/sh
case "$1 $2" in
  "server status") [ -f "$FAKE_HC/up" ] || exit 1; echo '{"version":"1.0.0","live":0}';;
  "server start") [ -f "$FAKE_HC/broken" ] && exit 1; printf '%s' "${GH_TOKEN:-none}" > "$FAKE_HC/token"; touch "$FAKE_HC/up";;
esac
"""


class Herdr(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.folder.name)
        self.before = dict(os.environ)
        os.environ.update(HOME=str(self.root), PATH="/usr/bin:/bin", FAKE_HC=str(self.root))

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.before)
        self.folder.cleanup()

    def put(self, folder):
        folder.mkdir(parents=True)
        (folder / "hc").write_text(FAKE)
        (folder / "hc").chmod(0o755)

    def test_nothing_installed(self):
        self.assertIsNone(herdr.program())
        self.assertFalse(herdr.server_is_up())
        self.assertFalse(herdr.start_server())

    def test_it_is_found_where_its_installer_puts_it_even_off_the_path(self):
        self.put(self.root / ".local" / "bin")
        self.assertEqual(herdr.program(), str(self.root / ".local" / "bin" / "hc"))

    def test_the_core_is_started_once_and_given_only_the_environment_it_is_handed(self):
        self.put(self.root / ".local" / "bin")
        os.environ["GH_TOKEN"] = "the-leads-token"
        clean = {key: value for key, value in os.environ.items() if key != "GH_TOKEN"}
        self.assertFalse(herdr.server_is_up())
        self.assertTrue(herdr.start_server(env=clean))
        self.assertEqual((self.root / "token").read_text(), "none")
        (self.root / "token").unlink()
        self.assertTrue(herdr.start_server(env=clean))
        self.assertFalse((self.root / "token").exists())

    def test_a_core_that_will_not_start_is_reported(self):
        self.put(self.root / ".local" / "bin")
        (self.root / "broken").touch()
        self.assertFalse(herdr.start_server())

    def test_a_machine_with_no_desktop_gets_the_core_alone(self):
        system = herdr.platform.system
        try:
            herdr.platform.system = lambda: "Linux"
            os.environ.pop("DISPLAY", None)
            os.environ.pop("WAYLAND_DISPLAY", None)
            self.assertEqual(herdr.what_to_install()[0], "herdr-core")
            os.environ["DISPLAY"] = ":0"
            self.assertEqual(herdr.what_to_install()[0], "the Herdr app")
            herdr.platform.system = lambda: "Darwin"
            os.environ.pop("DISPLAY")
            what, how = herdr.what_to_install()
            self.assertEqual(what, "the Herdr app")
            self.assertIn(herdr.APP_INSTALLER, how)
        finally:
            herdr.platform.system = system

    def test_the_core_alone_does_not_count_as_the_app_on_a_machine_with_a_desktop(self):
        self.put(self.root / ".local" / "bin")
        system = herdr.platform.system
        try:
            herdr.platform.system = lambda: "Darwin"
            self.assertFalse(herdr.app_is_installed())
            self.assertFalse(herdr.is_installed())
            (self.root / "Applications" / "Herdr.app").mkdir(parents=True)
            self.assertTrue(herdr.is_installed())
        finally:
            herdr.platform.system = system

    def test_when_homebrew_does_not_deliver_the_app_its_own_installer_is_used_not_the_core_s(self):
        (self.root / "bin").mkdir()
        (self.root / "bin" / "brew").write_text("#!/bin/sh\nexit 1\n")
        (self.root / "bin" / "brew").chmod(0o755)
        os.environ["PATH"] = f"{self.root / 'bin'}:/usr/bin:/bin"
        system, run = herdr.platform.system, herdr.run_installer
        used = []
        try:
            herdr.platform.system = lambda: "Darwin"
            herdr.run_installer = lambda url: used.append(url) or True
            herdr.install()
        finally:
            herdr.platform.system, herdr.run_installer = system, run
        self.assertEqual(used, [herdr.APP_INSTALLER, herdr.CORE_INSTALLER])

    def test_homebrew_s_app_comes_without_the_core_so_the_core_is_installed_after_it(self):
        (self.root / "bin").mkdir()
        (self.root / "bin" / "brew").write_text(f"#!/bin/sh\nmkdir -p '{self.root}/Applications/Herdr.app'\n")
        (self.root / "bin" / "brew").chmod(0o755)
        os.environ["PATH"] = f"{self.root / 'bin'}:/usr/bin:/bin"
        system, run = herdr.platform.system, herdr.run_installer
        used = []
        try:
            herdr.platform.system = lambda: "Darwin"
            herdr.run_installer = lambda url: used.append(url) or True
            herdr.install()
        finally:
            herdr.platform.system, herdr.run_installer = system, run
        self.assertEqual(used, [herdr.CORE_INSTALLER])

    def curl(self, body):
        (self.root / "bin").mkdir(exist_ok=True)
        (self.root / "bin" / "curl").write_text("#!/bin/sh\n" + body)
        (self.root / "bin" / "curl").chmod(0o755)
        os.environ["PATH"] = f"{self.root / 'bin'}:/usr/bin:/bin"

    def test_an_installer_is_fetched_with_curl_and_run(self):
        self.curl(f"""while [ "$1" != "-o" ]; do shift; done\nprintf 'touch {self.root}/it-ran\\n' > "$2"\n""")
        self.assertTrue(herdr.run_installer("https://example.test/install.sh"))
        self.assertTrue((self.root / "it-ran").exists())
        self.assertIsNone(herdr.last_problem)

    def test_a_download_that_fails_says_why(self):
        self.curl("echo 'curl: (6) Could not resolve host' >&2\nexit 6\n")
        self.assertFalse(herdr.run_installer("https://example.test/install.sh"))
        self.assertIn("could not download https://example.test/install.sh: curl: (6) Could not resolve host", herdr.last_problem)

    def test_an_installer_that_fails_says_so(self):
        self.curl("""while [ "$1" != "-o" ]; do shift; done\nprintf 'exit 3\\n' > "$2"\n""")
        self.assertFalse(herdr.run_installer("https://example.test/install.sh"))
        self.assertIn("ended with exit 3", herdr.last_problem)

    def test_an_installer_that_runs_but_leaves_no_hc_says_so(self):
        self.curl("""while [ "$1" != "-o" ]; do shift; done\nprintf 'true\\n' > "$2"\n""")
        self.assertFalse(herdr.install_core())
        self.assertIn("there is still no hc", herdr.last_problem)

    def app(self, body):
        (self.root / ".local" / "bin").mkdir(parents=True, exist_ok=True)
        program = self.root / ".local" / "bin" / "herdr-app"
        program.write_text("#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"$FAKE_HC/app-calls\"\n" + body + "\n")
        program.chmod(0o755)

    def test_a_run_s_space_and_tab_are_named_in_the_app_when_it_is_there(self):
        self.assertEqual(herdr.name_in_app("hq-1", "product-web#295 Title", "builder-295-a1b2", "Builder"),
                         "the Herdr app's command, herdr-app, is not on this machine")
        self.app("echo '{}'")
        self.assertIsNone(herdr.name_in_app("hq-1", "product-web#295 Settings · twice", "builder-295-a1b2", "Builder"))
        self.assertEqual((self.root / "app-calls").read_text().splitlines(),
                         ['do space.rename {"id": "hq-1", "name": "product-web#295 Settings · twice"}',
                          'do tab.rename {"id": "builder-295-a1b2", "name": "Builder"}'])

    def test_the_panel_is_copied_into_the_app_and_compared_with_the_copy_there(self):
        source = self.root / "repo" / "mods" / "agent-hq"
        source.mkdir(parents=True)
        (source / "main.js").write_text("export default 1;\n")
        (source / "mod.json").write_text("{}\n")
        self.assertEqual(herdr.panel_state(source), "no app")
        (self.root / ".config" / "herdr-app").mkdir(parents=True)
        self.assertEqual(herdr.panel_state(source), "missing")
        placed = herdr.install_panel(source)
        self.assertEqual((placed, herdr.panel_state(source)), (self.root / ".config" / "herdr-app" / "mods" / "agent-hq", "same"))
        (source / "main.js").write_text("export default 2;\n")
        self.assertEqual(herdr.panel_state(source), "differs")
        herdr.install_panel(source)
        self.assertEqual(((placed / "main.js").read_text(), herdr.panel_state(source)), ("export default 2;\n", "same"))
        os.environ["HERDR_APP_HOME"] = str(self.root / "elsewhere")
        self.assertEqual(herdr.panel_state(source), "no app")

    def test_a_layout_is_shown_and_its_errors_read(self):
        home = self.root / ".config" / "herdr-app"
        (home / "layouts").mkdir(parents=True)
        self.assertEqual(herdr.switch_layout("agent-hq"), "the Herdr app's command, herdr-app, is not on this machine")
        self.app("echo '{}'")
        self.assertIsNone(herdr.switch_layout("agent-hq"))
        self.assertEqual((self.root / "app-calls").read_text().splitlines()[-1], 'do layout.switch {"name": "agent-hq"}')
        self.assertIsNone(herdr.layout_problem("agent-hq"))
        (home / "layouts" / "agent-hq.error").write_text("unknown node type: colum\n")
        self.assertEqual(herdr.layout_problem("agent-hq"), "unknown node type: colum")

    def test_the_app_s_own_check_of_a_mod_is_passed_on(self):
        self.assertEqual(herdr.check_mod("/x"), "the Herdr app's command, herdr-app, is not on this machine")
        self.app('[ "$1" = check ] || exit 9')
        self.assertIsNone(herdr.check_mod("/x"))
        self.assertEqual((self.root / "app-calls").read_text().splitlines()[-1], "check /x")
        self.app('echo "main.js:12 div(...).nope is not a function" >&2; exit 1')
        self.assertEqual(herdr.check_mod("/x"), "main.js:12 div(...).nope is not a function")

    def test_a_name_is_asked_for_again_until_the_app_knows_the_space(self):
        self.app('n=$(wc -l < "$FAKE_HC/app-calls"); if [ "$n" -le 2 ]; then echo \'{"error":"no space with that id"}\'; exit 1; fi; echo "{}"')
        self.assertIsNone(herdr.name_in_app("hq-1", "Issue", "t1", "Builder", tries=5, pause=0.01))
        calls = (self.root / "app-calls").read_text().splitlines()
        self.assertEqual([call.split()[1] for call in calls], ["space.rename", "space.rename", "space.rename", "tab.rename"])

    def test_a_name_that_never_takes_is_reported_with_what_the_app_said(self):
        self.app('echo \'{"error":"no space with that id"}\'; exit 1')
        problem = herdr.name_in_app("hq-1", "Issue", "t1", "Builder", tries=2, pause=0.01)
        self.assertEqual(problem, 'space.rename said: {"error":"no space with that id"}; tab.rename said: {"error":"no space with that id"}')
        self.assertEqual(len((self.root / "app-calls").read_text().splitlines()), 4)

if __name__ == "__main__":
    unittest.main()
