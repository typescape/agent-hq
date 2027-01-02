#!/usr/bin/env python3
"""Checks the tool that says a brief's tasks are all open, with stand-ins for GitHub."""
import contextlib
import importlib.util
import io
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("hq_task_planned", HERE / "planned.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
BRIEF = "https://github.com/your-org/product-app/issues/1150"


class Planned(unittest.TestCase):
    def setUp(self):
        self.before = (tool.act, tool.issue_facts, tool.sub_issues_of)
        self.stand_in()

    def stand_in(self):
        """Put the stand-ins for GitHub in place, with a brief that carries the label and has a task under it."""
        self.calls, self.fails = [], False
        self.labels = {"agent-brief", "agent-task-approved", "agent-planning"}
        self.under = [{"labels": {"agent-plan-ready"}}, {"labels": set()}]
        tool.act = lambda doing, path, method="POST", fields=(): self.calls.append((method, path)) or (
            (False, f"could not {doing}: HTTP 403") if self.fails else (True, ""))
        tool.issue_facts = lambda repo, number: ({"labels": set(self.labels)}, "")
        tool.sub_issues_of = lambda repo, number: (self.under, "") if self.under is not None else (None, "gh: Bad Gateway (HTTP 502)")

    def tearDown(self):
        tool.act, tool.issue_facts, tool.sub_issues_of = self.before

    def run_tool(self, *arguments):
        out, argv = io.StringIO(), sys.argv
        sys.argv = ["planned.py", *arguments]
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                code = tool.main()
        finally:
            sys.argv = argv
        return code, out.getvalue()

    def test_it_takes_the_label_off_a_brief_with_a_task_under_it(self):
        code, said = self.run_tool(BRIEF)
        self.assertEqual((code, self.calls), (0, [("DELETE", "repos/your-org/product-app/issues/1150/labels/agent-planning")]))
        self.assertIn("your-org/product-app#1150 is planned, with 1 task under it", said)

    def test_it_refuses_a_brief_without_the_label_or_without_a_task_and_a_bad_address(self):
        for change, arguments in (("label", [BRIEF]), ("tasks", [BRIEF]), (None, ["your-org/product-app#1150"]), (None, [])):
            self.stand_in()
            if change == "label":
                self.labels.discard("agent-planning")
            if change == "tasks":
                self.under = [{"labels": {"bug"}}]
            code, said = self.run_tool(*arguments)
            self.assertEqual((code, self.calls), (1, []), (change, arguments))
            self.assertIn("refused", said)

    def test_a_read_or_a_change_github_refuses_stops_with_exit_2(self):
        self.under = None
        self.assertEqual(self.run_tool(BRIEF)[0], 2)
        self.under, self.fails = [{"labels": {"agent-build-ready"}}], True
        code, said = self.run_tool(BRIEF)
        self.assertEqual(code, 2)
        self.assertIn("HTTP 403", said)


if __name__ == "__main__":
    unittest.main()
