#!/usr/bin/env python3
"""Checks the tool that opens a task, against a stand-in for gh."""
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
case "$*" in
  *"labels[]=agent-planning"*) [ -f "$FAKE/no-planning" ] && { echo 'gh: Resource not accessible (HTTP 403)' >&2; exit 1; }; echo '{}';;
  "api -X GET "*"/comments"*) [ -f "$FAKE/comments.json" ] && cat "$FAKE/comments.json" || echo '[]';;
  "api -X GET "*) cat "$FAKE/issue.json";;
  *"/comments"*|*"/labels"*|"api -X PATCH "*) for step in comments labels PATCH; do
      case "$*" in *"$step"*) [ -f "$FAKE/no-$step" ] && { echo 'gh: Resource not accessible (HTTP 403)' >&2; exit 1; };; esac; done; echo '{}';;
  *"/sub_issues"*) [ -f "$FAKE/no-link" ] && { echo 'gh: Resource not accessible (HTTP 403)' >&2; exit 1; }; echo '{}';;
  *"repos/your-org/product-web/issues"*) echo '{"id": 900123, "number": 77, "html_url": "https://github.com/your-org/product-web/issues/77"}';;
  *) echo '{}';;
esac
"""


class Open(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.folder.name)
        (self.root / "gh").write_text(FAKE_GH)
        (self.root / "gh").chmod(0o755)
        (self.root / "plan.md").write_text("## Plan\n\nFetch the sound in one request.\n")

    def tearDown(self):
        self.folder.cleanup()

    def run_tool(self, *arguments):
        env = dict(os.environ, PATH=f"{self.root}:{os.environ['PATH']}", FAKE=str(self.root))
        return subprocess.run([sys.executable, str(HERE / "open.py"), *arguments], capture_output=True, text=True, env=env)

    def calls(self, planning=False):
        """The calls to gh, one line each. The label that marks the brief as still being planned is left out, unless asked for."""
        path = self.root / "calls"
        found = path.read_text().splitlines() if path.exists() else []
        return found if planning else [call for call in found if "agent-planning" not in call]

    def test_the_brief_is_marked_as_still_being_planned_before_anything_is_written(self):
        done = self.run_tool("--brief", "https://github.com/your-org/product-app/issues/1120", "--repo", "your-org/product-web",
                             "--title", "T", "--plan", str(self.root / "plan.md"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.calls(planning=True)[0], "api -X POST repos/your-org/product-app/issues/1120/labels -f labels[]=agent-planning")
        (self.root / "calls").unlink()
        (self.root / "no-planning").touch()
        done = self.run_tool("--brief", "https://github.com/your-org/product-app/issues/1120", "--repo", "your-org/product-web",
                             "--title", "T", "--plan", str(self.root / "plan.md"))
        self.assertEqual((done.returncode, len(self.calls(planning=True))), (1, 1))
        self.assertIn("Nothing was changed", done.stderr)
        self.given()
        (self.root / "calls").unlink()
        self.assertEqual(self.adopt().returncode, 1)
        self.assertEqual([call for call in self.calls(planning=True) if call.startswith("api -X P")],
                         ["api -X POST repos/your-org/product-app/issues/1150/labels -f labels[]=agent-planning"])

    def test_it_opens_the_task_with_the_plan_and_puts_it_under_the_brief(self):
        done = self.run_tool("--brief", "https://github.com/your-org/product-app/issues/1120", "--repo", "your-org/product-web",
                             "--title", "Fetch the sound in one request", "--plan", str(self.root / "plan.md"))
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "https://github.com/your-org/product-web/issues/77"), done.stderr)
        calls = self.calls()
        self.assertEqual(calls[0], "api -X POST repos/your-org/product-web/issues -f title=Fetch the sound in one request "
                                   "-f body=Brief: https://github.com/your-org/product-app/issues/1120")
        self.assertEqual(calls[1:5], ["", "## Plan", "", "Fetch the sound in one request."])
        self.assertEqual(calls[-2], " -f labels[]=agent-plan-ready")
        self.assertEqual(calls[-1], "api -X POST repos/your-org/product-app/issues/1120/sub_issues -F sub_issue_id=900123")

    def test_a_task_that_could_not_be_linked_is_reported_with_its_address(self):
        (self.root / "no-link").touch()
        done = self.run_tool("--brief", "https://github.com/your-org/product-app/issues/1120", "--repo", "your-org/product-web",
                             "--title", "T", "--plan", str(self.root / "plan.md"))
        self.assertEqual((done.returncode, done.stdout.strip()), (1, "https://github.com/your-org/product-web/issues/77"))
        self.assertIn("The task is open, but it could not put the task under its brief", done.stderr)

    def test_it_refuses_a_brief_that_is_not_an_issue_and_an_empty_plan(self):
        done = self.run_tool("--brief", "your-org/product-app#1120", "--repo", "your-org/product-web", "--title", "T",
                             "--plan", str(self.root / "plan.md"))
        self.assertEqual(done.returncode, 1)
        (self.root / "plan.md").write_text("  \n")
        done = self.run_tool("--brief", "https://github.com/your-org/product-app/issues/1120", "--repo", "your-org/product-web",
                             "--title", "T", "--plan", str(self.root / "plan.md"))
        self.assertEqual((done.returncode, self.calls()), (1, []))
        self.assertIn("is empty", done.stderr)

    BRIEF = "https://github.com/your-org/product-app/issues/1150"
    THEIRS = "https://github.com/your-org/product-web/issues/273"

    def given(self, body="Sort rows on the settings page.", state="open", labels=(), parent=None, pull_request=False):
        """Stand in for the issue a founder wrote, as GitHub describes it."""
        issue = {"id": 900273, "number": 273, "html_url": self.THEIRS, "state": state, "body": body, "labels": [{"name": name} for name in labels],
                 "parent_issue_url": parent and f"https://api.github.com/repos/{parent}"}
        (self.root / "issue.json").write_text(json.dumps(dict(issue, pull_request={}) if pull_request else issue))

    def adopt(self, address=None):
        return self.run_tool("--brief", self.BRIEF, "--adopt", address or self.THEIRS, "--plan", str(self.root / "plan.md"))

    def writes(self):
        """The calls that change something on GitHub, by their first line."""
        return [call for call in self.calls() if call.startswith("api -X P")]

    def test_it_adopts_an_issue_keeping_its_text_in_a_comment_then_the_plan_the_link_and_the_label_last(self):
        self.given()
        done = self.adopt()
        self.assertEqual((done.returncode, done.stdout.strip()), (0, self.THEIRS), done.stderr)
        web = "repos/your-org/product-web/issues/273"
        self.assertEqual(self.writes(), [
            f"api -X POST {web}/comments -f body=The planner made this issue a task of {self.BRIEF}, and the plan is now its body. "
            "This is the issue's text as it was before:",
            f"api -X PATCH {web} -f body=Brief: {self.BRIEF}",
            "api -X POST repos/your-org/product-app/issues/1150/sub_issues -F sub_issue_id=900273",
            f"api -X POST {web}/labels -f labels[]=agent-plan-ready"])
        calls = self.calls()
        self.assertEqual(calls[0], f"api -X GET {web}")
        self.assertEqual(calls[1], f"api -X GET {web}/comments?per_page=100&page=1")
        self.assertEqual(calls[3:7], ["", "---", "", "Sort rows on the settings page."])
        self.assertEqual(calls[calls.index(self.writes()[1]) + 1:][:4], ["", "## Plan", "", "Fetch the sound in one request."])

    def test_an_issue_already_under_the_brief_is_not_linked_again_and_an_empty_one_gets_no_comment(self):
        self.given(body=None, parent="your-org/product-app/issues/1150")
        self.assertEqual(self.adopt().returncode, 0)
        self.assertEqual([call.split(" -f")[0] for call in self.writes()],
                         ["api -X PATCH repos/your-org/product-web/issues/273", "api -X POST repos/your-org/product-web/issues/273/labels"])

    def test_it_refuses_what_is_not_an_open_unplanned_issue_in_a_repo_the_roles_work_in_and_changes_nothing(self):
        for given, why in ((dict(state="closed"), "is closed"), (dict(pull_request=True), "is a pull request"),
                           (dict(labels=["bug", "agent-brief"]), "is a brief itself"),
                           (dict(labels=["agent-plan-ready"]), "already carries agent-plan-ready"),
                           (dict(labels=["agent-plan-changes-requested"]), "already carries agent-plan-changes-requested"),
                           (dict(labels=["agent-build-ready"]), "already carries agent-build-ready"),
                           (dict(parent="your-org/product-web/issues/9"), "is under your-org/product-web#9, not under this brief")):
            self.given(**given)
            done = self.adopt()
            self.assertEqual((done.returncode, self.writes()), (1, []), given)
            self.assertIn(f"refused: your-org/product-web#273 {why}", done.stderr)
        self.given()
        (self.root / "calls").unlink()
        for address, why in (("https://github.com/your-org/agent-hq/issues/32", "is in your-org/agent-hq, which isn't a repo the roles work in"),
                             (self.BRIEF, "is the brief itself"), ("your-org/product-web#273", "--adopt must be an issue's address"),
                             ("https://github.com/your-org/product-web/pull/273", "--adopt must be an issue's address")):
            done = self.adopt(address)
            self.assertEqual((done.returncode, self.calls()), (1, []), address)
            self.assertIn(why, done.stderr)
        done = self.run_tool("--brief", self.BRIEF, "--adopt", self.THEIRS, "--repo", "your-org/product-web", "--title", "T", "--plan", str(self.root / "plan.md"))
        self.assertEqual((done.returncode, self.calls()), (1, []))
        done = self.run_tool("--brief", self.BRIEF, "--title", "T", "--plan", str(self.root / "plan.md"))
        self.assertEqual((done.returncode, self.calls()), (1, []))

    def test_a_step_that_fails_stops_before_the_label_and_running_it_again_finishes_without_a_second_comment(self):
        self.given()
        (self.root / "no-comments").touch()
        done = self.adopt()
        self.assertEqual((done.returncode, len(self.writes())), (1, 1))
        self.assertIn("Nothing on your-org/product-web#273 was changed", done.stderr)
        (self.root / "no-comments").unlink()
        (self.root / "no-link").touch()
        done = self.adopt()
        self.assertEqual((done.returncode, done.stdout.strip()), (1, self.THEIRS))
        self.assertIn("It has no agent-plan-ready yet, so no review starts", done.stderr)
        self.assertFalse([call for call in self.writes() if "/labels" in call])
        (self.root / "no-link").unlink()
        self.given(body=f"Brief: {self.BRIEF}\n\n## Plan\n\nFetch the sound in one request.\n")
        (self.root / "calls").unlink()
        self.assertEqual(self.adopt().returncode, 0)
        self.assertEqual([call.split(" -f")[0].split(" -F")[0].rsplit("/", 1)[-1] for call in self.writes()], ["273", "sub_issues", "labels"])

    def kept_comment(self):
        """Stand in for the comment an earlier try left on the issue."""
        (self.root / "comments.json").write_text(json.dumps([{"body": "A founder's note"}, {"body": None}, {
            "body": f"The planner made this issue a task of {self.BRIEF}, and the plan is now its body. This is the issue's text as it was before:\n\n---\n\nX"}]))

    def test_a_founder_s_text_that_opens_with_a_link_to_the_brief_is_still_kept(self):
        self.given(body=f"Brief: {self.BRIEF}\r\n\r\nMy own notes on the web side.")
        self.assertEqual(self.adopt().returncode, 0)
        self.assertEqual([call.split(" -f")[0].split(" -F")[0].rsplit("/", 1)[-1] for call in self.writes()], ["comments", "273", "sub_issues", "labels"])
        self.assertIn("My own notes on the web side.", self.calls())

    def test_a_body_that_already_is_the_plan_gets_no_comment_whatever_its_line_endings(self):
        self.given(body=f"Brief: {self.BRIEF}\r\n\r\n## Plan\r\n\r\nFetch the sound in one request.\r\n")
        self.assertEqual(self.adopt().returncode, 0)
        self.assertEqual(([call for call in self.writes() if "/comments" in call], [call for call in self.calls() if "GET" in call and "/comments" in call]),
                         ([], []))

    def test_trying_again_after_the_plan_could_not_be_written_keeps_the_text_once(self):
        self.given()
        (self.root / "no-PATCH").touch()
        done = self.adopt()
        self.assertEqual((done.returncode, len(self.writes())), (1, 2))
        self.assertIn("The text of your-org/product-web#273 is kept in a comment on it, but it could not write the plan", done.stderr)
        self.kept_comment()
        (self.root / "no-PATCH").unlink()
        (self.root / "calls").unlink()
        self.assertEqual(self.adopt().returncode, 0)
        self.assertEqual([call.split(" -f")[0].split(" -F")[0].rsplit("/", 1)[-1] for call in self.writes()], ["273", "sub_issues", "labels"])

    def test_an_empty_issue_whose_plan_could_not_be_written_is_reported_as_unchanged(self):
        self.given(body="")
        (self.root / "no-PATCH").touch()
        done = self.adopt()
        self.assertEqual((done.returncode, len(self.writes())), (1, 1))
        self.assertIn("Nothing on your-org/product-web#273 was changed: it could not write the plan", done.stderr)
        self.assertNotIn("kept in a comment", done.stderr)


if __name__ == "__main__":
    unittest.main()
