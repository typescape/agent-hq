#!/usr/bin/env python3
"""Checks the roles' Linear tool against a stand-in for Linear's API."""
import contextlib
import importlib.util
import io
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("hq_linear_tool", HERE / "linear.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


def issue(identifier, title="A capture", **more):
    team = identifier.split("-")[0]
    return dict({"id": f"id-{identifier}", "identifier": identifier, "title": title, "url": f"https://linear.app/x/issue/{identifier}",
                 "team": {"key": team}, "state": {"name": "Backlog"}}, **more)


class Tool(unittest.TestCase):
    def setUp(self):
        self.calls, self.synced, self.before = [], None, (tool.gql, tool.time.sleep, tool.gh, tool.act)
        tool.time.sleep = lambda seconds: None
        tool.gql, tool.gh, tool.act = self.answer, self.github, self.github_act
        self.refused = False

    def tearDown(self):
        tool.gql, tool.time.sleep, tool.gh, tool.act = self.before

    def github(self, doing, path, method="GET", fields=()):
        self.calls.append(("github", {"path": path, "fields": dict(fields)}))
        return {"html_url": "https://github.com/your-org/product-app/issues/1200", "number": 1200}

    def github_act(self, doing, path, method="POST", fields=(), typed=False):
        self.calls.append(("github label", {"path": path, "fields": list(fields)}))
        return (False, f"could not {doing}: HTTP 403") if self.refused else (True, "")

    def answer(self, doing, query, variables=None):
        variables = variables or {}
        self.calls.append((doing, variables))
        if "issueLabels" in query:
            return {"issueLabels": {"nodes": [] if doing == "find a label" and variables["n"] in getattr(self, "missing", ()) else [{"id": f"label-{variables['n']}", "team": None}]}}
        if "teams(" in query:
            return {"teams": {"nodes": [{"id": "team-agt"}]}}
        if "issues(" in query:
            return {"issues": {"nodes": [issue("CAP-40", labels={"nodes": [{"name": "agent-intake"}]}), issue("CAP-12", labels={"nodes": []}),
                                         issue("CAP-9", labels={"nodes": [{"name": "agent-intake"}, {"name": "agent-rejection-proposed"}]})]}}
        if "searchIssues" in query:
            return {"searchIssues": {"nodes": [issue("CAP-7", "Export fails")]}}
        if "issueCreate" in query:
            return {"issueCreate": {"issue": {"id": "id-AGT-31", "identifier": "AGT-31", "url": "https://linear.app/x/issue/AGT-31"}}}
        if "attachmentsForURL" in query:
            return {"attachmentsForURL": {"nodes": [{"issue": self.synced}] if self.synced else []}}
        if query.startswith("query($id: String!) { issue("):
            return {"issue": issue(variables["id"], relations={"nodes": [{"relatedIssue": issue("CAP-12", "Export fails")}]})}
        return {}

    def run_tool(self, *arguments):
        out, argv = io.StringIO(), sys.argv
        sys.argv = ["linear.py", *arguments]
        try:
            with contextlib.redirect_stdout(out):
                tool.main()
        finally:
            sys.argv = argv
        return out.getvalue()

    def did(self, doing):
        return [variables for name, variables in self.calls if name == doing]

    def test_captures_are_the_open_issues_that_carry_the_tag(self):
        said = self.run_tool("captures")
        self.assertEqual([line.split()[0] for line in said.splitlines()], ["CAP-12", "CAP-40"])
        asked = self.calls[0][1]["f"]
        self.assertEqual((asked["labels"], asked["state"]), ({"name": {"eq": "agent-intake"}}, {"type": {"nin": ["completed", "canceled"]}}))
        self.run_tool("cards")
        self.assertEqual(self.calls[1][1]["f"]["labels"], {"name": {"eq": "agent-shape"}})

    def test_a_card_links_its_captures_tells_them_and_takes_their_tag_off(self):
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as body:
            body.write("Exports fail in two ways that share a cause.\n")
        said = self.run_tool("card", "--title", "[Bug] Export fails without a title", "--body", body.name, "--captures", "CAP-12, CAP-40")
        self.assertEqual(said.strip(), "AGT-31  https://linear.app/x/issue/AGT-31")
        made = self.did("open the card")[0]["i"]
        self.assertEqual((made["teamId"], made["title"], made["labelIds"]), ("team-agt", "[Bug] Export fails without a title", ["label-agent-shape"]))
        self.assertIn("Exports fail in two ways", made["description"])
        self.assertIn("- [CAP-12](https://linear.app/x/issue/CAP-12) A capture", made["description"])
        self.assertEqual([link["i"] for link in self.did("link two issues")],
                         [{"issueId": "id-AGT-31", "relatedIssueId": "id-CAP-12", "type": "related"},
                          {"issueId": "id-AGT-31", "relatedIssueId": "id-CAP-40", "type": "related"}])
        self.assertEqual([note["i"]["issueId"] for note in self.did("comment")], ["id-CAP-12", "id-CAP-40"])
        self.assertEqual(self.did("take a label off"), [{"id": "id-CAP-12", "l": "label-agent-intake"}, {"id": "id-CAP-40", "l": "label-agent-intake"}])

    def test_a_card_needs_text_and_a_capture(self):
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as body:
            body.write("  \n")
        with self.assertRaises(SystemExit):
            self.run_tool("card", "--title", "T", "--body", body.name, "--captures", "CAP-12")
        self.assertEqual(self.did("open the card"), [])

    def test_a_proposed_rejection_says_why_and_marks_the_issue_without_taking_its_tag_off(self):
        said = self.run_tool("reject", "CAP-12", "--why", "ran the export twice on main and it works")
        self.assertEqual(said.strip(), "proposed CAP-12 for rejection. A founder decides.")
        self.assertEqual(self.did("comment")[0]["i"], {"issueId": "id-CAP-12", "body": "Proposed for rejection: ran the export twice on main and it works"})
        self.assertEqual(self.did("add a label"), [{"id": "id-CAP-12", "l": "label-agent-rejection-proposed"}])
        self.assertEqual(self.did("take a label off"), [])
        with self.assertRaises(SystemExit):
            self.run_tool("reject", "CAP-12", "--why", "  ")

    def brief_file(self, text="## Today\n\nExports fail.\n"):
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as body:
            body.write(text)
        return body.name

    def test_a_brief_is_posted_recorded_on_the_card_and_only_then_labelled(self):
        self.synced = {"id": "id-AGT-40", "identifier": "AGT-40"}
        said = self.run_tool("brief", "AGT-31", "--repo", "your-org/product-app", "--title", "[Bug] Export fails without a title", "--body", self.brief_file())
        self.assertEqual(said.splitlines(), ["https://github.com/your-org/product-app/issues/1200",
                                             "AGT-31 is now a duplicate of AGT-40, which carries the captures"])
        order = [name for name, _ in self.calls if name in ("github", "comment", "take a label off", "github label", "link two issues")]
        self.assertEqual(order, ["github", "comment", "comment", "take a label off", "github label", "link two issues", "link two issues"])
        posted = self.did("github")[0]
        self.assertEqual((posted["path"], posted["fields"]["title"]), ("repos/your-org/product-app/issues", "[Bug] Export fails without a title"))
        self.assertEqual(posted["fields"]["body"], "## Today\n\nExports fail.\n\n## Captures\n\n- [CAP-12](https://linear.app/x/issue/CAP-12) Export fails\n")
        self.assertNotIn("labels[]", posted["fields"])
        self.assertEqual(self.did("comment")[0]["i"], {"issueId": "id-AGT-31", "body": "The brief is written: https://github.com/your-org/product-app/issues/1200"})
        self.assertEqual(self.did("comment")[1]["i"]["issueId"], "id-CAP-12")
        self.assertEqual(self.did("take a label off"), [{"id": "id-AGT-31", "l": "label-agent-shape"}])
        self.assertEqual(self.did("github label"), [{"path": "repos/your-org/product-app/issues/1200/labels", "fields": [("labels[]", "agent-brief")]}])
        self.assertEqual([link["i"] for link in self.did("link two issues")],
                         [{"issueId": "id-AGT-40", "relatedIssueId": "id-CAP-12", "type": "related"},
                          {"issueId": "id-AGT-31", "relatedIssueId": "id-AGT-40", "type": "duplicate"}])

    def test_a_brief_needs_text_and_a_title_that_says_its_kind(self):
        for title, text in (("Export fails", "Some text"), ("[Bug] Export fails", "  \n")):
            with self.assertRaises(SystemExit):
                self.run_tool("brief", "AGT-31", "--repo", "your-org/product-app", "--title", title, "--body", self.brief_file(text))
        self.assertEqual(self.calls, [])

    def test_a_card_stays_open_when_linear_has_no_card_for_the_brief_yet(self):
        said = self.run_tool("brief", "AGT-31", "--repo", "your-org/product-app", "--title", "[Feature] One view", "--body", self.brief_file())
        self.assertIn("AGT-31 stays open: Linear has no card for the brief yet", said)
        self.assertEqual(self.did("link two issues"), [])

    def test_a_brief_that_could_not_be_labelled_says_so(self):
        self.refused = True
        with self.assertRaises(SystemExit) as stopped:
            self.run_tool("brief", "AGT-31", "--repo", "your-org/product-app", "--title", "[Bug] Export fails", "--body", self.brief_file())
        self.assertIn("is posted, but could not label", str(stopped.exception))
        self.assertIn("Add the label agent-brief", str(stopped.exception))

    def test_labels_are_created_only_where_they_are_missing(self):
        self.missing = ("agent-shape",)
        said = self.run_tool("labels")
        self.assertEqual(said.splitlines(), ["unchanged    label agent-intake", "unchanged    label agent-rejection-proposed", "created      label agent-shape in AGT"])
        self.assertEqual(self.did("create a label")[0]["i"]["teamId"], "team-agt")


if __name__ == "__main__":
    unittest.main()
