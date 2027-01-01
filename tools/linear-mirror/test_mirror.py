"""Checks the mirror's decisions against the mapping, with no calls to Linear or GitHub."""
import importlib.util
import json
import pathlib
import unittest

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("mirror", HERE / "mirror.py")
mirror = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mirror)
CONFIG = json.loads((HERE / "mirror.json").read_text())


def issue(*labels, state="open", reason=None):
    return {"state": state, "state_reason": reason, "labels": set(labels)}


def stage(github, pull_requests=()):
    return mirror.issue_stage(github, [mirror.pull_request_stage(set(labels), fresh, CONFIG)
                                       for labels, fresh in pull_requests], CONFIG)


class Stages(unittest.TestCase):
    def test_each_label_stage_in_order(self):
        labels = []
        for label, status in [("agent-brief", "Brief"), ("agent-task", "Queued"), ("agent-task-up-next", "Ready to clear"),
                              ("agent-task-approved", "Plan"), ("agent-plan-ready", "Plan"),
                              ("agent-build-ready", "Build")]:
            labels.append(label)
            self.assertEqual(stage(issue(*labels)), status, labels)

    def test_no_label_is_inbox(self):
        self.assertEqual(stage(issue("bug")), "Inbox")

    def test_losing_build_ready_goes_back_to_plan(self):
        self.assertEqual(stage(issue("agent-brief", "agent-task", "agent-task-approved", "agent-plan-ready")), "Plan")

    def test_pull_request_stages(self):
        task = issue("agent-task", "agent-build-ready")
        self.assertEqual(stage(task, [(["agent-pr-ready"], True)]), "In Review")
        self.assertEqual(stage(task, [(["agent-pr-ready", "agent-pr-changes-requested"], True)]), "In Review")
        self.assertEqual(stage(task, [(["agent-pr-ready", "agent-pr-signed-off"], True)]), "Agent Approved")
        self.assertEqual(stage(task, [(["agent-pr-ready", "agent-pr-signed-off", "agent-pr-approved"], True)]),
                         "Human Approved")

    def test_stale_sign_off_is_in_review(self):
        self.assertEqual(stage(issue("agent-build-ready"), [(["agent-pr-signed-off"], False)]), "In Review")

    def test_unlabelled_pull_request_leaves_the_issue_in_build(self):
        self.assertEqual(stage(issue("agent-build-ready"), [([], True)]), "Build")

    def test_slowest_pull_request_wins(self):
        both = [(["agent-pr-signed-off", "agent-pr-approved"], True), (["agent-pr-ready"], True)]
        self.assertEqual(stage(issue("agent-build-ready"), both), "In Review")

    def test_closed_issues(self):
        self.assertEqual(stage(issue("agent-build-ready", state="closed", reason="completed")), "Shipped")
        self.assertEqual(stage(issue("agent-brief", state="closed", reason="not_planned")), "Rejected")
        self.assertEqual(stage(issue("agent-brief", state="closed")), "Shipped")
        self.assertIsNone(stage(issue("agent-brief", state="closed", reason="duplicate")))


class Commands(unittest.TestCase):
    def move(self, actor, start, end, bot=False):
        return {"actor": actor, "bot": bot, "from": start, "to": end}

    def test_a_founder_clears_a_task(self):
        command = mirror.command_for("Plan", "Ready to clear", self.move("founder-one", "Ready to clear", "Plan"), CONFIG)
        self.assertEqual(command["adds"], "agent-task-approved")

    def test_a_founder_approves_a_pull_request(self):
        command = mirror.command_for("Human Approved", "Agent Approved",
                                     self.move("founder-two", "Agent Approved", "Human Approved"), CONFIG)
        self.assertEqual((command["adds"], command["on"]), ("agent-pr-approved", "pull request"))

    def test_an_agent_account_cannot_command(self):
        for actor in ("agent", "dev-agent", None):
            self.assertIsNone(mirror.command_for("Plan", "Ready to clear",
                                                 self.move(actor, "Ready to clear", "Plan"), CONFIG))

    def test_an_app_acting_for_a_founder_cannot_command(self):
        self.assertIsNone(mirror.command_for("Plan", "Ready to clear",
                                             self.move("founder-one", "Ready to clear", "Plan", bot=True), CONFIG))

    def test_a_founder_cannot_skip_a_stage(self):
        self.assertIsNone(mirror.command_for("Plan", "Queued", self.move("founder-one", "Queued", "Plan"), CONFIG))
        self.assertIsNone(mirror.command_for("Human Approved", "In Review",
                                             self.move("founder-one", "In Review", "Human Approved"), CONFIG))
        self.assertIsNone(mirror.command_for("Build", "Ready to clear", self.move("founder-one", "Ready to clear", "Build"), CONFIG))

    def test_no_history_is_no_command(self):
        self.assertIsNone(mirror.command_for("Plan", "Ready to clear", None, CONFIG))


class ClosingReferences(unittest.TestCase):
    def test_forms(self):
        body = "Closes #12\nfixes your-org/product-app#7 and Resolves: https://github.com/your-org/product-web/issues/3\nsee #99"
        self.assertEqual(mirror.closing_references(body, "your-org/product-api"),
                         [("your-org/product-api", 12), ("your-org/product-app", 7), ("your-org/product-web", 3)])

    def test_empty(self):
        self.assertEqual(mirror.closing_references(None, "a/b"), [])


if __name__ == "__main__":
    unittest.main()
