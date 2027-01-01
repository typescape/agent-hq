#!/usr/bin/env python3
"""Checks the tool that asks a founder a question on GitHub, with stand-ins for GitHub."""
import contextlib
import importlib.util
import io
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("hq_ask_founder", HERE / "founder.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
ISSUE = "https://github.com/your-org/product-app/issues/12"
ENDS = "A founder answers with a comment here that starts `/answer`. Nothing else starts on this piece of work until then."


class Ask(unittest.TestCase):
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
        sys.argv = ["founder.py", *arguments]
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = tool.main()
        finally:
            sys.argv = argv
        return code, out.getvalue() + err.getvalue()

    def test_it_comments_with_the_question_and_numbered_options_then_labels_the_issue(self):
        code, said = self.run_tool("--on", ISSUE, "--question", "The check can't pass as the brief stands. Which way?",
                                   "--option", "Allow a check in code", "--option", "Relax the criterion")
        self.assertEqual(code, 0)
        self.assertIn("asked a founder on your-org/product-app#12", said)
        self.assertEqual(self.calls, [
            ("repos/your-org/product-app/issues/12/comments",
             [("body", "Question for a founder: The check can't pass as the brief stands. Which way?\n\n"
                       f"1. Allow a check in code\n2. Relax the criterion\n\n{ENDS}")]),
            ("repos/your-org/product-app/issues/12/labels", [("labels[]", "agent-needs-human-input")])])

    def test_a_question_can_be_asked_on_a_pull_request_and_without_options(self):
        code, _ = self.run_tool("--on", "https://github.com/your-org/product-app/pull/14", "--question", "May this merge before the other?")
        self.assertEqual(code, 0)
        self.assertEqual(self.calls[0], ("repos/your-org/product-app/issues/14/comments",
                                         [("body", f"Question for a founder: May this merge before the other?\n\n{ENDS}")]))
        self.assertEqual(self.calls[1][0], "repos/your-org/product-app/issues/14/labels")

    def test_it_refuses_anything_but_an_address_a_question_and_whole_options(self):
        for arguments in (("--on", "https://github.com/your-org/product-app/commit/12", "--question", "x"),
                          ("--on", ISSUE, "--question", " "),
                          ("--on", ISSUE, "--question", "x", "--option", " ")):
            code, said = self.run_tool(*arguments)
            self.assertEqual(code, 1)
            self.assertIn("refused", said)
        self.assertEqual(self.calls, [])

    def test_it_does_not_label_when_the_comment_was_turned_down(self):
        self.fails = "comments"
        code, said = self.run_tool("--on", ISSUE, "--question", "x")
        self.assertEqual(code, 2)
        self.assertIn("HTTP 403", said)
        self.assertEqual(len(self.calls), 1)


if __name__ == "__main__":
    unittest.main()
