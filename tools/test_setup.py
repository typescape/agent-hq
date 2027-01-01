"""Checks the machine setup script with a stand-in for gh and for Linear, so no real token is needed."""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import pathlib
import stat
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
loader = importlib.machinery.SourceFileLoader("hq_setup", str(HERE / "setup"))
spec = importlib.util.spec_from_loader("hq_setup", loader)
setup = importlib.util.module_from_spec(spec)
loader.exec_module(setup)

FAKE_GH = r'''#!/bin/sh
case "$GH_TOKEN" in
  tok-read) who=hq-agent; can=read;;
  tok-agent) who=hq-agent; can=write;;
  tok-dev) who=hq-dev-agent; can=write;;
  tok-norepo) who=hq-agent; can=none;;
  tok-nochecks) who=hq-agent; can=write; checks=no;;
  tok-nothreads) who=hq-agent; can=write; threads=no;;
  *) who=; can=none;;
esac
case "$*" in
  "--version") echo "gh version stand-in";;
  "api graphql "*) [ "$can" = none ] || [ "$threads" = no ] && { echo "gh: Resource not accessible by personal access token" >&2; exit 1; }
    echo '{"data": {"repository": {"pullRequests": {"nodes": []}}}}';;
  "api user --jq .login") [ -n "$who" ] && echo "$who" || exit 1;;
  "api -X POST repos/"*) [ "$can" = write ] && echo "gh: Invalid request (HTTP 422)" >&2 || echo "gh: Forbidden (HTTP 403)" >&2; exit 1;;
  "api repos/"*"/actions/runs"*|"api repos/"*"/status"*)
    [ "$can" = none ] || [ "$checks" = no ] && { echo "gh: Resource not accessible by personal access token (HTTP 403)" >&2; exit 1; }; echo "{}";;
  "api repos/"*) [ "$can" = none ] && exit 1; echo "[]";;
  *) exit 1;;
esac
'''


class Setup(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        root = pathlib.Path(self.folder.name)
        (root / "bin").mkdir()
        gh = root / "bin" / "gh"
        gh.write_text(FAKE_GH)
        gh.chmod(0o755)
        self.saved = (setup.STATE, os.environ["PATH"], setup.version, setup.judge_linear, setup.getpass.getpass, sys.argv)
        self.herdr_saved = (setup.herdr.program, setup.herdr.server_is_up, setup.herdr.start_server, setup.herdr.install, setup.ask_yes,
                            setup.herdr.what_to_install, setup.herdr.is_installed, setup.herdr.install_core)
        setup.herdr.install_core = self.install_core
        self.trust_saved = setup.lead.settle_claude_trust
        self.trust = {"trusted": True, "asked": []}
        setup.lead.settle_claude_trust = self.settle_trust
        setup.herdr.what_to_install = lambda: ("the Herdr app", "its installer")
        setup.herdr.is_installed = lambda: self.herdr["installed"] and self.herdr.get("app", True)
        self.herdr = {"installed": True, "up": True, "asked": [], "installs": 0, "starts": 0}
        setup.herdr.program = lambda: "/somewhere/hc" if self.herdr["installed"] and self.herdr.get("core", True) else None
        setup.herdr.server_is_up = lambda: self.herdr["installed"] and self.herdr.get("core", True) and self.herdr["up"]
        setup.herdr.start_server = self.start_herdr
        setup.herdr.install = self.install_herdr
        setup.ask_yes = self.answer_yes
        setup.STATE = root / "state"
        os.environ["PATH"] = f"{root / 'bin'}:{os.environ['PATH']}"
        setup.judge_linear = lambda key, who=None: ([], [f"belongs to {who or 'dev-agent'}"]) if key == ("lin-agent" if who == "agent" else "lin-dev") else (
            [f"it belongs to founder-one, and this file's Linear key should be {who or 'dev-agent'}'s"], [])

        self.accounts = setup.STATE / "accounts"
        self.evidence_saved = (setup.storing, setup.browser.problem, setup.browser.install, setup.browser.node_problem, setup.browser.install_node)
        self.stores, self.browser = {}, {"problem": None, "installs": 0, "node": None, "node_installs": 0}
        setup.browser.node_problem = lambda: self.browser["node"]
        setup.browser.install_node = self.install_node
        setup.storing = lambda repo, env: {"write": ("write", ""), "read": ("read", "gh: Resource not accessible by personal access token (HTTP 403)"),
                                           "none": ("none", "gh: Not Found (HTTP 404)")}[self.stores.get(env.get("GH_TOKEN"), "none")]
        setup.browser.problem = lambda: self.browser["problem"]
        setup.browser.install = self.install_browser
        self.programs_saved = (setup.provision.install, setup.provision.install_homebrew, setup.provision.needs_homebrew, setup.provision.way,
                               setup.provision.widen_path, setup.signed_in, setup.animate.ffmpeg)
        self.programs = {"lacks": set(), "installed": [], "fails": set(), "no_brew": False, "signed_out": set(), "path": []}
        setup.version = lambda program: None if program in self.programs["lacks"] else f"{program} stand-in"
        setup.animate.ffmpeg = lambda: None if "ffmpeg" in self.programs["lacks"] else "/somewhere/ffmpeg"
        setup.provision.install = self.install_program
        setup.provision.install_homebrew = lambda: self.programs["installed"].append("Homebrew")
        setup.provision.needs_homebrew = lambda: self.programs["no_brew"]
        setup.provision.way = lambda need: ("Homebrew", ["brew", "install", *need["brew"]])
        setup.provision.widen_path = self.widen_path
        setup.signed_in = lambda need: need["program"] not in self.programs["signed_out"]

    def install_program(self, need, found):
        self.programs["installed"].append(need["program"])
        if need["program"] in self.programs["fails"]:
            return "brew install ended with exit 1; its own messages are above"
        self.programs["lacks"].discard(need["program"])
        return None

    def widen_path(self):
        os.environ["PATH"] = os.pathsep.join([os.environ["PATH"], *self.programs["path"]])
        return self.programs["path"]

    def install_node(self):
        self.browser["node_installs"] += 1
        self.browser["node"] = None

    def install_browser(self):
        self.browser["installs"] += 1
        self.browser["problem"] = None

    def start_herdr(self, env=None):
        self.herdr["starts"] += 1
        self.herdr["up"] = self.herdr.get("can_start", True)
        return self.herdr["up"]

    def install_herdr(self):
        self.herdr["installs"] += 1
        self.herdr["installed"] = self.herdr.get("can_install", True)
        self.herdr["app"] = self.herdr["installed"]
        return self.herdr["installed"]

    def settle_trust(self, allowed):
        if self.trust["trusted"]:
            return True, "Claude starts ready in a new run folder"
        if allowed():
            self.trust["trusted"] = True
            return True, "answered Claude's trust question"
        return False, "Claude asks whether to trust each new run folder"

    def install_core(self):
        self.herdr["core_installs"] = self.herdr.get("core_installs", 0) + 1
        self.herdr["core"] = True
        return True

    def answer_yes(self, question):
        self.herdr["asked"].append(question)
        return self.herdr.get("says", True)

    def tearDown(self):
        (setup.storing, setup.browser.problem, setup.browser.install, setup.browser.node_problem,
         setup.browser.install_node) = self.evidence_saved
        setup.lead.settle_claude_trust = self.trust_saved
        (setup.herdr.program, setup.herdr.server_is_up, setup.herdr.start_server, setup.herdr.install, setup.ask_yes,
         setup.herdr.what_to_install, setup.herdr.is_installed, setup.herdr.install_core) = self.herdr_saved
        (setup.STATE, os.environ["PATH"], setup.version, setup.judge_linear,
         setup.getpass.getpass, sys.argv) = self.saved
        (setup.provision.install, setup.provision.install_homebrew, setup.provision.needs_homebrew, setup.provision.way,
         setup.provision.widen_path, setup.signed_in, setup.animate.ffmpeg) = self.programs_saved
        self.folder.cleanup()

    def run_setup(self, answers, *arguments):
        answers = list(answers)
        asked = []

        def answer(prompt):
            asked.append(prompt)
            return answers.pop(0) if answers else ""

        setup.getpass.getpass = answer
        sys.argv = ["setup", *arguments]
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = setup.main()
        return code, out.getvalue(), len(asked)

    KEYS = ["tok-agent", "tok-dev", "lin-dev", "lin-agent"]

    def test_a_bare_machine_gets_every_program_it_lacks_after_one_question(self):
        self.programs["lacks"] = {"git", "gh", "claude", "agy", "ffmpeg"}
        self.programs["path"] = ["/opt/homebrew/bin"]
        code, said, _ = self.run_setup(self.KEYS)
        self.assertEqual(code, 0, said)
        self.assertEqual(self.herdr["asked"][0], "This machine lacks git, gh, GitHub's command, Claude Code, Antigravity's agy and ffmpeg. "
                                                 "Install them now, with Homebrew?")
        self.assertEqual(self.programs["installed"], ["git", "gh", "claude", "agy", "ffmpeg"])
        self.assertIn("installed git\n", said)
        self.assertIn("installed gh, GitHub's command. Next, sign in with: gh auth login", said)
        self.assertIn("installed Claude Code. Next, run claude once and sign in with the Claude plan", said)
        self.assertIn("ok       claude: claude stand-in", said)
        self.assertIn("ok       ffmpeg\n", said)
        self.assertNotIn("missing", said.split("the Herdr app")[0])
        self.assertIn("Open a new terminal before you start the lead: this one doesn't search /opt/homebrew/bin yet", said)

    def test_a_mac_without_homebrew_gets_it_first(self):
        self.programs["lacks"], self.programs["no_brew"] = {"gh"}, True
        code, said, _ = self.run_setup(self.KEYS)
        self.assertEqual(code, 0, said)
        self.assertEqual(self.herdr["asked"][0], "This machine lacks gh, GitHub's command. Install it now, with Homebrew, which this Mac lacks too "
                                                 "and whose installer asks for the Mac's password?")
        self.assertEqual(self.programs["installed"], ["Homebrew", "gh"])
        self.assertIn("installed Homebrew", said)

    def test_check_installs_nothing_and_says_where_each_missing_program_comes_from(self):
        self.programs["lacks"] = {"agy", "ffmpeg"}
        code, said, _ = self.run_setup(self.KEYS, "--check")
        self.assertEqual((code, self.programs["installed"], self.herdr["asked"]), (1, [], []))
        self.assertIn("missing  agy. Get it from https://antigravity.google/download, then run agy once and sign in with the Google plan", said)
        self.assertIn("missing  ffmpeg, so a recording shows as a link and doesn't play inline in a pull request. Get it from https://ffmpeg.org/download.html", said)

    def test_a_program_that_was_declined_or_could_not_be_installed_is_reported(self):
        self.programs["lacks"], self.herdr["says"] = {"claude"}, False
        code, said, _ = self.run_setup(self.KEYS)
        self.assertEqual((code, self.programs["installed"]), (1, []))
        self.assertIn("missing  claude. Get it from https://code.claude.com/docs/en/setup", said)
        self.herdr["says"], self.programs["fails"] = True, {"claude"}
        code, said, _ = self.run_setup(self.KEYS)
        self.assertEqual(code, 1)
        self.assertIn("problem  Claude Code could not be installed: brew install ended with exit 1; its own messages are above", said)

    def test_the_lead_works_without_ffmpeg_and_a_signed_out_program_is_named(self):
        self.programs["lacks"], self.herdr["says"], self.programs["signed_out"] = {"ffmpeg"}, False, {"gh", "agy"}
        code, said, _ = self.run_setup(self.KEYS)
        self.assertEqual(code, 0, said)
        self.assertIn("ok       gh: gh stand-in. Nobody is signed in to it yet: sign in with: gh auth login", said)
        self.assertIn("ok       agy: agy stand-in. Nobody is signed in to it yet: run agy once and sign in with the Google plan", said)
        self.assertIn("missing  ffmpeg, so a recording shows as a link", said)

    def test_a_new_machine_ends_ready_with_one_private_file_for_each_account(self):
        code, said, asked = self.run_setup(["tok-agent", "tok-dev", "lin-dev", "lin-agent"])
        self.assertEqual((code, asked), (0, 4), said)
        self.assertEqual(sorted(path.name for path in self.accounts.iterdir()),
                         ["hq-agent.env", "hq-dev-agent.env"])
        self.assertEqual(
            setup.read_env(self.accounts / "hq-agent.env"),
            {"GH_TOKEN": "tok-agent", "LINEAR_API_KEY": "lin-agent"},
        )
        self.assertEqual(
            setup.read_env(self.accounts / "hq-dev-agent.env"),
            {"GH_TOKEN": "tok-dev", "LINEAR_API_KEY": "lin-dev"},
        )
        for path in self.accounts.iterdir():
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600, path.name)
        self.assertEqual(stat.S_IMODE(self.accounts.stat().st_mode), 0o700)
        self.assertIn("Ready.", said)

    def test_each_account_s_one_token_is_checked_for_storing_pictures(self):
        code, said, asked = self.run_setup(["tok-agent", "tok-dev", "lin-dev", "lin-agent"])
        self.assertIn("missing  hq-agent's token can't see your-org/agent-hq-evidence, so it can't store pictures. GitHub said: gh: Not Found (HTTP 404). "
                      "Edit the token on GitHub: under Repository access, add your-org/agent-hq-evidence to its selected repositories", said)
        self.assertEqual((code, asked), (0, 4), said)
        self.stores = {"tok-dev": "write", "tok-agent": "read"}
        code, said, asked = self.run_setup([])
        self.assertIn("ok       hq-dev-agent can store pictures in your-org/agent-hq-evidence", said)
        self.assertIn("missing  hq-agent's token can read your-org/agent-hq-evidence and can't write files there. GitHub said: "
                      "gh: Resource not accessible by personal access token (HTTP 403). Edit the token on GitHub: under Repository permissions, "
                      "set Contents to Read and write", said)
        self.assertEqual((code, asked), (0, 0), said)
        self.stores["tok-agent"] = "write"
        _, said, _ = self.run_setup([], "--check")
        self.assertIn("ok       hq-agent can store pictures in your-org/agent-hq-evidence", said)
        self.assertEqual(
            setup.read_env(self.accounts / "hq-agent.env"),
            {"GH_TOKEN": "tok-agent", "LINEAR_API_KEY": "lin-agent"},
        )

    def test_a_machine_with_an_old_node_is_offered_a_newer_one_before_the_browser(self):
        old = "Playwright needs Node.js 20 or newer, and this machine has Node.js 18.12.1"
        self.browser.update(node=old, problem=old)
        _, said, _ = self.run_setup([], "--check")
        self.assertIn(f"missing  the roles' browser, so no role can take pictures of a change: {old}", said)
        self.assertEqual((self.browser["node_installs"], self.browser["installs"]), (0, 0))
        self.herdr["says"] = False
        _, said, _ = self.run_setup(["tok-agent", "tok-dev", "lin-dev", "lin-agent"])
        self.assertEqual((self.browser["node_installs"], self.browser["installs"]), (0, 0))
        self.herdr["says"] = True
        _, said, _ = self.run_setup([])
        self.assertIn("installed Node.js 22, for the roles' browser", said)
        self.assertIn("installed the roles' browser", said)
        self.assertEqual((self.browser["node_installs"], self.browser["installs"]), (1, 1))
        self.assertTrue(any("Install Node.js 22 with Homebrew" in asked for asked in self.herdr["asked"]))

    def test_mobius_the_panel_and_the_company_layout_are_installed_and_the_layout_is_offered_once(self):
        home = pathlib.Path(self.folder.name) / "app"
        home.mkdir()
        theirs = {"id": "root", "type": "row", "children": [{"id": "sidebar", "type": "column"}, {"id": "work", "type": "column"}]}
        before = (os.environ.get("HERDR_APP_HOME"), setup.herdr.check_mod, setup.herdr.switch_layout, setup.mobius.install_base,
                  __import__("copy").deepcopy(setup.mobius.PINS), setup.mobius.fetch, setup.mobius.fetched, os.environ.get("AGENT_HQ_STATE"))
        os.environ["AGENT_HQ_STATE"] = str(setup.STATE)
        mobius = setup.STATE / "mobius" / "herdr-app" / "mods" / "flockbook"
        fetched = []

        def fetch_mobius():
            fetched.append(setup.mobius.PINS["commit"])
            mobius.mkdir(parents=True, exist_ok=True)
            (mobius / "overview.js").write_text("// Mobius's Overview\n")
            return None
        os.environ["HERDR_APP_HOME"] = str(home)
        setup.mobius.PINS["base"]["helpers"] = {"this-machine": __import__("hashlib").sha256(b"the helper of the named release").hexdigest()}
        shown, installs, fails = [], [], []

        def install_base():
            installs.append(setup.mobius.PINS["base"]["version"])
            if fails:
                return "the base release's installer ended with exit 1; its own messages are above"
            (home / "flockbook" / "bin").mkdir(parents=True, exist_ok=True)
            (home / "layouts").mkdir(exist_ok=True)
            (home / "layouts" / "flockbook.json").write_text(json.dumps(theirs))
            (home / "keys.json").write_text(json.dumps({"layout:flockbook": {"cmd-j": "flockbook.next"}}))
            helper = home / "flockbook" / "bin" / "flockbook-modfeed"
            helper.write_bytes(b"the helper of the named release")
            (home / "mods" / "flockbook").mkdir(parents=True, exist_ok=True)
            (home / "mods" / "flockbook" / "overview.js").write_text("// the base release's Overview\n")
            return None

        setup.herdr.check_mod = lambda folder: None
        setup.herdr.switch_layout = lambda name: shown.append(name)
        setup.mobius.install_base = install_base
        setup.mobius.fetch = fetch_mobius
        setup.mobius.fetched = lambda: mobius.exists()
        try:
            _, said, _ = self.run_setup([], "--check")
            self.assertIn("missing  the chat, the company panel and their layout in the Herdr app", said)
            self.assertEqual((installs, (home / "mods").exists()), ([], False))
            _, said, _ = self.run_setup(self.KEYS)
            asked = [question for question in self.herdr["asked"] if "Mobius" in question]
            self.assertEqual(len(asked), 2)
            self.assertIn("someone else's program", asked[0])
            self.assertIn("types into their terminals when you press send", asked[0])
            self.assertIn("installed the release Mobius is built on, 0.17.0, with its helper program", said)
            self.assertIn("set      Mobius's settings: check_updates.", said)
            self.assertIn("installed Mobius 4d6ecd2, the chat view, in 1 of its files. Restart the Herdr app to see them", said)
            self.assertEqual((home / "mods" / "flockbook" / "overview.js").read_text(), "// Mobius's Overview\n")
            self.assertIn("installed the company panel, at", said)
            self.assertIn("ok       the company panel passes the Herdr app's check", said)
            self.assertIn("installed the company layout, at", said)
            self.assertIn("set      the company layout's keys, the same as Mobius's", said)
            self.assertIn("ok       Herdr shows the company layout", said)
            self.assertEqual(shown, ["agent-hq"])
            ours = json.loads((home / "layouts" / "agent-hq.json").read_text())
            self.assertEqual([child["id"] for child in ours["children"]], ["sidebar", "work", "company"])
            self.assertEqual(json.loads((home / "layouts" / "flockbook.json").read_text()), theirs)
            self.assertEqual(json.loads((home / "keys.json").read_text())["layout:agent-hq"], {"cmd-j": "flockbook.next"})
            self.assertEqual(json.loads((home / "flockbook" / "config.json").read_text()), {"check_updates": False})
            _, said, _ = self.run_setup([])
            self.assertIn("ok       the release Mobius is built on, 0.17.0, with its helper program", said)
            self.assertIn("ok       Mobius 4d6ecd2, the chat view", said)
            self.assertNotIn("installed", said)
            self.assertEqual((installs, shown), (["0.17.0"], ["agent-hq"]))
            _, said, _ = self.run_setup([], "--check")
            self.assertNotIn("the chat, the company panel and their layout", said)
            (home / "layouts" / "agent-hq.json").write_text("{}")
            _, said, _ = self.run_setup([])
            self.assertIn("updated  the company layout, at", said)
            self.assertEqual(shown, ["agent-hq"])
            (home / "layouts" / "agent-hq.json").write_text('{"the": "layout that works today"}')
            setup.herdr.check_mod = lambda folder: "main.js: init is not a function"
            _, said, _ = self.run_setup([])
            self.assertIn("problem  the company panel did not pass the Herdr app's check: main.js: init is not a function", said)
            self.assertIn("skipped  the company layout: it needs Mobius and a company panel that passes the check", said)
            self.assertEqual((home / "layouts" / "agent-hq.json").read_text(), '{"the": "layout that works today"}')
        finally:
            setup.herdr.check_mod, setup.herdr.switch_layout, setup.mobius.install_base = before[1], before[2], before[3]
            setup.mobius.fetch, setup.mobius.fetched = before[5], before[6]
            os.environ.pop("AGENT_HQ_STATE", None) if before[7] is None else os.environ.__setitem__("AGENT_HQ_STATE", before[7])
            setup.mobius.PINS.clear()
            setup.mobius.PINS.update(before[4])
            if before[0] is None:
                os.environ.pop("HERDR_APP_HOME", None)
            else:
                os.environ["HERDR_APP_HOME"] = before[0]

    def test_the_base_release_declined_or_failing_leaves_the_layout_alone_and_says_so(self):
        home = pathlib.Path(self.folder.name) / "app"
        home.mkdir()
        before = (os.environ.get("HERDR_APP_HOME"), setup.herdr.check_mod, setup.mobius.install_base)
        os.environ["HERDR_APP_HOME"] = str(home)
        setup.herdr.check_mod = lambda folder: None
        setup.mobius.install_base = lambda: "SHA256SUMS from the release is not the file this repo names. Nothing was installed"
        try:
            _, said, _ = self.run_setup(self.KEYS)
            self.assertIn("problem  the release Mobius is built on could not be installed: SHA256SUMS from the release is not the file this repo names", said)
            self.assertIn("missing  the release Mobius is built on, 0.17.0, so the chat view and the company layout can't be shown", said)
            self.assertIn("ok       the company panel passes the Herdr app's check", said)
            self.assertFalse((home / "layouts").exists())
            self.herdr["says"] = False
            _, said, _ = self.run_setup([])
            self.assertNotIn("could not be installed", said)
            self.assertIn("missing  the release Mobius is built on, 0.17.0", said)
        finally:
            setup.herdr.check_mod, setup.mobius.install_base = before[1], before[2]
            if before[0] is None:
                os.environ.pop("HERDR_APP_HOME", None)
            else:
                os.environ["HERDR_APP_HOME"] = before[0]

    def test_the_roles_browser_is_installed_when_agreed_to(self):
        self.browser["problem"] = "Cannot find module 'playwright'"
        _, said, _ = self.run_setup([], "--check")
        self.assertIn("missing  the roles' browser, so no role can take pictures of a change: Cannot find module 'playwright'", said)
        self.assertEqual(self.browser["installs"], 0)
        _, said, _ = self.run_setup(["tok-agent", "tok-dev", "lin-dev", "lin-agent"])
        self.assertIn("installed the roles' browser", said)
        _, said, _ = self.run_setup([])
        self.assertIn("ok       the roles' browser opens", said)
        self.assertEqual(self.browser["installs"], 1)

    def test_no_token_is_ever_printed(self):
        _, said, _ = self.run_setup(["tok-agent", "tok-dev", "lin-dev", "lin-agent"])
        _, again, _ = self.run_setup([])
        for secret in ("tok-agent", "tok-dev", "lin-dev", "lin-agent"):
            self.assertNotIn(secret, said + again)

    def test_running_again_asks_for_nothing(self):
        self.run_setup(["tok-agent", "tok-dev", "lin-dev", "lin-agent"])
        code, said, asked = self.run_setup([])
        self.assertEqual((code, asked), (0, 0), said)

    def test_a_token_from_the_wrong_account_is_refused_and_not_saved(self):
        code, said, _ = self.run_setup(["tok-agent", "tok-agent", "lin-dev"])
        self.assertEqual(code, 1)
        self.assertIn("it belongs to hq-agent, and this file is for hq-dev-agent", said)
        self.assertEqual(setup.read_env(self.accounts / "hq-dev-agent.env"), {"LINEAR_API_KEY": "lin-dev"})

    def test_a_token_that_cannot_write_issues_is_refused(self):
        code, said, _ = self.run_setup(["tok-read", "tok-dev", "lin-dev"])
        self.assertEqual(code, 1)
        self.assertIn("it can't write issues in your-org/product-api", said)
        self.assertFalse((self.accounts / "hq-agent.env").exists())

    def test_a_token_github_rejects_or_that_reads_no_repo_is_refused(self):
        code, said, _ = self.run_setup(["made-up", "tok-dev", ""])
        self.assertIn("GitHub does not accept this token", said)
        code, said, _ = self.run_setup(["tok-norepo", ""])
        self.assertEqual(code, 1)
        self.assertIn("it can't read your-org/product-web", said)

    def test_a_token_that_cannot_read_the_checks_is_refused_with_what_to_change(self):
        code, said, _ = self.run_setup(["tok-nochecks", "tok-dev", "lin-dev"])
        self.assertEqual(code, 1)
        self.assertIn("it can't read the checks on your-org/product-api, so a pull request there can't be signed off. GitHub said: "
                      "gh: Resource not accessible by personal access token (HTTP 403). Edit the token on GitHub: under Repository "
                      "permissions, set Actions and Commit statuses to Read-only", said)
        self.assertFalse((self.accounts / "hq-agent.env").exists())

    def test_a_token_that_cannot_read_review_threads_is_refused_with_what_to_change(self):
        code, said, _ = self.run_setup(["tok-nothreads", "tok-dev", "lin-dev"])
        self.assertEqual(code, 1)
        self.assertIn("it can't read the review threads on your-org/product-api, so a pull request there can't be signed off. GitHub said: "
                      "gh: Resource not accessible by personal access token. Edit the token on GitHub: under Repository permissions, "
                      "set Pull requests to Read and write", said)
        self.assertFalse((self.accounts / "hq-agent.env").exists())

    def test_skipping_a_github_token_leaves_the_machine_not_ready(self):
        code, said, _ = self.run_setup(["", "tok-dev", "lin-dev"])
        self.assertEqual(code, 1)
        self.assertFalse((self.accounts / "hq-agent.env").exists())

    def test_the_linear_key_is_optional_and_can_be_added_later(self):
        code, said, _ = self.run_setup(["tok-agent", "tok-dev", ""])
        self.assertEqual(code, 0, said)
        self.assertIn("Linear won't be kept up to date", said)
        self.assertIn("Captures tagged in Linear won't be picked up", said)
        code, said, asked = self.run_setup(["lin-dev"])
        self.assertEqual((code, asked), (0, 2), said)
        self.assertEqual(setup.read_env(self.accounts / "hq-dev-agent.env"), {"GH_TOKEN": "tok-dev", "LINEAR_API_KEY": "lin-dev"})
        self.assertNotIn("Linear won't be kept up to date", said)
        code, said, asked = self.run_setup(["lin-dev"])
        self.assertIn("refused  hq-agent.env, Linear key: it belongs to founder-one, and this file's Linear key should be agent's", said)
        code, said, asked = self.run_setup(["lin-agent"])
        self.assertEqual((code, asked), (0, 1), said)
        self.assertEqual(
            setup.read_env(self.accounts / "hq-agent.env"),
            {"GH_TOKEN": "tok-agent", "LINEAR_API_KEY": "lin-agent"},
        )
        self.assertEqual(
            setup.read_env(self.accounts / "hq-dev-agent.env"),
            {"GH_TOKEN": "tok-dev", "LINEAR_API_KEY": "lin-dev"},
        )
        self.assertNotIn("Captures tagged in Linear won't be picked up", said)

    def test_a_linear_key_from_the_wrong_person_is_refused(self):
        code, said, _ = self.run_setup(["tok-agent", "tok-dev", "lin-founder-one"])
        self.assertEqual(code, 0)
        self.assertIn("this file's Linear key should be dev-agent's", said)
        self.assertEqual(setup.read_env(self.accounts / "hq-dev-agent.env"), {"GH_TOKEN": "tok-dev"})

    def test_a_machine_that_cannot_reach_linear_does_not_blame_the_key(self):
        import urllib.error
        judge, opener = self.saved[3], setup.linear.urllib.request.urlopen

        def no_certificates(*args, **kwargs):
            raise urllib.error.URLError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed")

        setup.judge_linear, setup.linear.urllib.request.urlopen = judge, no_certificates
        try:
            code, said, _ = self.run_setup(["tok-agent", "tok-dev", "lin-dev", "lin-agent"])
        finally:
            setup.linear.urllib.request.urlopen = opener
        self.assertIn("could not reach Linear", said)
        self.assertIn("not the key", said)
        self.assertNotIn("does not accept", said)
        self.assertEqual(setup.read_env(self.accounts / "hq-dev-agent.env"), {"GH_TOKEN": "tok-dev"})

    def test_python_without_certificates_borrows_the_systems_list(self):
        import ssl
        loaded = []

        class Bare:
            def cert_store_stats(self):
                return {"x509_ca": 0}

            def load_verify_locations(self, cafile=None):
                loaded.append(cafile)

        make, files = ssl.create_default_context, setup.linear.CERTIFICATE_FILES
        ssl.create_default_context = Bare
        setup.linear.CERTIFICATE_FILES = ("/no/such/file.pem", str(HERE / "setup"))
        try:
            setup.linear.certificates()
        finally:
            ssl.create_default_context, setup.linear.CERTIFICATE_FILES = make, files
        self.assertEqual(loaded, [str(HERE / "setup")])

    def test_herdr_is_installed_and_started_when_the_machine_lacks_it(self):
        self.herdr.update(installed=False, up=False)
        code, said, _ = self.run_setup(["tok-agent", "tok-dev", "lin-dev", "lin-agent"])
        self.assertEqual(code, 0, said)
        self.assertEqual((self.herdr["installs"], self.herdr["starts"], len(self.herdr["asked"])), (1, 1, 1))
        self.assertIn("installed", said)
        self.assertIn("started  herdr-core", said)
        self.assertIn("The Herdr app, where each run can be watched, is not installed.", self.herdr["asked"][0])

    def test_a_server_that_is_down_is_started_without_asking(self):
        self.herdr["up"] = False
        code, said, _ = self.run_setup(["tok-agent", "tok-dev", "lin-dev", "lin-agent"])
        self.assertEqual((code, self.herdr["starts"], self.herdr["asked"]), (0, 1, []), said)

    def test_declining_the_install_leaves_the_machine_not_ready(self):
        self.herdr.update(installed=False, up=False, says=False)
        code, said, _ = self.run_setup(["tok-agent", "tok-dev", "lin-dev", "lin-agent"])
        self.assertEqual((code, self.herdr["installs"]), (1, 0))
        self.assertIn("missing  the Herdr app", said)

    def test_check_installs_and_starts_nothing(self):
        self.herdr.update(installed=False, up=False)
        code, said, _ = self.run_setup([], "--check")
        self.assertEqual((code, self.herdr["installs"], self.herdr["starts"], self.herdr["asked"]), (1, 0, 0, []))
        self.herdr.update(installed=True)
        code, said, _ = self.run_setup([], "--check")
        self.assertEqual(self.herdr["starts"], 0)
        self.assertIn("herdr-core is not running", said)

    def test_a_machine_with_the_core_but_not_the_app_is_offered_the_app(self):
        self.herdr["app"] = False
        code, said, _ = self.run_setup(["tok-agent", "tok-dev", "lin-dev", "lin-agent"])
        self.assertEqual((code, self.herdr["installs"], len(self.herdr["asked"])), (0, 1, 1), said)
        self.assertIn("installed the Herdr app", said)
        self.herdr.update(app=False, says=False, asked=[])
        code, said, _ = self.run_setup([])
        self.assertEqual(code, 1)
        self.assertIn("missing  the Herdr app", said)
        self.assertIn("ok       herdr-core is running", said)

    def test_a_machine_with_the_app_but_not_the_core_gets_the_core(self):
        self.herdr.update(core=False, up=False)
        code, said, _ = self.run_setup(["tok-agent", "tok-dev", "lin-dev", "lin-agent"])
        self.assertEqual((code, self.herdr.get("core_installs"), self.herdr["installs"]), (0, 1, 0), said)
        self.assertIn("ok       the Herdr app", said)
        self.assertIn("installed herdr-core", said)
        self.assertIn("started  herdr-core", said)
        self.assertIn("herdr-core, the server the Herdr app runs on, is not installed.", self.herdr["asked"][0])

    def test_claude_s_trust_question_is_settled_after_asking(self):
        self.trust["trusted"] = False
        code, said, _ = self.run_setup(["tok-agent", "tok-dev", "lin-dev", "lin-agent"])
        self.assertEqual(code, 0, said)
        self.assertIn("ok       answered Claude's trust question", said)
        self.assertIn("Answer yes once for", self.herdr["asked"][0])

    def test_declining_or_only_checking_leaves_claude_s_trust_question_open(self):
        self.trust["trusted"] = False
        self.herdr["says"] = False
        code, said, _ = self.run_setup(["tok-agent", "tok-dev", "lin-dev", "lin-agent"])
        self.assertEqual(code, 1)
        self.assertIn("missing  Claude asks whether to trust each new run folder", said)
        self.herdr.update(says=True, asked=[])
        code, said, _ = self.run_setup([], "--check")
        self.assertEqual((code, self.herdr["asked"]), (1, []))

    def test_check_asks_for_nothing(self):
        code, said, asked = self.run_setup([], "--check")
        self.assertEqual((code, asked), (1, 0))
        self.assertIn("missing  hq-agent.env, GitHub token", said)

    def test_a_file_others_can_read_is_closed(self):
        self.run_setup(["tok-agent", "tok-dev", "lin-dev", "lin-agent"])
        (self.accounts / "hq-agent.env").chmod(0o644)
        (self.accounts / "hq-dev-agent.env").chmod(0o644)
        _, said, _ = self.run_setup([])
        self.assertEqual(stat.S_IMODE((self.accounts / "hq-agent.env").stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE((self.accounts / "hq-dev-agent.env").stat().st_mode), 0o600)
        self.assertIn("it is closed now", said)



if __name__ == "__main__":
    unittest.main()
