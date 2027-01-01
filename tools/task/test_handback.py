#!/usr/bin/env python3
"""Checks the tool that hands a task's plan back to the planner, with stand-ins for GitHub."""
import contextlib
import importlib.util
import io
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("hq_task_handback", HERE / "handback.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
TASK = "https://github.com/your-org/product-app/issues/1103"
PULL = "https://github.com/your-org/product-app/pull/1110"


class HandBack(unittest.TestCase):
    def setUp(self):
        self.calls, self.fails, self.before = [], None, (tool.act, tool.issue_facts)
        self.folder = tempfile.TemporaryDirectory()
        self.finding = pathlib.Path(self.folder.name) / "finding.md"
        self.finding.write_text("The plan says /v1/report returns totals in dollars. It returns cents.\n")
        self.issues = {
            "your-org/product-app#1103": {"is_pull_request": False, "state": "open", "body": "Brief: x",
                                              "labels": {"agent-plan-ready", "agent-build-ready"}},
            "your-org/product-app#1110": {"is_pull_request": True, "state": "open", "body": "Closes #1103\n\n## Evidence",
                                              "labels": {"agent-pr-ready", "agent-pr-signed-off-claude"}}}
        tool.act = self.act
        tool.issue_facts = lambda repo, number: ((dict(self.issues[f"{repo}#{number}"]), "") if f"{repo}#{number}" in self.issues
                                                 else (None, "gh: Not Found (HTTP 404)"))

    def tearDown(self):
        tool.act, tool.issue_facts = self.before
        self.folder.cleanup()

    def act(self, doing, path, method="POST", fields=(), typed=False):
        self.calls.append((method, path, list(fields)))
        return (False, f"could not {doing}: HTTP 403") if self.fails and self.fails in path else (True, "")

    def run_tool(self, *arguments):
        out, err, argv = io.StringIO(), io.StringIO(), sys.argv
        sys.argv = ["handback.py", *arguments]
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = tool.main()
        finally:
            sys.argv = argv
        return code, out.getvalue() + err.getvalue()

    def test_it_comments_with_the_finding_and_sets_the_labels_a_founder_s_changes_sets_on_a_task(self):
        code, said = self.run_tool("--task", TASK, "--finding", str(self.finding))
        self.assertEqual(code, 0, said)
        self.assertIn("handed your-org/product-app#1103 back to the planner", said)
        path = "repos/your-org/product-app/issues/1103"
        self.assertEqual([(method, where) for method, where, _ in self.calls], [
            ("POST", f"{path}/comments"), ("POST", f"{path}/labels"), ("DELETE", f"{path}/labels/agent-build-ready")])
        body = self.calls[0][2][0][1]
        self.assertTrue(body.startswith("The builder hands this plan back to the planner, because a locked contract is wrong.\n\n"
                                        "The plan says /v1/report returns totals in dollars. It returns cents."), body)
        self.assertEqual(self.calls[1][2], [("labels[]", "agent-plan-changes-requested")])

    def test_the_labels_are_the_ones_routes_json_gives_changes_so_the_lead_starts_the_planner_after(self):
        rule = next(r for r in tool.ROUTES["slash_commands"] if r["command"] == "changes" and r["on"] == "issue")
        self.assertEqual((rule["add"], rule["remove"]), (["agent-plan-changes-requested"], ["agent-build-ready"]))
        revise = next(r for r in tool.ROUTES["issue_routes"] if r["routine"] == "Revise the plan")
        after = (self.issues["your-org/product-app#1103"]["labels"] | set(rule["add"])) - set(rule["remove"])
        self.assertTrue(all(label in after for label in revise["has"]) and not any(label in after for label in revise["lacks"]))

    def test_with_its_pull_request_both_go_back_and_the_pull_request_says_why(self):
        code, said = self.run_tool("--task", TASK, "--finding", str(self.finding), "--pull", PULL)
        self.assertEqual(code, 0, said)
        pull, task = "repos/your-org/product-app/issues/1110", "repos/your-org/product-app/issues/1103"
        self.assertEqual([(method, where) for method, where, _ in self.calls], [
            ("POST", f"{pull}/comments"), ("POST", f"{pull}/labels"),
            ("POST", f"{task}/comments"), ("POST", f"{task}/labels"), ("DELETE", f"{task}/labels/agent-build-ready")])
        self.assertIn("goes back with its task: your-org/product-app#1103", self.calls[0][2][0][1])
        self.assertEqual(self.calls[1][2], [("labels[]", "agent-pr-changes-requested")])
        self.assertIn("with your-org/product-app#1110", said)
        self.calls.clear()
        self.issues["your-org/product-app#1110"]["labels"].add("agent-pr-approved")
        self.issues["your-org/product-app#1103"]["labels"] = {"agent-plan-ready", "agent-build-ready"}
        self.assertEqual(self.run_tool("--task", TASK, "--finding", str(self.finding), "--pull", PULL)[0], 0)
        self.assertIn(("DELETE", f"{pull}/labels/agent-pr-approved"), [call[:2] for call in self.calls])

    def test_it_refuses_a_task_that_is_not_locked_or_open_and_changes_nothing(self):
        task = self.issues["your-org/product-app#1103"]
        for labels, state in (({"agent-plan-ready"}, "open"), ({"agent-plan-ready", "agent-plan-changes-requested"}, "open"),
                              ({"agent-build-ready"}, "open"), ({"agent-plan-ready", "agent-build-ready"}, "closed")):
            task.update(labels=labels, state=state)
            code, said = self.run_tool("--task", TASK, "--finding", str(self.finding))
            self.assertEqual(code, 1, (labels, state))
            self.assertIn("no locked plan to hand back", said)
        self.assertEqual(self.calls, [])

    def test_it_refuses_a_pull_request_that_does_not_close_the_task_or_is_not_in_review_before_it_writes_anything(self):
        pull = self.issues["your-org/product-app#1110"]
        for change in ({"body": "Closes #9"}, {"state": "closed"}, {"labels": {"bug"}}, {"is_pull_request": False}):
            before = dict(pull)
            pull.update(change)
            code, said = self.run_tool("--task", TASK, "--finding", str(self.finding), "--pull", PULL)
            self.assertEqual(code, 1, change)
            self.assertIn("Nothing was changed", said)
            pull.clear()
            pull.update(before)
        self.assertEqual(self.calls, [])

    def test_it_refuses_bad_addresses_and_an_empty_or_missing_finding(self):
        empty = pathlib.Path(self.folder.name) / "empty.md"
        empty.write_text(" \n")
        for arguments in (("--task", "https://github.com/your-org/product-app/pull/1103", "--finding", str(self.finding)),
                          ("--task", TASK, "--finding", str(self.finding), "--pull", TASK),
                          ("--task", TASK, "--finding", str(empty)),
                          ("--task", TASK, "--finding", str(empty) + ".gone")):
            code, said = self.run_tool(*arguments)
            self.assertEqual(code, 1, arguments)
            self.assertIn("refused", said)
        self.assertEqual(self.calls, [])

    def test_running_it_again_after_a_refused_step_finishes_what_is_left_without_a_second_comment(self):
        task, pull = self.issues["your-org/product-app#1103"], self.issues["your-org/product-app#1110"]
        path = "repos/your-org/product-app/issues/1103"
        task["labels"] = {"agent-plan-ready", "agent-build-ready", "agent-plan-changes-requested"}
        pull["labels"] = {"agent-pr-ready", "agent-pr-changes-requested"}
        code, said = self.run_tool("--task", TASK, "--finding", str(self.finding), "--pull", PULL)
        self.assertEqual((code, [call[:2] for call in self.calls]), (0, [("DELETE", f"{path}/labels/agent-build-ready")]), said)

    def test_a_read_or_a_change_github_refuses_stops_with_exit_2(self):
        code, said = self.run_tool("--task", "https://github.com/your-org/product-app/issues/9", "--finding", str(self.finding))
        self.assertEqual((code, self.calls), (2, []))
        self.assertIn("HTTP 404", said)
        self.fails = "labels"
        code, said = self.run_tool("--task", TASK, "--finding", str(self.finding))
        self.assertEqual(code, 2)
        self.assertIn("HTTP 403", said)
        self.assertEqual(len(self.calls), 2)


if __name__ == "__main__":
    unittest.main()
