#!/usr/bin/env python3
"""Checks the section on how a task's final eval runs: its fixed form, the tool that sets it, and open.py's options for it, against a stand-in for gh."""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
import eval_order  # noqa: E402

FAKE_GH = r"""#!/usr/bin/env python3
import json, os, pathlib, sys
fake = pathlib.Path(os.environ["FAKE"])
with open(fake / "calls", "a") as calls:
    calls.write(json.dumps(sys.argv[1:]) + "\n")
method, path = sys.argv[3], sys.argv[4].split("?")[0]
answers = json.loads((fake / "answers.json").read_text())
if method == "GET":
    if path not in answers:
        print("gh: Not Found (HTTP 404)", file=sys.stderr)
        sys.exit(1)
    print(json.dumps(answers[path]))
elif (fake / "refuse").exists():
    print("gh: Resource not accessible (HTTP 403)", file=sys.stderr)
    sys.exit(1)
else:
    print(json.dumps({"id": 900123, "number": 77, "html_url": "https://github.com/your-org/product-web/issues/77"}))
"""
BRIEF = "https://github.com/your-org/product-app/issues/1150"
APP, WEB, API = "your-org/product-app#1103", "your-org/product-web#273", "your-org/product-api#571"


def url_of(ref):
    repo, number = ref.split("#")
    return f"https://github.com/{repo}/issues/{number}"


class Section(unittest.TestCase):
    def test_what_is_written_reads_back_the_same(self):
        body = eval_order.put("Brief: x\n\n## Plan\n\nDo it.\n", [WEB], [API])
        self.assertEqual(eval_order.read(body), {"with": [WEB], "after": [API]})
        self.assertIn("- Evaluated together with: your-org/product-web#273\n- Merges after: your-org/product-api#571", body)
        self.assertEqual(eval_order.read(eval_order.put(body, [], [])), {"with": [], "after": []})
        self.assertEqual(eval_order.put(body, [], []).count("eval-order"), 2)
        self.assertEqual(eval_order.read(body.replace("\n", "\r\n")), {"with": [WEB], "after": [API]})

    def test_a_body_with_no_section_reads_as_none_and_one_that_was_changed_by_hand_as_unreadable(self):
        self.assertIsNone(eval_order.read("## Plan\n\nEvaluated together with: x"))
        good = eval_order.section([WEB], [API])
        for broken, why in ((good.replace("Merges after", "Merges before"), "a line the section doesn't allow"),
                            (good.replace("your-org/product-api#571", "the api task"), "names something that isn't a task"),
                            (good.replace("- Merges after: your-org/product-api#571\n", ""), "needs a line"),
                            (good + "\n" + good, "2 start and 2 end markers"),
                            (good.replace(eval_order.END, ""), "1 start and 0 end markers"),
                            (good.replace("your-org/product-web#273", ""), "names something that isn't a task")):
            self.assertIn(why, eval_order.read(f"## Plan\n\n{broken}")["unreadable"], broken)

    def test_putting_it_replaces_the_old_section_in_place_and_taking_it_out_leaves_the_plan(self):
        body = "Brief: x\n\n" + eval_order.section([WEB], []) + "\n\n## Plan\n\nDo it.\n"
        again = eval_order.put(body, [], [API])
        self.assertTrue(again.startswith("Brief: x\n\n<!-- eval-order"))
        self.assertTrue(again.endswith("## Plan\n\nDo it.\n"))
        self.assertEqual(eval_order.take_out(again), "Brief: x\n\n## Plan\n\nDo it.\n")
        self.assertEqual(eval_order.take_out("## Plan"), "## Plan")
        with self.assertRaises(ValueError):
            eval_order.put(eval_order.END + "\n" + eval_order.START, [], [])

    def test_an_order_that_cannot_be_met_is_named(self):
        self.assertIsNone(eval_order.conflict({APP: {"with": [WEB], "after": [API]}, WEB: {"with": [], "after": [API]}}))
        self.assertEqual(eval_order.conflict({APP: {"with": [WEB], "after": []}, WEB: {"with": [], "after": [APP]}}),
                         f"{WEB} is evaluated together with {APP}, and also has to merge after it")
        self.assertEqual(eval_order.conflict({APP: {"with": [WEB], "after": [API]}, API: {"with": [], "after": [WEB]}}),
                         f"the merges wait for each other in a loop: {API}, which merges after {APP} and {WEB}, which merges after {API}")
        self.assertIn("in a loop", eval_order.conflict({APP: {"with": [], "after": [APP.replace("1103", "1")]},
                                                        APP.replace("1103", "1"): {"with": [], "after": [APP]}}))


class Tools(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.folder.name)
        (self.root / "gh").write_text(FAKE_GH)
        (self.root / "gh").chmod(0o755)
        (self.root / "plan.md").write_text("## Plan\n\nFetch the sound in one request.\n")
        self.tasks = {APP: self.task(APP), WEB: self.task(WEB), API: self.task(API, "agent-build-ready")}
        self.save()

    def tearDown(self):
        self.folder.cleanup()

    def task(self, ref, *labels, body="Brief: x\n\n## Plan\n\nDo it.\n", parent=BRIEF):
        repo, number = ref.split("#")
        return {"id": int(number), "number": int(number), "html_url": url_of(ref), "url": f"https://api.github.com/repos/{repo}/issues/{number}",
                "state": "open", "body": body, "labels": [{"name": name} for name in ("agent-plan-ready",) + labels],
                "parent_issue_url": parent and parent.replace("https://github.com/", "https://api.github.com/repos/")}

    def save(self):
        answers = {f"repos/{ref.replace('#', '/issues/')}": issue for ref, issue in self.tasks.items()}
        answers["repos/your-org/product-app/issues/1150/sub_issues"] = [issue for issue in self.tasks.values()
                                                                            if issue["parent_issue_url"] and issue["parent_issue_url"].endswith("/1150")]
        (self.root / "answers.json").write_text(json.dumps(answers))

    def run_tool(self, name, *arguments):
        env = dict(os.environ, PATH=f"{self.root}:{os.environ['PATH']}", FAKE=str(self.root))
        return subprocess.run([sys.executable, str(HERE / name), *arguments], capture_output=True, text=True, env=env)

    def writes(self):
        path = self.root / "calls"
        return [call for call in map(json.loads, path.read_text().splitlines()) if call[2] != "GET"] if path.exists() else []

    def written_body(self):
        return next(field[len("body="):] for field in self.writes()[-1] if field.startswith("body="))

    def test_it_writes_the_section_into_the_task_s_body_and_changes_nothing_else(self):
        done = self.run_tool("order.py", url_of(APP), "--evaluated-with", url_of(WEB), "--merges-after", API)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, url_of(APP)), done.stderr)
        self.assertEqual([call[:4] for call in self.writes()], [["api", "-X", "PATCH", "repos/your-org/product-app/issues/1103"]])
        body = self.written_body()
        self.assertTrue(body.startswith("Brief: x\n\n## Plan\n\nDo it.\n\n<!-- eval-order"))
        self.assertEqual(eval_order.read(body), {"with": [WEB], "after": [API]})

    def test_alone_writes_a_section_that_names_nothing_remove_takes_it_out_and_show_changes_nothing(self):
        self.assertEqual(self.run_tool("order.py", url_of(WEB), "--alone").returncode, 0)
        self.assertEqual(eval_order.read(self.written_body()), {"with": [], "after": []})
        self.tasks[WEB]["body"] = self.written_body()
        self.save()
        done = self.run_tool("order.py", url_of(WEB), "--show")
        self.assertEqual(done.stdout, "Evaluated together with: none\nMerges after: none\n")
        self.assertEqual(len(self.writes()), 1)
        self.assertEqual(self.run_tool("order.py", url_of(WEB), "--remove").returncode, 0)
        self.assertEqual(self.written_body(), "Brief: x\n\n## Plan\n\nDo it.\n")
        self.assertEqual(self.run_tool("order.py", url_of(APP), "--show").stdout, "Evaluated together with: none\nMerges after: none\n")

    def test_show_prints_the_order_as_the_lead_reads_it_from_every_task_of_the_brief(self):
        self.assertIn("No open task under your-org/product-app#1150 has a section", self.run_tool("order.py", url_of(WEB), "--show").stdout)
        self.tasks[APP]["body"] = eval_order.put(self.tasks[APP]["body"], [WEB], [API])
        self.save()
        self.assertEqual(self.run_tool("order.py", url_of(WEB), "--show").stdout,
                         f"Evaluated together with: {APP}\nMerges after: {API}\n")
        self.assertEqual(self.run_tool("order.py", url_of(API), "--show").stdout, "Evaluated together with: none\nMerges after: none\n")
        self.tasks[APP]["body"] = self.tasks[APP]["body"].replace("Merges after", "Merges before")
        self.save()
        self.assertIn(f"The section on {APP} can't be read, so the lead holds every final eval", self.run_tool("order.py", url_of(WEB), "--show").stdout)
        pull = "your-org/product-web#300"
        self.tasks[pull] = dict(self.task(pull), pull_request={})
        self.save()
        done = self.run_tool("order.py", "https://github.com/your-org/product-web/issues/300", "--show")
        self.assertEqual(done.returncode, 1)
        self.assertIn("is a pull request", done.stderr)
        self.assertEqual(self.writes(), [])

    def test_open_py_can_be_imported_on_its_own(self):
        done = subprocess.run([sys.executable, "-c", f"import importlib.util as u; s = u.spec_from_file_location('o', {str(HERE / 'open.py')!r}); "
                                                     "s.loader.exec_module(u.module_from_spec(s))"], capture_output=True, text=True, cwd=self.root)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_it_refuses_what_is_not_a_task_of_the_same_brief_or_an_order_that_cannot_be_met(self):
        other = "your-org/product-web#280"
        self.tasks[other] = self.task(other, parent="https://github.com/your-org/product-app/issues/1300")
        self.tasks["your-org/product-web#281"] = dict(self.task("your-org/product-web#281"), labels=[])
        self.tasks[WEB]["body"] = eval_order.put(self.tasks[WEB]["body"], [], [APP])
        self.save()
        for arguments, why in (
                ([url_of(APP), "--evaluated-with", other], f"{other} isn't under your-org/product-app#1150"),
                ([url_of(APP), "--evaluated-with", "your-org/product-web#281"], "isn't a task"),
                ([url_of(APP), "--evaluated-with", "your-org/product-web#999"], "isn't under"),
                ([url_of(APP), "--evaluated-with", APP], "can't name itself"),
                ([url_of(APP), "--evaluated-with", API, "--merges-after", API], "one or the other"),
                ([url_of(APP), "--evaluated-with", "the api"], "isn't a task's address"),
                ([url_of(APP), "--evaluated-with", WEB], f"{WEB} is evaluated together with {APP}, and also has to merge after it"),
                ([url_of(APP), "--merges-after", WEB], "in a loop"),
                ([url_of(other), "--alone"], None),
                ([url_of("your-org/product-web#281"), "--alone"], "isn't a task yet"),
                ([url_of(APP)], "give --evaluated-with"),
                ([url_of(APP), "--alone", "--remove"], "give --evaluated-with")):
            done = self.run_tool("order.py", *arguments)
            if why is None:
                self.assertEqual(done.returncode, 0, done.stderr)
                (self.root / "calls").unlink()
                continue
            self.assertEqual((done.returncode, self.writes()), (1, []), arguments)
            self.assertIn(why, done.stderr)

    def test_a_write_github_refuses_is_reported_as_changing_nothing(self):
        (self.root / "refuse").touch()
        done = self.run_tool("order.py", url_of(APP), "--alone")
        self.assertEqual(done.returncode, 1)
        self.assertIn("Nothing on your-org/product-app#1103 was changed", done.stderr)

    def test_open_writes_the_section_under_the_plan_of_a_new_task_and_of_an_adopted_one(self):
        done = self.run_tool("open.py", "--brief", BRIEF, "--repo", "your-org/product-web", "--title", "The web part", "--plan", str(self.root / "plan.md"),
                             "--evaluated-with", url_of(APP), "--merges-after", API)
        self.assertEqual(done.returncode, 0, done.stderr)
        made = next(call for call in self.writes() if call[3] == "repos/your-org/product-web/issues")
        body = next(field[len("body="):] for field in made if field.startswith("body="))
        self.assertTrue(body.startswith(f"Brief: {BRIEF}\n\n## Plan\n\nFetch the sound in one request.\n\n<!-- eval-order"))
        self.assertEqual(eval_order.read(body), {"with": [APP], "after": [API]})
        (self.root / "calls").unlink()
        theirs = "your-org/product-web#290"
        self.tasks[theirs] = dict(self.task(theirs), labels=[], parent_issue_url=None, body="")
        self.save()
        done = self.run_tool("open.py", "--brief", BRIEF, "--adopt", url_of(theirs), "--plan", str(self.root / "plan.md"), "--merges-after", url_of(API))
        self.assertEqual(done.returncode, 0, done.stderr)
        patched = next(call for call in self.writes() if call[2] == "PATCH")
        self.assertEqual(eval_order.read(next(field[5:] for field in patched if field.startswith("body="))), {"with": [], "after": [API]})

    def test_open_refuses_an_order_it_cannot_meet_before_it_opens_anything(self):
        done = self.run_tool("open.py", "--brief", BRIEF, "--repo", "your-org/product-web", "--title", "T", "--plan", str(self.root / "plan.md"),
                             "--merges-after", "your-org/product-web#999")
        self.assertEqual((done.returncode, self.writes()), (1, []))
        self.assertIn("isn't under your-org/product-app#1150", done.stderr)


if __name__ == "__main__":
    unittest.main()
