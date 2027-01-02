#!/usr/bin/env python3
"""Checks the evidence tools against stand-ins for gh and node."""
import base64
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
FAKE_GH = r"""#!/bin/sh
printf '%s\n' "$*" >> "$FAKE/calls"
cat > "$FAKE/body-$(wc -l < "$FAKE/calls" | tr -d ' ')"
if [ -f "$FAKE/taken" ] && ! grep -q -- '-2\.png' "$FAKE/calls"; then echo 'gh: Invalid request. "sha" wasn'"'"'t supplied. (HTTP 422)' >&2; exit 1; fi
if [ -f "$FAKE/refused" ]; then echo 'gh: Resource not accessible by personal access token (HTTP 403)' >&2; exit 1; fi
echo '{}'
"""
FAKE_NODE = r"""#!/bin/sh
[ "$1" = "--version" ] && { cat "$FAKE/node-version" 2>/dev/null || echo v22.3.0; exit 0; }
printf '%s|%s\n' "$NODE_PATH" "$*" >> "$FAKE/node-calls"
[ -f "$FAKE/no-browser" ] && { echo "Error: Cannot find module 'playwright'" >&2; exit 1; }
echo ready
"""
PR = "https://github.com/your-org/product-web/pull/88"


class Evidence(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.folder.name)
        for name, body in (("gh", FAKE_GH), ("node", FAKE_NODE)):
            (self.root / name).write_text(body)
            (self.root / name).chmod(0o755)
        (self.root / "Empty state.png").write_bytes(b"\x89PNG picture one")
        (self.root / "menu.png").write_bytes(b"\x89PNG picture two")

    def tearDown(self):
        self.folder.cleanup()

    def run_tool(self, tool, *arguments, path=None):
        env = dict(os.environ, PATH=path or f"{self.root}:{os.environ['PATH']}", FAKE=str(self.root), AGENT_HQ_STATE=str(self.root / "state"),
                   HOME=str(self.root))
        env.pop("NODE_PATH", None)
        return subprocess.run([sys.executable, str(HERE / tool), *arguments], capture_output=True, text=True, env=env)

    def calls(self, name="calls"):
        path = self.root / name
        return path.read_text().splitlines() if path.exists() else []

    def test_pictures_are_stored_under_their_pull_request_and_a_line_is_printed_for_each(self):
        done = self.run_tool("post.py", "--pr", PR, "--by", "builder", "--commit", "4894bc07a8", str(self.root / "Empty state.png"), str(self.root / "menu.png"))
        self.assertEqual(done.returncode, 0, done.stderr)
        base = "https://github.com/your-org/agent-hq-evidence/blob/main/your-org-product-web/pr-88/builder/4894bc0"
        self.assertEqual(done.stdout.splitlines(), [f"![Empty-state]({base}/Empty-state.png?raw=true)", f"![menu]({base}/menu.png?raw=true)"])
        self.assertEqual(self.calls()[0], "api -X PUT repos/your-org/agent-hq-evidence/contents/your-org-product-web/pr-88/builder/4894bc0/Empty-state.png --input -")
        sent = json.loads((self.root / "body-1").read_text())
        self.assertEqual((base64.b64decode(sent["content"]), sent["branch"]), (b"\x89PNG picture one", "main"))
        self.assertEqual(sent["message"], "Evidence for your-org/product-web#88 from the builder")

    def test_with_addresses_it_prints_each_stored_picture_s_address_alone_and_the_evaluator_may_store(self):
        done = self.run_tool("post.py", "--pr", PR, "--by", "evaluator", "--addresses", str(self.root / "menu.png"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.splitlines(), ["https://github.com/your-org/agent-hq-evidence/blob/main/your-org-product-web/pr-88/evaluator/menu.png"])

    def test_a_recording_is_refused_with_how_to_show_it_and_nothing_is_stored(self):
        (self.root / "Fix shown.mp4").write_bytes(b"a recording")
        done = self.run_tool("post.py", "--pr", PR, "--by", "builder", "--commit", "4894bc07a8", str(self.root / "menu.png"), str(self.root / "Fix shown.mp4"))
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("Fix shown.mp4 is a recording, and recordings are not stored", done.stderr)
        self.assertIn("animate.py", done.stderr)
        self.assertEqual(self.calls(), [], "the picture beside it is not stored either")

    def test_a_recording_becomes_an_animated_picture_made_smaller_until_it_fits(self):
        (self.root / "ffmpeg").write_text('#!/bin/sh\n[ "$2" = "-encoders" ] && { echo " V....D h264_videotoolbox  VideoToolbox H.264"; exit 0; }\n'
                                          'printf "%s\\n" "$*" >> "$FAKE/ffmpeg-calls"\nfor last; do :; done\n'
                                          'if grep -q "fps=8" "$FAKE/ffmpeg-calls" && ! grep -q "fps=6" "$FAKE/ffmpeg-calls"; then '
                                          'head -c 9000000 /dev/zero > "$last"; else printf GIF89a > "$last"; fi\n')
        (self.root / "ffmpeg").chmod(0o755)
        (self.root / "clip.webm").write_bytes(b"a recording")
        done = self.run_tool("animate.py", str(self.root / "clip.webm"))
        self.assertEqual((done.returncode, done.stdout.split()), (0, [str(self.root / "clip.gif")]), done.stderr)
        calls = self.calls("ffmpeg-calls")
        self.assertEqual(len(calls), 2)
        self.assertFalse((self.root / "clip.mp4").exists(), "no MP4 is made")
        self.assertIn("fps=8,scale='min(960,iw)'", calls[0])
        self.assertIn("fps=6,scale='min(800,iw)'", calls[1])
        self.assertEqual((self.root / "clip.gif").read_bytes(), b"GIF89a")
        self.assertNotEqual(self.run_tool("animate.py", str(self.root / "missing.webm")).returncode, 0)

    def test_a_machine_without_ffmpeg_is_told_how_to_get_it(self):
        bare = self.root / "bare"
        bare.mkdir()
        (self.root / "clip.webm").write_bytes(b"a recording")
        tool = (HERE / "animate.py").read_text().replace('KEPT = ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg")', "KEPT = ()")
        (self.root / "animate.py").write_text(tool)
        (self.root / "evidence.json").write_text((HERE / "evidence.json").read_text())
        done = subprocess.run([sys.executable, str(self.root / "animate.py"), str(self.root / "clip.webm")], capture_output=True, text=True,
                              env=dict(os.environ, PATH=str(bare)))
        self.assertEqual(done.returncode, 3)
        self.assertIn("brew install ffmpeg", done.stderr)

    def test_a_name_already_taken_gets_a_number(self):
        (self.root / "taken").touch()
        done = self.run_tool("post.py", "--pr", PR, "--by", "build-reviewer", str(self.root / "menu.png"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(done.stdout.strip().endswith("/pr-88/build-reviewer/menu-2.png?raw=true)"))
        self.assertEqual(len(self.calls()), 2)

    def test_what_is_not_a_picture_or_not_allowed_is_refused_before_anything_is_stored(self):
        (self.root / "notes.txt").write_text("x")
        (self.root / "empty.png").write_bytes(b"")
        for arguments in (["--pr", PR, "--by", "builder", str(self.root / "menu.png"), str(self.root / "notes.txt")],
                          ["--pr", PR, "--by", "builder", str(self.root / "empty.png")],
                          ["--pr", PR, "--by", "builder", str(self.root / "missing.png")],
                          ["--pr", "your-org/product-web#88", "--by", "builder", str(self.root / "menu.png")],
                          ["--pr", PR, "--by", "builder", "--commit", "not a commit", str(self.root / "menu.png")],
                          ["--pr", PR, "--by", "planner", str(self.root / "menu.png")]):
            self.assertNotEqual(self.run_tool("post.py", *arguments).returncode, 0, arguments)
        self.assertEqual(self.calls(), [])

    def test_a_refusal_from_github_is_passed_on(self):
        (self.root / "refused").touch()
        done = self.run_tool("post.py", "--pr", PR, "--by", "builder", str(self.root / "menu.png"))
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("could not store menu.png: gh: Resource not accessible by personal access token (HTTP 403)", done.stderr)
        self.assertEqual(len(self.calls()), 1)

    def test_a_script_runs_with_the_kept_playwright_findable(self):
        done = self.run_tool("browser.py", "shots.js", "http://localhost:5173", "out.png")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.calls("node-calls"), [f"{self.root / 'state' / 'browser' / 'node_modules'}|shots.js http://localhost:5173 out.png"])

    def test_the_check_says_whether_the_browser_opens(self):
        done = self.run_tool("browser.py", "--check")
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "ready"))
        (self.root / "no-browser").touch()
        done = self.run_tool("browser.py", "--check")
        self.assertEqual((done.returncode, done.stdout.strip()), (1, "not ready: Error: Cannot find module 'playwright'"))
        self.assertEqual(self.run_tool("browser.py").returncode, 1)

    def newer(self, name, version):
        folder = self.root / ".nvm" / "versions" / "node" / name / "bin"
        folder.mkdir(parents=True)
        (folder / "node").write_text(f"#!/bin/sh\n[ \"$1\" = \"--version\" ] && {{ echo {version}; exit 0; }}\necho ready\n")
        (folder / "node").chmod(0o755)
        return folder

    def test_an_old_node_is_named_and_a_newer_one_kept_elsewhere_is_used(self):
        sys.path.insert(0, str(HERE))
        import browser
        before = (browser.KEPT, os.environ["PATH"], os.environ.get("HOME"))
        browser.KEPT = ("~/.nvm/versions/node/*/bin/node",)
        os.environ.update(PATH=f"{self.root}:/usr/bin:/bin", HOME=str(self.root), FAKE=str(self.root))
        try:
            self.assertEqual(browser.find_node(), (str(self.root / "node"), (22, 3, 0)))
            (self.root / "node-version").write_text("v18.12.1\n")
            self.assertEqual(browser.find_node(), (None, (18, 12, 1)))
            self.assertEqual(browser.node_problem(), "Playwright needs Node.js 20 or newer, and this machine has Node.js 18.12.1")
            self.assertEqual(browser.problem(), browser.node_problem())
            self.assertEqual(browser.install(), browser.node_problem())
            import contextlib
            import io
            said, argv = io.StringIO(), sys.argv
            sys.argv = ["browser.py", "shots.js"]
            try:
                with contextlib.redirect_stderr(said):
                    self.assertEqual(browser.main(), 1)
            finally:
                sys.argv = argv
            self.assertIn("refused: Playwright needs Node.js 20 or newer, and this machine has Node.js 18.12.1. Run tools/setup.", said.getvalue())
            self.assertEqual(self.calls("node-calls"), [])
            self.newer("v20.11.0", "v20.11.0")
            best = self.newer("v22.9.0", "v22.9.0")
            self.newer("v16.0.0", "v16.0.0")
            self.assertEqual(browser.find_node(), (str(best / "node"), (22, 9, 0)))
            self.assertIsNone(browser.node_problem())
            self.assertTrue(browser.environment()["PATH"].startswith(f"{best}{os.pathsep}"))
        finally:
            browser.KEPT = before[0]
            os.environ["PATH"] = before[1]
            os.environ["HOME"] = before[2] or ""


if __name__ == "__main__":
    unittest.main()
