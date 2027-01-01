#!/usr/bin/env python3
"""Checks how Mobius is installed: the release it is built on, its own mod, and the company's layout made from that release's. Stand-ins take the place of curl and of the release's installer."""
import copy
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "lib"))
import mobius  # noqa: E402

BASE_LAYOUT = {"id": "root", "type": "row", "titlebar": "none", "theme": {"light": "flockbook-light", "dark": "flockbook"}, "children": [
    {"id": "sidebar", "type": "column", "hidden": True, "children": [{"id": "side", "type": "block", "content": {"mod": "flockbook", "props": {"view": "side"}}}]},
    {"id": "work", "type": "column", "children": [
        {"id": "top", "type": "block", "content": {"mod": "flockbook", "props": {"view": "top"}}},
        {"id": "screen", "type": "stack", "active": "chat", "children": [
            {"id": "chat", "type": "block", "content": {"mod": "flockbook", "props": {"view": "chat"}}},
            {"id": "tab", "type": "column", "children": [{"id": "tab-panes", "type": "block", "content": {"tab": "active"}}]}]}]}]}
INSTALLER = """#!/bin/sh
# A stand-in for the base release's installer: it puts in place what the real one would, from the folder it is given.
echo "$FLOCKBOOK_RELEASE_URL $*" >> "$FAKE/installs"
[ -f "$FAKE/installer-fails" ] && { echo "STOP: these are already there" >&2; exit 1; }
home="$2"
mkdir -p "$home/flockbook/bin" "$home/layouts" "$home/mods/flockbook"
cp "$FAKE/base-layout.json" "$home/layouts/flockbook.json"
if [ -f "$FAKE/installs-another" ]; then echo "an older helper" > "$home/flockbook/bin/flockbook-modfeed"
else cp "${FLOCKBOOK_RELEASE_URL#file://}/flockbook-modfeed-universal-apple-darwin" "$home/flockbook/bin/flockbook-modfeed"; fi
chmod 755 "$home/flockbook/bin/flockbook-modfeed"
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.folder.name)
        self.home = self.root / "app"
        self.home.mkdir()
        (self.root / "bin").mkdir()
        (self.root / "release").mkdir()
        self.saved = (os.environ.get("HERDR_APP_HOME"), os.environ["PATH"], os.environ.get("FAKE"), copy.deepcopy(mobius.PINS))
        os.environ.update(HERDR_APP_HOME=str(self.home), PATH=f"{self.root / 'bin'}:{os.environ['PATH']}", FAKE=str(self.root))
        (self.root / "base-layout.json").write_text(json.dumps(BASE_LAYOUT))
        curl = self.root / "bin" / "curl"
        curl.write_text(f"""#!/bin/sh\nfor last; do :; done\nwhile [ "$1" != "-o" ]; do shift; done\necho "$last" >> {self.root}/downloads\n"""
                        f"""cp "{self.root}/release/$(basename "$last")" "$2" 2>/dev/null || {{ echo "curl: (22) The requested URL returned error: 404" >&2; exit 22; }}\n""")
        curl.chmod(0o755)
        self.release()

    def tearDown(self):
        for name, value in (("HERDR_APP_HOME", self.saved[0]), ("FAKE", self.saved[2])):
            os.environ.pop(name, None) if value is None else os.environ.__setitem__(name, value)
        os.environ["PATH"] = self.saved[1]
        mobius.PINS.clear()
        mobius.PINS.update(self.saved[3])
        self.folder.cleanup()

    def release(self, tampered=None):
        """Lay out a release folder and name its checksums the way this repo's file does."""
        files = {name: f"helper {name}\n".encode() for name in mobius.PINS["base"]["helpers"]}
        mobius.PINS["base"]["helpers"] = {name: hashlib.sha256(body).hexdigest() for name, body in files.items()}
        files["install.sh"] = INSTALLER.encode()
        sums = "".join(f"{hashlib.sha256(body).hexdigest()}  {name}\n" for name, body in files.items())
        files["SHA256SUMS"] = sums.encode()
        mobius.PINS["base"]["sha256"] = {name: hashlib.sha256(files[name]).hexdigest() for name in ("install.sh", "SHA256SUMS")}
        if tampered:
            files[tampered] += b"# changed after it was published\n"
        for name, body in files.items():
            (self.root / "release" / name).write_bytes(body)

    def lines(self, name):
        path = self.root / name
        return path.read_text().splitlines() if path.exists() else []

    def test_the_named_release_is_downloaded_checked_and_handed_to_its_own_installer(self):
        self.assertEqual(mobius.base_state(), "missing")
        self.assertIsNone(mobius.install_base())
        self.assertEqual(mobius.base_state(), "same")
        self.assertEqual((self.home / "flockbook" / "bin" / "flockbook-modfeed").read_bytes(), b"helper flockbook-modfeed-universal-apple-darwin\n")
        release = mobius.PINS["base"]["release"]
        self.assertEqual(self.lines("downloads"), [f"{release}/{name}" for name in ("SHA256SUMS", "install.sh", *mobius.PINS["base"]["helpers"])])
        given, flag, home = self.lines("installs")[0].split()
        self.assertTrue(given.startswith("file:///"))
        self.assertEqual((flag, home), ("--home", str(self.home)))

    def test_a_file_that_is_not_the_one_named_stops_the_install_before_anything_runs(self):
        for name in ("install.sh", "SHA256SUMS", list(mobius.PINS["base"]["helpers"])[0]):
            self.release(tampered=name)
            problem = mobius.install_base()
            self.assertIn("Nothing was installed", problem, name)
            self.assertIn(name, problem)
        self.assertEqual(self.lines("installs"), [])
        self.assertEqual(mobius.base_state(), "missing")

    def test_a_download_or_an_installer_that_fails_is_reported(self):
        (self.root / "release" / "install.sh").unlink()
        self.assertIn("could not download", mobius.install_base())
        self.release()
        (self.root / "installer-fails").touch()
        self.assertEqual(mobius.install_base(), "the base release's installer ended with exit 1; its own messages are above")

    def test_a_helper_from_another_release_counts_as_different(self):
        (self.root / "installs-another").touch()
        self.assertEqual(mobius.install_base(), "the base release's installer ran, but the helper on this machine is not the one from release 0.17.0")
        self.assertEqual(mobius.base_state(), "differs")

    def test_the_helper_is_never_run_to_find_out_what_it_is(self):
        mobius.install_base()
        helper = self.home / "flockbook" / "bin" / "flockbook-modfeed"
        self.assertFalse(helper.read_bytes().startswith(b"#!"))
        self.assertEqual(mobius.base_state(), "same")
        (self.home / "layouts" / "flockbook.json").unlink()
        self.assertEqual(mobius.base_state(), "missing")

    def test_the_company_s_layout_is_the_base_release_s_with_the_company_panel_as_the_last_column(self):
        ours = mobius.company_layout(BASE_LAYOUT)
        self.assertEqual([child["id"] for child in ours["children"]], ["sidebar", "work", "company"])
        self.assertEqual(ours["children"][2]["children"][0]["content"], {"mod": "agent-hq"})
        self.assertEqual({key: ours[key] for key in BASE_LAYOUT if key != "children"}, {key: BASE_LAYOUT[key] for key in BASE_LAYOUT if key != "children"})
        self.assertEqual(ours["children"][:2], BASE_LAYOUT["children"])
        self.assertEqual(len(BASE_LAYOUT["children"]), 2)
        self.assertEqual(mobius.company_layout(ours), ours)

    def test_the_company_s_layout_is_written_beside_the_base_release_s_and_follows_it(self):
        self.assertEqual(mobius.layout_state(), "no base")
        mobius.install_base()
        self.assertEqual(mobius.layout_state(), "missing")
        placed = mobius.install_layout()
        self.assertEqual((placed, mobius.layout_state()), (self.home / "layouts" / "agent-hq.json", "same"))
        self.assertEqual(json.loads((self.home / "layouts" / "flockbook.json").read_text()), BASE_LAYOUT)
        theirs = dict(BASE_LAYOUT, background="canvas")
        (self.home / "layouts" / "flockbook.json").write_text(json.dumps(theirs))
        self.assertEqual(mobius.layout_state(), "differs")
        mobius.install_layout()
        self.assertEqual(json.loads(placed.read_text())["background"], "canvas")
        placed.write_text("{ not json")
        self.assertEqual(mobius.layout_state(), "differs")

    def test_the_company_s_layout_gets_the_base_release_s_keys_and_a_person_s_other_keys_stay(self):
        self.assertFalse(mobius.settle_keys())
        keys = {"global": {"cmd-q": "app.quit"}, "layout:flockbook": {"cmd-j": "flockbook.next", "cmd-.": "flockbook.stop"}}
        (self.home / "keys.json").write_text(json.dumps(keys))
        self.assertTrue(mobius.settle_keys())
        now = json.loads((self.home / "keys.json").read_text())
        self.assertEqual(now, dict(keys, **{"layout:agent-hq": keys["layout:flockbook"]}))
        self.assertFalse(mobius.settle_keys())
        (self.home / "keys.json").write_text("{ not json")
        self.assertFalse(mobius.settle_keys())
        self.assertEqual((self.home / "keys.json").read_text(), "{ not json")

def git(folder, *words):
    return subprocess.run(["git", "-C", str(folder), "-c", "user.name=Test", "-c", "user.email=test@example.com", *words],
                          capture_output=True, text=True, check=True).stdout.strip()


class Mobius(unittest.TestCase):
    """Mobius's own mod, fetched from a repository on this machine that stands in for the real one."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        root = pathlib.Path(self.folder.name)
        self.home, self.source = root / "app", root / "mobius-source"
        self.mod = self.home / "mods" / "flockbook"
        self.mod.mkdir(parents=True)
        (self.mod / "chat.js").write_text("// the base release's chat\n")
        (self.mod / "state.js").write_text("// the same in both\n")
        (self.mod / "icons").mkdir()
        (self.mod / "icons" / "send.svg").write_text("<svg/>\n")
        (self.home / "flockbook" / "as-installed").mkdir(parents=True)
        (self.home / "flockbook" / "as-installed" / "chat.js").write_text("left by the fixes this replaced\n")
        theirs = self.source / "herdr-app" / "mods" / "flockbook"
        (theirs / "icons").mkdir(parents=True)
        (theirs / "chat.js").write_text("// Mobius's chat\n")
        (theirs / "state.js").write_text("// the same in both\n")
        (theirs / "markdown.js").write_text("// a file the base release doesn't have\n")
        (theirs / "icons" / "send.svg").write_text("<svg/>\n")
        git(self.source, "init", "-q")
        git(self.source, "config", "uploadpack.allowAnySHA1InWant", "true")
        git(self.source, "add", "-A")
        git(self.source, "commit", "-q", "-m", "the commit this repo names")
        self.named = git(self.source, "rev-parse", "HEAD")
        (theirs / "chat.js").write_text("// a later commit nobody named\n")
        git(self.source, "commit", "-q", "-a", "-m", "later work")
        self.saved = ({name: os.environ.get(name) for name in ("HERDR_APP_HOME", "AGENT_HQ_STATE")}, mobius.herdr.check_mod, copy.deepcopy(mobius.PINS))
        os.environ.update(HERDR_APP_HOME=str(self.home), AGENT_HQ_STATE=str(root / "state"))
        mobius.PINS.update(repository=str(self.source), commit=self.named, mod="herdr-app/mods/flockbook")
        self.checked, self.objection = [], None
        mobius.herdr.check_mod = lambda folder: self.checked.append(folder.name) or self.objection

    def tearDown(self):
        for name, value in self.saved[0].items():
            os.environ.pop(name, None) if value is None else os.environ.__setitem__(name, value)
        mobius.herdr.check_mod = self.saved[1]
        mobius.PINS.clear()
        mobius.PINS.update(self.saved[2])
        self.folder.cleanup()

    def test_the_named_commit_is_fetched_and_its_mod_put_over_the_base_release_s(self):
        self.assertEqual(mobius.mod_state(), "no mobius")
        self.assertIsNone(mobius.fetch())
        self.assertEqual(git(mobius.checkout(), "rev-parse", "HEAD"), self.named)
        self.assertEqual(mobius.mod_state(), "differs")
        self.assertEqual(mobius.install_mod(), (2, None))
        self.assertEqual((self.mod / "chat.js").read_text(), "// Mobius's chat\n", "the named commit's, not the later one's")
        self.assertEqual((self.mod / "markdown.js").read_text(), "// a file the base release doesn't have\n")
        self.assertEqual((self.checked, mobius.mod_state()), (["flockbook"], "same"))
        self.assertFalse((self.home / "flockbook" / "as-installed").exists(), "what the old fixes kept is cleared away")
        self.assertEqual(mobius.install_mod(), (0, None))
        self.assertEqual(self.checked, ["flockbook"], "nothing changed, so nothing to check again")

    def test_a_mod_the_herdr_app_objects_to_is_taken_back(self):
        mobius.fetch()
        self.objection = "chat.js: written is not a function"
        self.assertEqual(mobius.install_mod(), (0, "chat.js: written is not a function"))
        self.assertEqual((self.mod / "chat.js").read_text(), "// the base release's chat\n")
        self.assertFalse((self.mod / "markdown.js").exists())
        self.assertEqual(mobius.mod_state(), "differs")

    def test_a_checkout_someone_changed_or_at_another_commit_is_brought_back_to_the_named_one(self):
        mobius.fetch()
        there = mobius.checkout() / "herdr-app" / "mods" / "flockbook"
        (there / "chat.js").write_text("// changed on this machine\n")
        (there / "extra.js").write_text("// added on this machine\n")
        self.assertEqual(mobius.mod_state(), "no mobius", "a changed checkout is not trusted")
        self.assertIsNone(mobius.fetch())
        self.assertEqual(((there / "chat.js").read_text(), (there / "extra.js").exists()), ("// Mobius's chat\n", False))
        mobius.PINS["commit"] = git(self.source, "rev-parse", "HEAD")
        self.assertEqual(mobius.mod_state(), "no mobius")
        self.assertIsNone(mobius.fetch())
        self.assertEqual((there / "chat.js").read_text(), "// a later commit nobody named\n")

    def test_a_commit_that_cannot_be_fetched_is_reported_and_nothing_is_installed(self):
        mobius.PINS["commit"] = "0" * 40
        self.assertIn("git fetch failed", mobius.fetch())
        self.assertEqual((mobius.mod_state(), (self.mod / "chat.js").read_text()), ("no mobius", "// the base release's chat\n"))
        mobius.PINS.update(repository=str(self.source / "nowhere"), commit=self.named)
        self.assertIn("git fetch failed", mobius.fetch())

    def test_the_commit_this_repo_names_is_a_full_one_on_the_company_s_repository(self):
        named = self.saved[2]
        self.assertRegex(named["commit"], r"^[0-9a-f]{40}$")
        self.assertEqual(named["repository"], "https://github.com/typescape/mobius.git")


class Settings(Base):
    def test_update_checks_are_turned_off_once_and_a_person_s_own_choice_is_kept(self):
        self.assertEqual(mobius.settle_settings(), ["check_updates"])
        self.assertEqual(json.loads((self.home / "flockbook" / "config.json").read_text()), {"check_updates": False})
        self.assertEqual(mobius.settle_settings(), [])
        (self.home / "flockbook" / "config.json").write_text('{"check_updates": true, "status_row": "show"}')
        self.assertEqual(mobius.settle_settings(), [])
        self.assertEqual(json.loads((self.home / "flockbook" / "config.json").read_text()), {"check_updates": True, "status_row": "show"})


if __name__ == "__main__":
    unittest.main()
