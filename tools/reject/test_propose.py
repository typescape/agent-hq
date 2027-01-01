#!/usr/bin/env python3
"""Checks the tool that proposes a rejection on GitHub, with stand-ins for GitHub."""
import contextlib
import importlib.util
import io
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("hq_propose", HERE / "propose.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class Propose(unittest.TestCase):
    def setUp(self):
        self.calls, self.fails, self.before = [], None, tool.act
        tool.act = self.act

    def tearDown(self):
        tool.act = self.before

    def act(self, doing, path, method="POST", fields=(), typed=False):
        self.calls.append((path, list(fields)))
        return (False, f"could not {doing}: HTTP 403") if self.fails and self.fails in path else (True, "")

    def run_tool(self, *arguments):
        out, err, argv = io.StringIO(), io.StringIO(), sys.argv
        sys.argv = ["propose.py", *arguments]
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = tool.main()
        finally:
            sys.argv = argv
        return code, out.getvalue() + err.getvalue()

    def test_it_comments_with_the_reason_then_labels_the_issue(self):
        code, said = self.run_tool("--issue", "https://github.com/your-org/product-app/issues/12", "--why", "the export works on main")
        self.assertEqual((code, said.strip()), (0, "proposed your-org/product-app#12 for rejection. A founder decides."))
        self.assertEqual(self.calls, [("repos/your-org/product-app/issues/12/comments", [("body", "Proposed for rejection: the export works on main")]),
                                      ("repos/your-org/product-app/issues/12/labels", [("labels[]", "agent-rejection-proposed")])])

    def test_it_refuses_anything_but_an_issue_and_a_reason(self):
        for arguments in (("--issue", "https://github.com/your-org/product-app/pull/12", "--why", "x"),
                          ("--issue", "https://github.com/your-org/product-app/issues/12", "--why", " ")):
            code, said = self.run_tool(*arguments)
            self.assertEqual(code, 1)
            self.assertIn("refused", said)
        self.assertEqual(self.calls, [])

    def test_it_does_not_label_when_the_comment_was_turned_down(self):
        self.fails = "comments"
        code, said = self.run_tool("--issue", "https://github.com/your-org/product-app/issues/12", "--why", "x")
        self.assertEqual(code, 2)
        self.assertIn("HTTP 403", said)
        self.assertEqual(len(self.calls), 1)


if __name__ == "__main__":
    unittest.main()
