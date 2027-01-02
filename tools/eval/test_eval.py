#!/usr/bin/env python3
"""Checks the eval issue's form and the tools that open and show one, against a stand-in for gh."""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
import eval_issue  # noqa: E402
import eval_order  # noqa: E402

FAKE_GH = r"""#!/usr/bin/env python3
import json, os, pathlib, sys
fake = pathlib.Path(os.environ["FAKE"])
with open(fake / "calls", "a") as calls:
    calls.write(json.dumps(sys.argv[1:]) + "\n")
method, path = (sys.argv[3], sys.argv[4]) if sys.argv[2] == "-X" else ("GET", sys.argv[2])
path = path.split("?")[0]
answers = json.loads((fake / "answers.json").read_text())
if "--input" in sys.argv:
    (fake / "stored").open("a").write(path + "\n")
    sys.stdin.read()
refuse = (fake / "refuse").read_text().splitlines() if (fake / "refuse").exists() else []
if method == "GET":
    if path not in answers:
        print("gh: Not Found (HTTP 404)", file=sys.stderr)
        sys.exit(1)
    print(json.dumps(answers[path]))
elif any(f"{method} {path}".endswith(part) for part in refuse):
    print("gh: Resource not accessible (HTTP 403)", file=sys.stderr)
    sys.exit(1)
elif method == "POST" and path.endswith("/comments"):
    count = len((fake / "calls").read_text().splitlines())
    print(json.dumps({"html_url": "https://github.com/" + path[6:].replace("/comments", "") + f"#issuecomment-{count}"}))
elif method == "POST" and path.endswith("/issues"):
    print(json.dumps({"id": 900301, "number": 1301, "html_url": "https://github.com/your-org/product-app/issues/1301"}))
else:
    print("{}")
"""
BRIEF = "https://github.com/your-org/product-app/issues/1150"
APP, WEB, API = "your-org/product-app#1103", "your-org/product-web#273", "your-org/product-api#571"
EVAL = "https://github.com/your-org/product-app/issues/1301"
PLAN = """## What is evaluated

A person who renames a list sees the new name in the heading, and the menu says the same.
Where it runs: the staging site, in the company's test account.

## Cases

### C1. Renaming a list shows the new name
Situation: The heading kept the old name after a rename, while the menu showed the new one. A person reads the heading to check the change.
Steps:
1. Open a list on the staging site.
2. Rename it to "Q3 plan".
Pass criteria:
- The heading says "Q3 plan".
- The menu says the same name.
Evidence: a recording of the rename, and the list read from the database before and after.
Before and after: yes

### C2. Renaming a list to an empty name
Situation: A list with no name leaves nothing to click in the menu.
Steps:
1. Rename a list to an empty name.
Pass criteria:
- **The** page refuses the name and keeps the old one.
Evidence: a still of the refusal.
Before and after: no

## Regression checks

### R1. Opening the list after a rename
Situation: A person opens the list after a rename to go on working.
Steps:
1. Open the list from the menu.
Pass criteria:
- It opens with every item it had before.
Evidence: a recording.
Before and after: yes

## Out of scope and risks

Sharing a list is not evaluated. It comes later.
"""


def url_of(ref):
    repo, number = ref.split("#")
    return f"https://github.com/{repo}/issues/{number}"


def sub(ref, *labels, body="", state="open"):
    repo, number = ref.split("#")
    return {"url": f"https://api.github.com/repos/{repo}/issues/{number}", "number": int(number), "state": state, "body": body,
            "labels": [{"name": name} for name in labels]}


class Form(unittest.TestCase):
    def test_a_plan_reads_with_its_cases_checks_and_fields_and_writes_a_body_that_reads_back(self):
        plan = eval_issue.plan_of(PLAN)
        self.assertEqual([case["id"] for case in plan["cases"]], ["C1", "C2"])
        self.assertEqual(plan["cases"][0]["criteria"], ["The heading says \"Q3 plan\".", "The menu says the same name."])
        self.assertEqual((plan["cases"][0]["compare"], plan["cases"][1]["compare"]), (True, False))
        self.assertEqual(plan["cases"][0]["steps"][1], "Rename it to \"Q3 plan\".")
        self.assertEqual([check["id"] for check in plan["checks"]], ["R1"])
        body = eval_issue.write(BRIEF, plan, [APP, WEB], [API])
        self.assertEqual([name for name, _ in eval_issue.sections_of(body)], eval_issue.SECTIONS)
        read = eval_issue.read(body)
        self.assertEqual(read["group"], {"tasks": [APP, WEB], "after": [API]})
        self.assertEqual((read["verdict"], read["history"], read["outcome"]), ("No run yet.", "No run yet.", None))
        self.assertEqual(read["cases"], plan["cases"])
        self.assertEqual(eval_issue.read(body.replace("\n", "\r\n"))["group"], read["group"])
        again = eval_issue.write(BRIEF, eval_issue.plan_of(body, whole=True), [APP], [])
        self.assertEqual(again.count("eval-group"), 2)
        self.assertEqual(eval_issue.read(again)["group"], {"tasks": [APP], "after": []})

    def test_a_case_with_no_pass_criteria_or_a_broken_plan_is_refused_with_why(self):
        for broken, why in ((PLAN.replace("Pass criteria:\n- It opens with every item it had before.\n", ""), "R1 has no pass criteria"),
                            (PLAN.replace("Pass criteria:\n- **The** page refuses the name and keeps the old one.\n", "Pass criteria:\n"),
                             "C2 has no pass criteria"),
                            (PLAN.replace("### C2.", "### C3."), "has \"C3\" where \"C2\" comes next"),
                            (PLAN.replace("Before and after: no", "Before and after: maybe"), "Write yes or no"),
                            (PLAN.replace("Evidence: a still of the refusal.\n", ""), "C2 has no \"Evidence:\" field"),
                            (PLAN.replace("## Regression checks", "## Checks"), "has a section \"Checks\""),
                            (PLAN.replace("## Out of scope and risks\n\nSharing a list is not evaluated. It comes later.\n", ""),
                             "no section \"## Out of scope and risks\""),
                            (PLAN.replace("### C1. Renaming a list shows the new name\n", "Some words.\n### C1. Renaming a list\n"), "text before its first"),
                            ("## What is evaluated\n\nX\n\n## Cases\n\n## Regression checks\n\n## Out of scope and risks\n\nY\n", "has no case")):
            with self.assertRaises(eval_issue.Unreadable) as caught:
                eval_issue.plan_of(broken)
            self.assertIn(why, str(caught.exception), broken[:60])

    def test_regression_checks_that_are_not_blocks_are_refused_and_none_and_bold_labels_read(self):
        for broken in (PLAN.replace("### R1. Opening", "### R1: Opening"), PLAN.replace(PLAN[PLAN.index("### R1."):PLAN.index("## Out of scope")], "- Opening works.\n\n")):
            with self.assertRaises(eval_issue.Unreadable) as caught:
                eval_issue.plan_of(broken)
            self.assertIn("\"Regression checks\" has text that isn't a \"### R1. Name\" block", str(caught.exception))
        none = PLAN.replace(PLAN[PLAN.index("### R1."):PLAN.index("## Out of scope")], "None.\n\n")
        self.assertEqual(eval_issue.plan_of(none)["checks"], [])
        bold = PLAN.replace("Pass criteria:\n- The heading", "**Pass criteria**:\n- The heading").replace("Evidence: a recording of the rename", "**Evidence:** a recording of the rename")
        self.assertEqual(eval_issue.plan_of(bold)["cases"][0]["criteria"], eval_issue.plan_of(PLAN)["cases"][0]["criteria"])

    def test_a_body_whose_markers_a_hand_broke_reads_as_unreadable_and_the_verdict_line_is_rewritten_in_place(self):
        body = eval_issue.write(BRIEF, eval_issue.plan_of(PLAN), [APP], [])
        self.assertIn("lost its marker lines", eval_issue.read(body.replace(eval_issue.VERDICT[1], ""))["unreadable"])
        passed = eval_issue.put_marked(body, eval_issue.VERDICT, "Passed on 2027-01-01. [Run 1](https://x/1)")
        self.assertEqual(eval_issue.read(passed)["outcome"], "Passed")
        self.assertEqual(eval_issue.read(passed)["history"], "No run yet.")
        with self.assertRaises(eval_issue.Unreadable):
            eval_issue.put_marked(body.replace(eval_issue.HISTORY[0], ""), eval_issue.HISTORY, "x")


class Tools(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.folder.name)
        (self.root / "gh").write_text(FAKE_GH)
        (self.root / "gh").chmod(0o755)
        (self.root / "plan.md").write_text(PLAN)
        self.under = [sub(APP, "agent-plan-ready"), sub(WEB, "agent-plan-ready"), sub(API, "agent-build-ready"),
                      sub("your-org/product-web#280"), sub("your-org/product-app#1300", "agent-plan-ready", "agent-eval")]
        self.answers = {}

    def tearDown(self):
        self.folder.cleanup()

    def run_tool(self, name, *arguments):
        answers = dict({"repos/your-org/product-app/issues/1150/sub_issues": self.under}, **self.answers)
        (self.root / "answers.json").write_text(json.dumps(answers))
        env = dict(os.environ, PATH=f"{self.root}:{os.environ['PATH']}", FAKE=str(self.root))
        return subprocess.run([sys.executable, str(HERE / name), *arguments], capture_output=True, text=True, env=env)

    def calls(self):
        path = self.root / "calls"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def writes(self):
        return [call for call in self.calls() if call[1] == "-X" and call[2] != "GET"]

    def open(self, *more):
        return self.run_tool("open.py", "--brief", BRIEF, "--title", "Renaming a list shows the new name", "--task", url_of(APP),
                             "--task", WEB, "--runs-after", API, "--plan", str(self.root / "plan.md"), *more)

    def test_it_opens_the_eval_in_the_first_task_s_repo_links_it_under_the_brief_and_sets_plan_ready_last(self):
        done = self.open()
        self.assertEqual((done.returncode, done.stdout.strip()), (0, EVAL), done.stderr)
        writes = self.writes()
        self.assertEqual([call[3] for call in writes], ["repos/your-org/product-app/issues/1150/labels", "repos/your-org/product-app/issues",
                                                         "repos/your-org/product-app/issues/1150/sub_issues",
                                                         "repos/your-org/product-app/issues/1301/labels"])
        self.assertIn("labels[]=agent-planning", writes[0])
        made = writes[1]
        self.assertIn("title=Eval: Renaming a list shows the new name", made)
        self.assertIn("labels[]=agent-eval", made)
        body = next(part for part in made if part.startswith("body="))[5:]
        self.assertTrue(body.startswith(f"Brief: {BRIEF}\n\n## Verdict"))
        self.assertEqual(eval_issue.read(body)["group"], {"tasks": [APP, WEB], "after": [API]})
        self.assertEqual(writes[2][-2:], ["-F", "sub_issue_id=900301"])
        self.assertIn("labels[]=agent-plan-ready", writes[3])

    def test_it_refuses_a_group_it_cannot_run_and_changes_nothing(self):
        (self.root / "plan.md").write_text(PLAN.replace("Pass criteria:\n- It opens with every item it had before.\n", ""))
        done = self.open()
        self.assertEqual((done.returncode, self.calls()), (1, []))
        self.assertIn("R1 has no pass criteria", done.stderr)
        (self.root / "plan.md").write_text(PLAN)
        cases = ((["--task", "your-org/product-web#280"], "isn't a task: it carries none of"),
                 (["--task", "your-org/product-app#1300"], "is an eval issue itself"),
                 (["--task", "your-org/product-web#999"], "isn't under your-org/product-app#1150"),
                 (["--task", APP, "--runs-after", APP], "as a task of this eval and as one it runs after"),
                 (["--task", APP, "--task", APP], "named twice"),
                 (["--task", "the app task"], "isn't a task's address"))
        for arguments, why in cases:
            done = self.run_tool("open.py", "--brief", BRIEF, "--title", "T", "--plan", str(self.root / "plan.md"), *arguments)
            self.assertEqual((done.returncode, self.writes()), (1, []), arguments)
            self.assertIn(why, done.stderr)
        done = self.run_tool("open.py", "--brief", BRIEF, "--title", "T", "--plan", str(self.root / "plan.md"))
        self.assertIn("name at least one task", done.stderr)

    def test_a_task_another_eval_covers_or_merges_that_wait_in_a_loop_are_refused(self):
        other = eval_order.section([WEB], [APP], eval_order.GROUP)
        self.under[-1] = sub("your-org/product-app#1300", "agent-plan-ready", "agent-eval", body=other)
        done = self.run_tool("open.py", "--brief", BRIEF, "--title", "T", "--plan", str(self.root / "plan.md"), "--task", WEB)
        self.assertIn(f"{WEB} is already covered by your-org/product-app#1300", done.stderr)
        done = self.run_tool("open.py", "--brief", BRIEF, "--title", "T", "--plan", str(self.root / "plan.md"), "--task", APP, "--runs-after", WEB)
        self.assertEqual(done.returncode, 1)
        self.assertIn("in a loop", done.stderr)
        self.under[-1]["state"] = "closed"
        self.assertEqual(self.run_tool("open.py", "--brief", BRIEF, "--title", "T", "--plan", str(self.root / "plan.md"), "--task", WEB).returncode, 0)

    def test_a_plan_file_that_cannot_be_read_is_refused_and_revising_keeps_each_list_not_given(self):
        done = self.run_tool("open.py", "--brief", BRIEF, "--title", "T", "--task", APP, "--plan", str(self.root / "missing.md"))
        self.assertEqual(done.returncode, 1)
        self.assertIn("missing.md can't be read", done.stderr)
        self.given_eval("agent-eval", "agent-plan-ready", body=eval_issue.write(BRIEF, eval_issue.plan_of(PLAN), [APP], [WEB]))
        done = self.run_tool("open.py", "--revise", EVAL, "--plan", str(self.root / "plan.md"), "--runs-after", API)
        self.assertEqual(done.returncode, 0, done.stderr)
        body = next(part for part in self.writes()[0] if part.startswith("body="))[5:]
        self.assertEqual(eval_issue.read(body)["group"], {"tasks": [APP], "after": [API]})
        (self.root / "calls").unlink()
        self.run_tool("open.py", "--revise", EVAL, "--plan", str(self.root / "plan.md"), "--runs-after", "none")
        body = next(part for part in self.writes()[0] if part.startswith("body="))[5:]
        self.assertEqual(eval_issue.read(body)["group"], {"tasks": [APP], "after": []})

    def test_an_eval_that_could_not_be_linked_gets_no_plan_ready_and_says_so(self):
        (self.root / "refuse").write_text("sub_issues")
        done = self.open()
        self.assertEqual((done.returncode, done.stdout.strip()), (1, EVAL))
        self.assertIn("It has no agent-plan-ready yet", done.stderr)
        self.assertFalse([call for call in self.writes() if call[3].endswith("1301/labels")])

    def given_eval(self, *labels, body=None, state="open"):
        body = body or eval_issue.put_marked(eval_issue.write(BRIEF, eval_issue.plan_of(PLAN), [APP], []), eval_issue.HISTORY, "- 2027-01-01. Passed.")
        self.answers["repos/your-org/product-app/issues/1301"] = {
            "number": 1301, "state": state, "title": "Eval: Renaming a list", "html_url": EVAL, "body": body,
            "parent_issue_url": "https://api.github.com/repos/your-org/product-app/issues/1150", "labels": [{"name": name} for name in labels]}
        self.under[-1] = sub("your-org/product-app#1300", "agent-plan-ready", "agent-eval")
        self.under.append(sub("your-org/product-app#1301", "agent-eval", *labels, body=body, state=state))

    def test_revising_keeps_the_history_and_the_group_and_takes_a_lock_off(self):
        self.given_eval("agent-eval", "agent-plan-ready", "agent-build-ready")
        (self.root / "plan.md").write_text(PLAN.replace('The heading says "Q3 plan".', 'The heading says "Q3 plan" in full.'))
        done = self.run_tool("open.py", "--revise", EVAL, "--plan", str(self.root / "plan.md"))
        self.assertEqual(done.returncode, 0, done.stderr)
        patch, delete = self.writes()
        body = next(part for part in patch if part.startswith("body="))[5:]
        read = eval_issue.read(body)
        self.assertEqual((read["group"], read["history"]), ({"tasks": [APP], "after": []}, "- 2027-01-01. Passed."))
        self.assertIn('The heading says "Q3 plan" in full.', body)
        self.assertEqual((delete[2], delete[3]), ("DELETE", "repos/your-org/product-app/issues/1301/labels/agent-build-ready"))
        self.assertIn("the plan reviewer looks at it again", done.stderr)
        (self.root / "calls").unlink()
        done = self.run_tool("open.py", "--revise", EVAL, "--plan", str(self.root / "plan.md"), "--task", APP, "--task", WEB)
        body = next(part for part in self.writes()[0] if part.startswith("body="))[5:]
        self.assertEqual(eval_issue.read(body)["group"]["tasks"], [APP, WEB])

    def test_revising_refuses_what_is_not_an_open_eval_issue(self):
        self.given_eval("agent-plan-ready")
        self.answers["repos/your-org/product-app/issues/1301"]["labels"] = [{"name": "agent-plan-ready"}]
        done = self.run_tool("open.py", "--revise", EVAL, "--plan", str(self.root / "plan.md"))
        self.assertIn("isn't an eval issue", done.stderr)
        self.given_eval("agent-eval", state="closed")
        self.assertIn("is closed", self.run_tool("open.py", "--revise", EVAL, "--plan", str(self.root / "plan.md")).stderr)
        self.assertEqual(self.writes(), [])

    def test_show_prints_the_group_with_each_pull_request_and_the_cases(self):
        self.given_eval("agent-eval", "agent-plan-ready", "agent-build-ready",
                        body=eval_issue.write(BRIEF, eval_issue.plan_of(PLAN), [APP, WEB], [API]))
        self.answers.update({
            "repos/your-org/product-app/pulls": [{"number": 1200, "body": f"Closes {APP}", "labels": [{"name": "agent-pr-signed-off"}]},
                                                     {"number": 1201, "body": "No line", "labels": []}],
            "repos/your-org/product-web/pulls": [],
            "repos/your-org/product-app/issues/1103": {"number": 1103, "state": "open", "labels": [], "body": ""},
            "repos/your-org/product-web/issues/273": {"number": 273, "state": "open", "labels": [], "body": ""},
            "repos/your-org/product-api/issues/571": {"number": 571, "state": "closed", "state_reason": "completed", "labels": [], "body": ""}})
        done = self.run_tool("show.py", EVAL)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("State: locked.", done.stdout)
        self.assertIn("Verdict: No run yet.", done.stdout)
        self.assertIn(f"  {APP}, open. pull request your-org/product-app#1200: agent-pr-signed-off", done.stdout)
        self.assertIn(f"  {WEB}, open. no pull request yet", done.stdout)
        self.assertIn(f"Runs after:\n  {API}, closed as completed", done.stdout)
        self.assertIn("  C1. Renaming a list shows the new name, before and after\n  C2. Renaming a list to an empty name\n", done.stdout)
        self.assertIn("Regression checks:\n  R1. Opening the list after a rename, before and after", done.stdout)
        self.assertEqual(self.writes(), [])



class Runs(unittest.TestCase):
    """An eval run: each case recorded with record.py, then posted with verdict.py."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.folder.name)
        (self.root / "gh").write_text(FAKE_GH)
        (self.root / "gh").chmod(0o755)
        for name in ("reply.gif", "mainline.png", "staged.png", "length.png"):
            (self.root / name).write_bytes(b"GIF89a picture")
        self.body = eval_issue.write(BRIEF, eval_issue.plan_of(PLAN), [APP, API], [])
        self.labels = ["agent-eval", "agent-plan-ready", "agent-build-ready"]
        self.app_pr = {"number": 1200, "body": f"Closes {APP}", "labels": [{"name": name} for name in ("agent-pr-ready", "agent-pr-signed-off")]}
        self.api_pr = {"number": 572, "body": f"Closes {API}", "labels": [{"name": name} for name in ("agent-pr-ready", "agent-pr-signed-off")]}

    def tearDown(self):
        self.folder.cleanup()

    def run_tool(self, name, *arguments):
        answers = {"repos/your-org/product-app/issues/1301": {
                       "number": 1301, "state": "closed" if getattr(self, "closed", False) else "open", "title": "Eval: T", "html_url": EVAL, "body": self.body,
                       "parent_issue_url": "https://api.github.com/repos/your-org/product-app/issues/1150", "labels": [{"name": n} for n in self.labels]},
                   "repos/your-org/product-app/pulls": [self.app_pr], "repos/your-org/product-api/pulls": [self.api_pr]}
        (self.root / "answers.json").write_text(json.dumps(answers))
        env = dict(os.environ, PATH=f"{self.root}:{os.environ['PATH']}", FAKE=str(self.root))
        return subprocess.run([sys.executable, str(HERE / name), *arguments], capture_output=True, text=True, env=env, cwd=self.root)

    def calls(self):
        path = self.root / "calls"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def writes(self):
        return [call for call in self.calls() if call[1] == "-X" and call[2] not in ("GET", "PUT")]

    def record(self, case, result="passed", *more):
        return self.run_tool("record.py", EVAL, "--case", case, "--result", result, "--note", f"What {case} showed.", *more)

    def record_all(self, results=("passed", "passed", "passed")):
        compare = ["--before", "mainline.png", "--after", "staged.png"]
        for case, result, more in zip(("C1", "C2", "R1"), results, (compare + ["--evidence", "reply.gif", "--right", "Renamed to Q3 plan", "--wrong", "0 items"],
                                                                   ["--evidence", "length.png"], compare)):
            done = self.record(case, result, *more)
            self.assertEqual(done.returncode, 0, done.stderr)

    def verdict(self, *more):
        return self.run_tool("verdict.py", EVAL, "--tested", "https://github.com/your-org/product-app/pull/1200=abc1234def",
                             "--tested", "https://github.com/your-org/product-api/pull/572=9876543", "--no-staging",
                             "https://github.com/your-org/product-api/pull/572=product-api has no staging", *more)

    def posted(self):
        """The text of each comment posted, by where it went."""
        return [(call[3], next(part for part in call if part.startswith("body="))[5:]) for call in self.writes() if call[3].endswith("/comments")]

    def test_record_stores_the_pictures_under_the_eval_and_keeps_the_result_without_posting(self):
        done = self.record("C1", "passed", "--before", "mainline.png", "--after", "staged.png", "--evidence", "reply.gif", "--right", "Renamed to Q3 plan")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("Still to record: C2, R1", done.stdout)
        self.assertEqual((self.root / "stored").read_text().split(), [
            f"repos/your-org/agent-hq-evidence/contents/your-org-product-app/eval-1301/evaluator/run-1/c1/{name}" for name in ("reply.gif", "mainline.png", "staged.png")])
        kept = json.loads((self.root / "eval-run" / "results.json").read_text())
        self.assertEqual((kept["eval"], kept["run"], kept["cases"]["C1"]["said"]), ("your-org/product-app#1301", 1, [["right", "Renamed to Q3 plan"]]))
        self.assertTrue(kept["cases"]["C1"]["before"][0].endswith("/eval-1301/evaluator/run-1/c1/mainline.png"))
        self.assertEqual(self.writes(), [])

    def test_record_refuses_an_unknown_case_and_a_comparison_with_no_before_or_after(self):
        done = self.record("C9")
        self.assertIn("has no case or check C9. It has C1, C2, R1", done.stderr)
        done = self.record("C1", "passed", "--after", "staged.png")
        self.assertIn("C1 asks for a before-and-after comparison", done.stderr)
        self.assertEqual(self.record("C1", "not-proven").returncode, 0)
        self.assertFalse((self.root / "stored").exists())

    def test_verdict_refuses_until_every_case_and_check_has_a_result_and_every_pull_request_a_commit(self):
        self.record("C1", "not-proven")
        done = self.verdict()
        self.assertEqual(done.returncode, 1)
        self.assertIn("C2 and R1 have no result yet".replace(" and ", ", "), done.stderr)
        self.record_all()
        done = self.run_tool("verdict.py", EVAL, "--tested", "https://github.com/your-org/product-app/pull/1200=abc1234")
        self.assertIn("give --tested for your-org/product-api#572 too", done.stderr)
        done = self.verdict("--at-fault", "https://github.com/your-org/product-app/pull/1200")
        self.assertIn("the run is passed, so no pull request is at fault", done.stderr)
        self.labels.remove("agent-build-ready")
        self.assertIn("isn't locked", self.verdict().stderr)
        self.assertEqual(self.writes(), [])

    def test_a_passed_run_posts_one_comment_in_the_eval_s_order_moves_the_verdict_line_and_labels_each_pull_request(self):
        self.record_all()
        done = self.verdict("--summary", "Both pull requests were staged together.")
        self.assertEqual(done.returncode, 0, done.stderr)
        posted = self.posted()
        self.assertEqual([where for where, _ in posted], ["repos/your-org/product-app/issues/1301/comments",
                                                          "repos/your-org/product-app/issues/1200/comments",
                                                          "repos/your-org/product-api/issues/572/comments"])
        results = posted[0][1]
        self.assertTrue(results.startswith("## Eval run 1: Passed\n"))
        self.assertLess(results.index("### C1."), results.index("### C2."))
        self.assertLess(results.index("### C2."), results.index("### R1."))
        self.assertIn("| your-org/product-api#572 | 9876543 | Not staged: product-api has no staging |", results)
        self.assertIn("| Before: the mainline | After: this change |\n| --- | --- |\n| ![mainline](", results)
        self.assertIn("- Right: \"Renamed to Q3 plan\"\n- Wrong: \"0 items\"", results)
        first = "https://github.com/your-org/product-app/issues/1301#issuecomment-"
        self.assertIn(f"in [the run's results]({first}", posted[1][1])
        self.assertIn("This pull request wasn't staged: product-api has no staging", posted[2][1])
        patch = next(call for call in self.writes() if call[2] == "PATCH")
        body = next(part for part in patch if part.startswith("body="))[5:]
        read = eval_issue.read(body)
        self.assertEqual(read["outcome"], "Passed")
        self.assertRegex(read["verdict"], r"^Passed on \d{4}-\d\d-\d\d, in \[run 1\]\(https://github.com/your-org/product-app/issues/1301#issuecomment-\d+\)\.$")
        self.assertRegex(read["history"], r"^- \d{4}-\d\d-\d\d\. Run 1: Passed\. product-app#1200 at abc1234 and product-api#572 at 9876543\. \[Its results\]")
        self.assertEqual(read["cases"], eval_issue.plan_of(PLAN)["cases"])
        labels = [(call[3], call[-1]) for call in self.writes() if call[3].endswith("/labels")]
        self.assertEqual(labels, [("repos/your-org/product-app/issues/1200/labels", "labels[]=agent-pr-eval-passed"),
                                  ("repos/your-org/product-api/issues/572/labels", "labels[]=agent-pr-eval-skipped")])
        self.assertFalse([call for call in self.writes() if "1301/labels" in call[3]], "the eval issue's own labels are left alone")

    def test_a_failed_run_sends_the_pull_request_at_fault_back_and_takes_the_result_off_the_others(self):
        self.api_pr["labels"].append({"name": "agent-pr-eval-skipped"})
        self.record_all(("failed", "passed", "not-proven"))
        done = self.verdict()
        self.assertIn("the run failed, so name each pull request at fault", done.stderr)
        done = self.verdict("--at-fault", "https://github.com/your-org/product-app/pull/1200")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(self.posted()[0][1].startswith("## Eval run 1: Failed\n"))
        self.assertIn("Its code is at fault", self.posted()[1][1])
        self.assertIn("The group failed, and your-org/product-app#1200 is being fixed", self.posted()[2][1])
        changes = [(call[2], call[3], call[-1]) for call in self.writes() if "/labels" in call[3]]
        self.assertEqual(changes, [("POST", "repos/your-org/product-app/issues/1200/labels", "labels[]=agent-pr-changes-requested"),
                                   ("DELETE", "repos/your-org/product-api/issues/572/labels/agent-pr-eval-skipped", "repos/your-org/product-api/issues/572/labels/agent-pr-eval-skipped")])

    def test_none_failed_and_one_not_proven_is_not_proven_and_skips_every_pull_request(self):
        self.record_all(("passed", "not-proven", "passed"))
        self.assertEqual(self.verdict().returncode, 0)
        self.assertTrue(self.posted()[0][1].startswith("## Eval run 1: Not proven\n"))
        self.assertEqual({call[-1] for call in self.writes() if call[3].endswith("/labels")}, {"labels[]=agent-pr-eval-skipped"})

    def test_a_run_that_github_stops_goes_on_where_it_stopped_and_posts_nothing_twice(self):
        self.record_all()
        (self.root / "refuse").write_text("PATCH repos/your-org/product-app/issues/1301")
        done = self.verdict()
        self.assertEqual(done.returncode, 2)
        self.assertIn("The results are posted at", done.stderr)
        (self.root / "refuse").unlink()
        (self.root / "calls").unlink()
        self.assertEqual(self.verdict().returncode, 0)
        self.assertEqual([where for where, _ in self.posted()], ["repos/your-org/product-app/issues/1200/comments",
                                                                 "repos/your-org/product-api/issues/572/comments"])
        self.assertIn("is posted already", self.record("C1", "passed", "--before", "mainline.png", "--after", "staged.png").stderr)

    def test_a_folder_whose_run_is_posted_is_refused_so_an_earlier_run_is_never_posted_again(self):
        self.record_all()
        self.assertEqual(self.verdict().returncode, 0)
        (self.root / "calls").unlink()
        done = self.verdict()
        self.assertEqual(done.returncode, 1)
        self.assertIn("which is posted and labelled already. Give --run with the folder", done.stderr)
        self.assertEqual(self.writes(), [])

    def test_an_approved_pull_request_keeps_its_labels_whether_a_partner_or_it_is_at_fault(self):
        self.api_pr["labels"] += [{"name": "agent-pr-eval-passed"}, {"name": "agent-pr-approved"}]
        self.record_all(("failed", "passed", "passed"))
        done = self.verdict("--at-fault", "https://github.com/your-org/product-app/pull/1200")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([(call[2], call[3]) for call in self.writes() if "/labels" in call[3]],
                         [("POST", "repos/your-org/product-app/issues/1200/labels")])
        self.assertIn("It is approved, so its labels stay as they are", self.posted()[2][1])
        self.assertIn("Approved, so left as they are: your-org/product-api#572", done.stderr)
        (self.root / "calls").unlink()
        self.app_pr["labels"].append({"name": "agent-pr-approved"})
        self.run_tool("record.py", EVAL, "--run", "two", "--case", "C1", "--result", "failed", "--note", "x", "--before", "mainline.png", "--after", "staged.png")
        for case in ("C2", "R1"):
            self.run_tool("record.py", EVAL, "--run", "two", "--case", case, "--result", "not-proven", "--note", "x")
        done = self.verdict("--run", "two", "--at-fault", "https://github.com/your-org/product-app/pull/1200")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([call for call in self.writes() if "/labels" in call[3]], [])
        self.assertIn("A founder comments /changes here to send it back for a fix", self.posted()[1][1])

    def test_a_reason_with_a_new_line_or_a_column_mark_stays_in_its_table_cell(self):
        self.record_all()
        self.run_tool("verdict.py", EVAL, "--tested", "https://github.com/your-org/product-app/pull/1200=abc1234",
                      "--tested", "https://github.com/your-org/product-api/pull/572=9876543", "--no-staging",
                      "https://github.com/your-org/product-api/pull/572=no staging |\nat all")
        self.assertIn("| Not staged: no staging \\| at all |", self.posted()[0][1])

    def test_a_closed_eval_issue_is_refused_before_anything_is_stored(self):
        self.closed = True
        self.assertIn("is closed, so no run is posted on it", self.record("C1", "not-proven").stderr)
        self.assertFalse((self.root / "stored").exists())

    def test_a_run_too_long_for_one_comment_is_posted_in_parts_each_case_whole_and_the_verdict_line_links_the_first(self):
        self.record_all()
        kept = json.loads((self.root / "eval-run" / "results.json").read_text())
        for case in kept["cases"].values():
            case["note"] = "A long note. " * 2600
        (self.root / "eval-run" / "results.json").write_text(json.dumps(kept))
        self.assertEqual(self.verdict().returncode, 0)
        parts = [text for where, text in self.posted() if where.endswith("1301/comments")]
        self.assertEqual([text.splitlines()[0] for text in parts], [f"## Eval run 1: Passed, part {n} of 3" for n in (1, 2, 3)])
        self.assertTrue(all(len(text) < 65536 and text.count("### ") == 1 for text in parts))
        first = next(call for call in self.calls() if call[3].endswith("1301/comments"))
        body = next(part for part in next(call for call in self.writes() if call[2] == "PATCH") if part.startswith("body="))[5:]
        self.assertIn(f"in [run 1](https://github.com/your-org/product-app/issues/1301#issuecomment-{self.calls().index(first) + 1})", body)


if __name__ == "__main__":
    unittest.main()
