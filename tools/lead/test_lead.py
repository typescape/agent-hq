"""Checks the lead's tool: the routing table, the decisions, and a run from start to finish with a stand-in program."""
import contextlib
import importlib.util
import io
import json
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("lead", HERE / "lead.py")
lead = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lead)
CONFIG = json.loads((HERE / "routes.json").read_text())
REPO = "your-org/product-web"


TASK_OF_A_PULL = f"{REPO}#900"


def item(number, *labels, pull_request=False, has_open_pull_request=False):
    """Stand in for an issue or a pull request in the list of open issues. A pull request says it closes a task, as every builder's does."""
    found = {"repo": REPO, "number": number, "labels": set(labels), "is_pull_request": pull_request,
             "has_open_pull_request": has_open_pull_request, "title": f"Title {number}", "url": f"https://github.com/{REPO}/issues/{number}"}
    return dict(found, closes=TASK_OF_A_PULL) if pull_request else found


def route(*labels, **more):
    found = lead.route_for(item(1, *labels, **more), CONFIG)
    return (found["role"], found["routine"]) if found else None


def let_runs_finish():
    """Wait for every program a test started, before the test's folder is removed.

    A run is a program of its own that writes into the test's folder. One still
    going while the folder is removed makes the removal fail now and then.
    """
    for child in list(lead.CHILDREN):
        try:
            child.wait(timeout=20)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
    lead.CHILDREN.clear()


def stand_in_for_sub_issues(case):
    """Answer a read of the issues under a brief from the test's own items: each issue whose work is that brief, or `case.under` when a test sets it.

    Without this a look at a brief that has sub-issues would ask the real GitHub.
    """
    case.under = None
    case.addCleanup(setattr, lead, "sub_issues_of", lead.sub_issues_of)
    lead.sub_issues_of = lambda repo, number: case.under if case.under is not None else (
        [dict(i, state="open") for i in case.items if not i["is_pull_request"] and i.get("work") == f"{repo}#{number}" and i["number"] != int(number)], "")


class Routes(unittest.TestCase):
    def test_issue_stages(self):
        self.assertIsNone(route("bug"))
        self.assertEqual(route("agent-brief"), ("product-owner", "Review a brief"))
        self.assertIsNone(route("agent-brief", "agent-task"))
        self.assertIsNone(route("agent-brief", "agent-task", "agent-task-up-next"))
        cleared = ["agent-brief", "agent-task", "agent-task-up-next", "agent-task-approved"]
        self.assertEqual(route(*cleared), ("planner", "Plan"))
        self.assertEqual(route(*cleared, "agent-plan-ready"), ("plan-reviewer", "Plan review"))
        self.assertEqual(route(*cleared, "agent-plan-ready", "agent-build-ready"), ("builder", "Build"))

    def test_a_brief_sent_back_goes_to_the_feature_owner_and_not_the_product_owner(self):
        self.assertEqual(route("agent-brief", "agent-brief-changes-requested"), ("feature-owner", "Revise a brief"))
        self.assertEqual(route("agent-brief", "agent-brief-changes-requested", "agent-task"), ("feature-owner", "Revise a brief"))
        self.assertEqual(route("agent-brief", "agent-brief-changes-requested", "agent-task-approved", "agent-plan-ready"),
                         ("plan-reviewer", "Plan review"))

    def test_a_brief_sent_back_is_revised_before_design_starts_even_if_a_founder_cleared_it(self):
        both = ["agent-brief", "agent-task-approved", "agent-brief-changes-requested"]
        self.assertEqual(route(*both), ("feature-owner", "Revise a brief"))
        self.assertEqual(route("agent-brief", "agent-task-approved"), ("planner", "Plan"))

    def test_an_approved_brief_is_planned_once_and_its_tasks_carry_the_plan_from_there(self):
        approved = ["agent-brief", "agent-task", "agent-task-approved"]
        self.assertEqual(route(*approved), ("planner", "Plan"))
        planned = dict(item(1, *approved), sub_issues=2)
        self.assertIsNone(lead.route_for(planned, CONFIG))
        self.assertEqual(route("agent-plan-ready"), ("plan-reviewer", "Plan review"))
        self.assertEqual(route("agent-plan-ready", "agent-build-ready"), ("builder", "Build"))

    def test_findings_send_the_plan_back_to_the_planner_and_its_revision_back_to_review(self):
        self.assertEqual(route("agent-plan-ready", "agent-plan-changes-requested"), ("planner", "Revise the plan"))
        self.assertEqual(route("agent-plan-ready"), ("plan-reviewer", "Plan review"))
        self.assertEqual(route("agent-plan-ready", "agent-plan-changes-requested", "agent-build-ready"), ("builder", "Build"))
        legacy = ["agent-brief", "agent-task-approved", "agent-plan-ready", "agent-plan-changes-requested"]
        self.assertEqual(route(*legacy), ("planner", "Revise the plan"))

    def test_an_issue_with_an_open_pull_request_does_not_start_the_builder_again(self):
        self.assertIsNone(route("agent-build-ready", has_open_pull_request=True))

    def test_pull_request_stages(self):
        self.assertIsNone(route(pull_request=True))
        self.assertEqual(route("agent-pr-ready", pull_request=True), ("build-reviewer", "Code review"))
        self.assertEqual(route("agent-pr-ready", "agent-pr-changes-requested", pull_request=True), ("builder", "Fix"))
        one = ["agent-pr-ready", "agent-pr-signed-off-claude"]
        both = one + ["agent-pr-signed-off-gemini"]
        self.assertEqual(route(*one, pull_request=True), ("build-reviewer-gemini", "Code review"))
        self.assertEqual(route(*one, "agent-pr-changes-requested", pull_request=True), ("builder", "Fix"))
        self.assertIsNone(route(*both, pull_request=True))
        signed = both + ["agent-pr-signed-off"]
        self.assertEqual(route(*signed, pull_request=True), ("builder", "Final eval"))
        self.assertEqual(route("agent-pr-ready", "agent-pr-signed-off", pull_request=True), ("builder", "Final eval"))
        self.assertIsNone(route(*signed, "agent-pr-eval-passed", pull_request=True))
        self.assertIsNone(route(*signed, "agent-pr-eval-skipped", pull_request=True))
        self.assertEqual(route(*signed, "agent-pr-changes-requested", pull_request=True), ("builder", "Fix"))
        self.assertEqual(route("agent-pr-ready", "agent-pr-signed-off-gemini", pull_request=True), ("build-reviewer", "Code review"))
        self.assertIsNone(route(*both, "agent-pr-signed-off", "agent-pr-approved", pull_request=True))

    def test_issue_labels_on_a_pull_request_start_nobody(self):
        self.assertIsNone(route("agent-brief", pull_request=True))

    def test_what_waits_on_a_founder(self):
        self.assertEqual(lead.founder_step(item(1, "agent-task", "agent-task-up-next"), CONFIG), "Approve the task: comment /approve")
        self.assertIsNone(lead.founder_step(item(1, "agent-task-up-next", "agent-task-approved"), CONFIG))
        self.assertIsNone(lead.founder_step(item(2, "agent-pr-signed-off", pull_request=True), CONFIG))
        self.assertEqual(lead.founder_step(item(2, "agent-pr-signed-off", "agent-pr-eval-passed", pull_request=True), CONFIG),
                         "Approve the merge: comment /approve. Its final eval passed")
        self.assertEqual(lead.founder_step(item(2, "agent-pr-signed-off", "agent-pr-eval-skipped", pull_request=True), CONFIG),
                         "Approve the merge: comment /approve. Its final eval left something unproven, so read what first")
        approved = item(2, "agent-pr-signed-off", "agent-pr-eval-passed", "agent-pr-approved", pull_request=True)
        self.assertEqual(lead.founder_step(approved, CONFIG), "Merge it. Approved pull requests are merged by a founder for now")
        self.assertEqual((lead.founder_rule(approved, CONFIG).get("command"), lead.founder_rule(item(2, "agent-pr-signed-off", "agent-pr-eval-skipped", pull_request=True), CONFIG)["command"]),
                         (None, "approve"))

    def test_every_label_s_description_fits_github_s_limit(self):
        rows = [line.split("\t") for line in (HERE.parent / "repo-setup" / "labels.tsv").read_text().splitlines()[1:] if line.strip()]
        self.assertEqual([name for name, _, words in rows if len(words) > 100], [])

    def test_every_role_in_a_route_has_a_start_file_with_a_prompt(self):
        for found in CONFIG["issue_routes"] + CONFIG["pull_request_routes"]:
            prompt = lead.prompt_for(found["role"], found["routine"], "https://example.test/1", CONFIG)
            self.assertIn(found["routine"], prompt)
            self.assertNotIn("ROUTINE", prompt)
            self.assertIn("\nTask: https://example.test/1\n", prompt)


def ref_of(found):
    return f"{found['repo']}#{found['number']}"


def ended(ref, role, routine, labels, status=lead.DONE):
    return {"started_at": lead.stamp(), "ref": ref, "role": role, "routine": routine, "labels": sorted(labels), "status": status}


class Decisions(unittest.TestCase):
    def actions(self, items, runs=()):
        return {d["ref"]: d["action"] for d in lead.decide(items, list(runs), CONFIG)}

    def test_start_when_nobody_is_on_it(self):
        self.assertEqual(self.actions([item(1, "agent-brief"), item(2, "bug")]), {f"{REPO}#1": "start"})

    def test_a_live_run_on_the_task_blocks_any_other(self):
        live = ended(f"{REPO}#1", "builder", "Build", [], lead.LIVE)
        self.assertEqual(self.actions([item(1, "agent-brief")], [live]), {f"{REPO}#1": "running"})

    def test_no_more_live_runs_than_the_limit(self):
        items = [item(n, "agent-brief") for n in range(1, 6)]
        self.assertEqual(list(self.actions(items).values()), ["start"] * 3 + ["queued"] * 2)
        live = [ended(f"{REPO}#9{n}", "builder", "Build", [], lead.LIVE) for n in range(3)]
        self.assertEqual(set(self.actions(items, live).values()), {"queued"})

    def test_stuck_after_two_runs_that_changed_nothing(self):
        once = [ended(f"{REPO}#1", "product-owner", "Review a brief", ["agent-brief"], lead.DIED)]
        self.assertEqual(self.actions([item(1, "agent-brief")], once), {f"{REPO}#1": "start"})
        self.assertEqual(self.actions([item(1, "agent-brief")], once * 2), {f"{REPO}#1": "stuck"})

    def test_a_task_that_comes_back_for_another_round_is_not_stuck(self):
        review = ended(f"{REPO}#1", "product-owner", "Review a brief", ["agent-brief"])
        revise = ended(f"{REPO}#1", "feature-owner", "Revise a brief", ["agent-brief", "agent-brief-changes-requested"])
        self.assertEqual(self.actions([item(1, "agent-brief")], [review, review, revise]), {f"{REPO}#1": "start"})
        self.assertEqual(self.actions([item(1, "agent-brief")], [review, revise, review]), {f"{REPO}#1": "start"})
        self.assertEqual(self.actions([item(1, "agent-brief")], [revise, review, review]), {f"{REPO}#1": "stuck"})
        other = ended(f"{REPO}#7", "builder", "Build", ["agent-build-ready"])
        self.assertEqual(self.actions([item(1, "agent-brief")], [review, other, review]), {f"{REPO}#1": "stuck"})

    def test_one_role_s_session_takes_one_run_at_a_time_across_an_issue_and_its_pull_request(self):
        live = dict(ended(f"{REPO}#3", "builder", "Build", [], lead.LIVE), work=f"{REPO}#3")
        mine = dict(item(5, "agent-pr-changes-requested", pull_request=True), work=f"{REPO}#3")
        other = dict(item(6, "agent-pr-changes-requested", pull_request=True), work=f"{REPO}#4")
        review = dict(item(7, "agent-pr-ready", pull_request=True), work=f"{REPO}#3")
        decisions = {d["ref"]: (d["action"], d["why"]) for d in lead.decide([mine, other, review], [live], CONFIG)}
        self.assertEqual(decisions[f"{REPO}#5"], ("running", "this role's session for this work is busy"))
        self.assertEqual((decisions[f"{REPO}#6"][0], decisions[f"{REPO}#7"][0]), ("start", "start"))

    def test_a_task_and_its_pull_request_belong_to_the_work_of_their_brief(self):
        def fact(number, *labels, body="", pull_request=False, parent=None):
            return {"number": number, "state": "open", "state_reason": None, "labels": set(labels), "body": body,
                    "is_pull_request": pull_request, "title": "", "url": "", "parent": parent, "sub_issues": 0}
        epic, brief = f"{REPO}#1", f"{REPO}#2"
        before, lead.read_repo = lead.read_repo, lambda repo: {
            1: fact(1), 2: fact(2, "agent-brief", "agent-task-approved", parent=epic), 3: fact(3, "agent-plan-ready", parent=brief),
            4: fact(4, "agent-pr-ready", body="Closes #3", pull_request=True), 5: fact(5, "agent-plan-ready", parent=epic),
            6: fact(6, "agent-pr-ready", body="Closes #99", pull_request=True)}
        try:
            items = {i["number"]: i for i in lead.read_items([REPO])}
        finally:
            lead.read_repo = before
        self.assertEqual([items[n]["work"] for n in (1, 2, 3, 4, 5, 6)], [epic, brief, brief, brief, f"{REPO}#5", f"{REPO}#99"])

    def test_a_pull_request_belongs_to_the_work_of_the_issue_it_closes(self):
        def fact(number, body="", pull_request=False):
            return {"number": number, "state": "open", "state_reason": None, "labels": set(), "body": body,
                    "is_pull_request": pull_request, "title": "", "url": "", "parent": None, "sub_issues": 0}
        before, lead.read_repo = lead.read_repo, lambda repo: {3: fact(3), 5: fact(5, "Closes #3 and fixes #4", True), 6: fact(6, "No issue", True)}
        try:
            items = {i["number"]: i for i in lead.read_items([REPO])}
        finally:
            lead.read_repo = before
        self.assertEqual([items[n]["work"] for n in (3, 5, 6)], [f"{REPO}#3", f"{REPO}#3", f"{REPO}#6"])
        self.assertTrue(items[3]["has_open_pull_request"])

    def test_records_kept_under_the_old_names_are_read_under_today_s(self):
        old_key = "emp" + "loyee"
        with tempfile.TemporaryDirectory() as folder:
            before, lead.STATE = lead.STATE, pathlib.Path(folder)
            try:
                stored = [{"id": "a", old_key: "system-" + "designer", "routine": "Plan", "ref": f"{REPO}#3", "labels": [],
                           "status": lead.DONE, "started_at": lead.stamp(), "exit": 0, "folder": folder},
                          {"id": "b", old_key: "product-owner", "routine": "Review a brief", "ref": f"{REPO}#1", "labels": [],
                           "status": lead.DONE, "started_at": lead.stamp(), "exit": 0, "folder": folder}]
                (lead.STATE / "runs.json").write_text(json.dumps(stored))
                self.assertEqual([(run["role"], old_key in run) for run in lead.load_runs()], [("planner", False), ("product-owner", False)])
                self.assertNotIn(old_key, (lead.STATE / "runs.json").read_text())
                (lead.STATE / "sessions").mkdir()
                (lead.STATE / "sessions" / "x.json").write_text(json.dumps({old_key: "design-" + "reviewer", "work": f"{REPO}#3"}))
                self.assertEqual(lead.load_session("x"), {"role": "plan-reviewer", "work": f"{REPO}#3"})
            finally:
                lead.STATE = before

    def test_new_labels_mean_a_new_step_with_its_own_tries(self):
        twice = [ended(f"{REPO}#1", "builder", "Fix", ["agent-pr-changes-requested", "agent-pr-ready"])] * 2
        again = item(1, "agent-pr-ready", "agent-pr-changes-requested", "bug", pull_request=True)
        self.assertEqual(self.actions([again], twice), {f"{REPO}#1": "start"})


APP, API = "your-org/product-app", "your-org/product-api"
WORK = f"{APP}#1164"
SIGNED = ("agent-pr-ready", "agent-pr-signed-off-claude", "agent-pr-signed-off-gemini", "agent-pr-signed-off")


def task_of(repo, number, *labels, together=None, after=None, parent=WORK):
    """Stand in for a task under the brief, with a section on its final eval when `together` or `after` is given."""
    found = dict(item(number, "agent-plan-ready", "agent-build-ready", *labels, has_open_pull_request=True), repo=repo, work=parent, parent=parent, state="open",
                 url=f"https://github.com/{repo}/issues/{number}")
    if together is not None or after is not None:
        found["eval_order"] = {"with": list(together or []), "after": list(after or [])}
    return found


def pull_of(repo, number, closes, *labels, work=WORK):
    return dict(item(number, *labels, pull_request=True), repo=repo, work=work, closes=closes, url=f"https://github.com/{repo}/pull/{number}")


class EvalOrders(unittest.TestCase):
    """The sections on how final evals run: which tasks are evaluated together, and which merge first."""

    def setUp(self):
        self.reads, self.closed, self.failing = [], {}, set()
        self.addCleanup(setattr, lead, "issue_facts", lead.issue_facts)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(setattr, lead, "STATE", lead.STATE)
        lead.STATE = pathlib.Path(folder.name)
        lead.ORDERS.update(read={}, unread={})
        lead.SAID_ON_ORDER.clear()
        self.addCleanup(lambda: (lead.ORDERS.update(read={}, unread={}), lead.SAID_ON_ORDER.clear()))
        lead.issue_facts = self.issue_facts
        self.brief = dict(item(1164, "agent-brief", "agent-task-approved"), repo=APP, work=WORK, sub_issues=3)
        self.app_task = task_of(APP, 1103, together=[f"{REPO}#273"], after=[])
        self.web_task = task_of(REPO, 273, together=[], after=[])
        self.api_task = task_of(API, 571)

    def issue_facts(self, repo, number):
        ref = f"{repo}#{number}"
        self.reads.append(ref)
        if ref in self.failing:
            return None, "gh: Bad Gateway (HTTP 502)"
        if ref in self.closed:
            return dict({"is_pull_request": False}, **self.closed[ref], repo=repo, number=int(number)), ""
        return None, "gh: Not Found (HTTP 404)"

    def close(self, task, reason="completed"):
        """Take a task out of the list of open issues, as GitHub's list would once it is closed, and let a read find it closed."""
        body = lead.eval_order.section(task["eval_order"]["with"], task["eval_order"]["after"]) if "eval_order" in task else ""
        self.closed[ref_of(task)] = {"state": "closed", "state_reason": reason, "labels": set(task["labels"]), "parent": task["parent"], "body": body}

    def decide(self, items, runs=()):
        lead.note_eval_orders(items, CONFIG)
        return {d["ref"]: d for d in lead.decide(items, list(runs), CONFIG) if d["routine"] == "Final eval"}

    def why(self, items, ref, runs=()):
        step = self.decide(items, runs)[ref]
        return step["action"], step["why"]

    def test_a_task_s_section_is_read_from_its_body_and_a_pull_request_s_is_not(self):
        def fact(number, body="", pull_request=False):
            return {"number": number, "state": "open", "state_reason": None, "labels": set(), "body": body,
                    "is_pull_request": pull_request, "title": "", "url": "", "parent": None, "sub_issues": 0}
        written = "## Plan\n\nDo it.\n\n" + lead.eval_order.section([f"{REPO}#273"], [f"{API}#571"])
        before, lead.read_repo = lead.read_repo, lambda repo: {
            3: fact(3, written), 4: fact(4, "## Plan"), 5: fact(5, written, True), 6: fact(6, written.replace("Merges after", "Merges before"))}
        try:
            items = {i["number"]: i for i in lead.read_items([REPO])}
        finally:
            lead.read_repo = before
        self.assertEqual(items[3]["eval_order"], {"with": [f"{REPO}#273"], "after": [f"{API}#571"]})
        self.assertNotIn("eval_order", items[4])
        self.assertNotIn("eval_order", items[5])
        self.assertIn("a line the section doesn't allow", items[6]["eval_order"]["unreadable"])

    def test_a_group_holds_the_final_eval_until_every_other_task_of_it_has_a_signed_off_pull_request(self):
        self.app_task["eval_order"]["after"] = []
        app_pr = pull_of(APP, 1200, f"{APP}#1103", *SIGNED)
        items = [self.brief, self.app_task, self.web_task, app_pr]
        self.assertEqual(self.why(items, f"{APP}#1200"),
                         ("queued", "its final eval waits: product-web#273 is evaluated together with it and has no pull request yet"))
        self.assertEqual(self.decide(items)[f"{APP}#1200"]["held"], "Final eval waits: product-web#273 is evaluated together with it and has no pull request yet")
        web_pr = pull_of(REPO, 300, f"{REPO}#273", "agent-pr-ready", "agent-pr-signed-off-claude")
        items.append(web_pr)
        self.assertEqual(self.why(items, f"{APP}#1200"),
                         ("queued", "its final eval waits: product-web#273 is evaluated together with it, and its pull request product-web#300 isn't signed off yet"))
        web_pr["labels"] |= set(SIGNED)
        steps = self.decide(items)
        self.assertEqual(sorted(step["action"] for step in steps.values()), ["queued", "start"])
        self.assertEqual(self.reads, [])

    def test_naming_a_task_on_one_side_is_enough_for_both_to_wait(self):
        self.app_task["eval_order"]["after"] = []
        self.web_task["eval_order"]["after"] = []
        web_pr = pull_of(REPO, 300, f"{REPO}#273", *SIGNED)
        self.assertEqual(self.why([self.brief, self.app_task, self.web_task, web_pr], f"{REPO}#300"),
                         ("queued", "its final eval waits: product-app#1103 is evaluated together with it and has no pull request yet"))
        del self.web_task["eval_order"]
        lead.save_marks("orders.json", {})
        self.assertEqual(self.why([self.brief, self.app_task, self.web_task, web_pr], f"{REPO}#300")[1],
                         "its final eval waits: product-app#1103 is evaluated together with it and has no pull request yet")

    def test_a_task_that_loses_its_section_holds_every_final_eval_of_its_brief_until_it_is_back(self):
        app_pr, web_pr = pull_of(APP, 1110, f"{APP}#1103", *SIGNED), pull_of(REPO, 300, f"{REPO}#273", *SIGNED)
        items = [self.brief, self.app_task, self.web_task, app_pr, web_pr]
        self.assertEqual(sorted(step["action"] for step in self.decide(items).values()), ["queued", "start"])
        del self.app_task["eval_order"]
        steps = self.decide(items)
        why = ("its final eval waits: product-app#1103 had a section on how its final eval runs and it is gone from its body. "
               "Set it again with tools/task/order.py, or comment /retry on product-app#1103 to go on without it")
        self.assertEqual({ref: (step["action"], step["why"]) for ref, step in steps.items()},
                         {f"{APP}#1110": ("queued", why), f"{REPO}#300": ("queued", why)})
        self.assertIn("Its section on how its final eval runs was there and is gone", lead.check_problems(items, CONFIG)[0][1])
        said = lead.eval_order_lines(items, list(steps.values()), CONFIG)
        self.assertEqual(said, [f"{APP}#1103 had a section on how its final eval runs and it is gone from its body, so every final eval of "
                                f"{WORK} is held. Set it again with tools/task/order.py, or a founder comments /retry on it"])
        self.assertEqual(lead.eval_order_lines(items, list(steps.values()), CONFIG), [])
        self.app_task["eval_order"] = {"with": [f"{REPO}#273"], "after": []}
        self.assertEqual(sorted(step["action"] for step in self.decide(items).values()), ["queued", "start"])

    def test_a_brief_whose_only_section_is_lost_is_still_held(self):
        app_pr, web_pr = pull_of(APP, 1110, f"{APP}#1103", *SIGNED), pull_of(REPO, 300, f"{REPO}#273", *SIGNED)
        del self.web_task["eval_order"]
        items = [self.brief, self.app_task, self.web_task, app_pr, web_pr]
        self.decide(items)
        del self.app_task["eval_order"]
        self.assertEqual({step["action"] for step in self.decide(items).values()}, {"queued"})

    def test_a_task_never_seen_with_a_section_or_no_longer_open_holds_nothing(self):
        app_pr = pull_of(APP, 1110, f"{APP}#1103", *SIGNED)
        del self.web_task["eval_order"]
        items = [self.brief, self.app_task, self.web_task, app_pr, pull_of(REPO, 300, f"{REPO}#273", *SIGNED)]
        self.assertEqual(sorted(step["action"] for step in self.decide(items).values()), ["queued", "start"])
        self.decide([self.brief, self.app_task])
        self.assertEqual(lead.load_marks("orders.json"), {f"{APP}#1103": {"brief": WORK}})

    def test_a_task_of_the_group_that_shipped_or_was_closed_as_not_planned_holds_nothing(self):
        self.app_task["eval_order"]["after"] = []
        app_pr = pull_of(APP, 1200, f"{APP}#1103", *SIGNED)
        for reason in ("completed", "not_planned"):
            lead.ORDERS.update(read={}, unread={})
            self.close(self.web_task, reason)
            self.assertEqual(self.why([self.brief, self.app_task, app_pr], f"{APP}#1200")[0], "start", reason)
        self.assertEqual(self.reads, [f"{REPO}#273", f"{REPO}#273"])

    def test_a_task_that_merges_first_holds_the_final_eval_until_it_is_closed_as_merged(self):
        self.app_task["eval_order"]["after"] = [f"{API}#571"]
        app_pr = pull_of(APP, 1200, f"{APP}#1103", *SIGNED)
        web_pr = pull_of(REPO, 300, f"{REPO}#273", *SIGNED)
        items = [self.brief, self.app_task, self.web_task, self.api_task, app_pr, web_pr]
        self.assertEqual(self.why(items, f"{APP}#1200")[1],
                         "its final eval waits: product-api#571 has to merge first, and has no pull request yet")
        api_pr = pull_of(API, 572, f"{API}#571", *SIGNED, "agent-pr-eval-skipped")
        items.append(api_pr)
        self.assertEqual(self.why(items, f"{APP}#1200")[1],
                         "its final eval waits: product-api#571 has to merge first, and its pull request product-api#572 isn't merged yet")
        self.close(self.api_task, "not_planned")
        items = [self.brief, self.app_task, self.web_task, app_pr, web_pr]
        self.assertEqual(self.why(items, f"{APP}#1200")[1], "its final eval waits: product-api#571 has to merge first, but it was closed as not planned, "
                                                               "so it never will. Change the order with tools/task/order.py")
        lead.ORDERS.update(read={}, unread={})
        self.close(self.api_task)
        self.assertEqual(sorted(step["action"] for step in self.decide(items).values()), ["queued", "start"])

    def test_an_order_that_names_another_brief_s_task_or_cannot_be_met_holds_the_eval_and_says_so(self):
        app_pr = pull_of(APP, 1200, f"{APP}#1103", *SIGNED)
        web_pr = pull_of(REPO, 300, f"{REPO}#273", *SIGNED)
        other = task_of(REPO, 280, parent=f"{APP}#1300")
        cases = [
            ({"with": [f"{REPO}#280"], "after": []}, None,
             "product-web#280 is named in how this work's final evals run, but it is under product-app#1300, not under product-app#1164"),
            ({"with": [f"{REPO}#273"], "after": []}, {"with": [], "after": [f"{APP}#1103"]},
             "the order can't be met, because product-web#273 is evaluated together with your-org/product-app#1103, and also has to merge after it. Change it with tools/task/order.py"
             .replace("product-web#273 is", "your-org/product-web#273 is")),
            ({"with": [], "after": [f"{REPO}#273"]}, {"with": [], "after": [f"{APP}#1103"]},
             "the order can't be met, because the merges wait for each other in a loop: your-org/product-app#1103, which merges after "
             "your-org/product-web#273, which merges after your-org/product-app#1103. Change it with tools/task/order.py"),
        ]
        for app_order, web_order, why in cases:
            self.app_task["eval_order"] = app_order
            if web_order is None:
                self.web_task.pop("eval_order", None)
            else:
                self.web_task["eval_order"] = web_order
            items = [self.brief, self.app_task, self.web_task, other, app_pr, web_pr]
            step = self.decide(items)[f"{APP}#1200"]
            self.assertEqual((step["action"], step["why"]), ("queued", f"its final eval waits: {why}"))

    def test_a_section_a_hand_broke_holds_the_eval(self):
        self.app_task["eval_order"] = {"unreadable": "it has a line the section doesn't allow: - Merges before: x"}
        app_pr = pull_of(APP, 1200, f"{APP}#1103", *SIGNED)
        self.assertEqual(self.why([self.brief, self.app_task, self.web_task, app_pr], f"{APP}#1200"),
                         ("queued", "its final eval waits: the section on how the final eval of product-app#1103 runs can't be read: "
                                    "it has a line the section doesn't allow: - Merges before: x. Set it again with tools/task/order.py"))

    def test_a_broken_section_on_a_task_that_names_this_one_holds_its_eval_even_when_this_task_has_none(self):
        self.app_task["eval_order"] = {"unreadable": "it has a line the section doesn't allow: - Merges before: x"}
        del self.web_task["eval_order"]
        web_pr = pull_of(REPO, 300, f"{REPO}#273", *SIGNED)
        self.assertEqual(self.why([self.brief, self.app_task, self.web_task, web_pr], f"{REPO}#300"),
                         ("queued", "its final eval waits: the section on how the final eval of product-app#1103 runs can't be read: "
                                    "it has a line the section doesn't allow: - Merges before: x. Set it again with tools/task/order.py"))

    def test_a_pull_request_or_an_open_issue_missing_from_the_list_is_read_once_a_look_and_held_by_what_it_is(self):
        app_pr = pull_of(APP, 1200, f"{APP}#1103", *SIGNED)
        web_pr = pull_of(REPO, 300, f"{REPO}#273", *SIGNED)
        self.app_task["eval_order"] = {"with": [f"{REPO}#300"], "after": []}
        self.closed[f"{REPO}#300"] = {"state": "open", "state_reason": None, "labels": set(SIGNED), "parent": None, "body": "", "is_pull_request": True}
        items = [self.brief, self.app_task, self.web_task, app_pr, web_pr]
        self.assertEqual(self.why(items, f"{APP}#1200")[1], "its final eval waits: product-web#300 is named in how this work's final evals run, "
                                                               "but it is a pull request. Name the task it closes, with tools/task/order.py")
        outside = "your-org/product-elsewhere#9"
        self.app_task["eval_order"] = {"with": [], "after": [outside]}
        self.closed[outside] = {"state": "open", "state_reason": None, "labels": {"agent-plan-ready"}, "parent": WORK, "body": ""}
        self.reads.clear()
        for _ in range(2):
            self.assertEqual(self.why(items, f"{APP}#1200")[1], "its final eval waits: product-elsewhere#9 has to merge first, and has no pull request yet")
        self.assertEqual(self.reads, [outside, outside])
        self.assertEqual(lead.check_problems(items, CONFIG), [])

    def test_only_a_task_closed_as_completed_is_kept_and_one_seen_open_again_is_read_afresh(self):
        self.app_task["eval_order"]["after"] = [f"{API}#571"]
        app_pr = pull_of(APP, 1200, f"{APP}#1103", *SIGNED)
        web_pr = pull_of(REPO, 300, f"{REPO}#273", *SIGNED)
        items = [self.brief, self.app_task, self.web_task, app_pr, web_pr]
        for reason in ("not_planned", "duplicate", None):
            self.close(self.api_task, reason)
            self.assertIn(f"has to merge first, but it was closed as {(reason or 'nothing').replace('_', ' ')}, so it never will", self.why(items, f"{APP}#1200")[1])
        self.assertEqual(len(self.reads), 3)
        self.close(self.api_task)
        self.assertEqual(sorted(step["action"] for step in self.decide(items).values()), ["queued", "start"])
        self.decide(items)
        self.assertEqual(len(self.reads), 4)
        self.decide(items + [self.api_task])
        self.close(self.api_task, "not_planned")
        self.assertIn("closed as not planned", self.why(items, f"{APP}#1200")[1])
        self.assertEqual(len(self.reads), 5)

    def test_a_task_whose_eval_is_skipped_in_a_group_holds_nothing_once_signed_off_and_waits_for_the_group_itself(self):
        self.app_task["eval_order"] = {"with": [f"{API}#571"], "after": []}
        del self.web_task["eval_order"]
        app_pr = pull_of(APP, 1200, f"{APP}#1103", *SIGNED)
        api_pr = pull_of(API, 572, f"{API}#571", *SIGNED)
        steps = self.decide([self.brief, self.app_task, self.web_task, self.api_task, api_pr])
        self.assertEqual(steps[f"{API}#572"]["why"], "its final eval waits: product-app#1103 is evaluated together with it and has no pull request yet")
        api_pr["labels"].add("agent-pr-eval-skipped")
        self.assertEqual(self.why([self.brief, self.app_task, self.web_task, self.api_task, api_pr, app_pr], f"{APP}#1200")[0], "start")

    def test_a_read_that_fails_holds_the_eval_is_listed_as_a_problem_and_is_printed_once(self):
        self.app_task["eval_order"]["after"] = [f"{API}#571"]
        self.failing.add(f"{API}#571")
        app_pr = pull_of(APP, 1200, f"{APP}#1103", *SIGNED)
        web_pr = pull_of(REPO, 300, f"{REPO}#273", *SIGNED)
        items = [self.brief, self.app_task, self.web_task, app_pr, web_pr]
        steps = self.decide(items)
        self.assertEqual({step["action"] for step in steps.values()}, {"queued"})
        self.assertEqual(steps[f"{APP}#1200"]["why"], "its final eval waits: product-api#571 can't be read, so what it holds isn't known. "
                                                          "GitHub said: gh: Bad Gateway (HTTP 502)")
        self.assertIn("product-api#571 can't be read. GitHub said: gh: Bad Gateway (HTTP 502)",
                      dict((ref_of(i), what) for i, what in lead.check_problems(items, CONFIG))[f"{APP}#1200"])
        lines = lead.eval_order_lines(items, list(steps.values()), CONFIG)
        self.assertEqual(len(lines), 2)
        self.assertEqual(lead.eval_order_lines(items, list(steps.values()), CONFIG), [])
        self.failing.clear()
        self.close(self.api_task)
        steps = self.decide(items)
        self.assertEqual(sorted(step["action"] for step in steps.values()), ["queued", "start"])
        self.assertEqual(lead.check_problems(items, CONFIG), [])

    def test_a_task_read_as_closed_is_not_read_again(self):
        self.app_task["eval_order"]["after"] = [f"{API}#571"]
        self.close(self.api_task)
        app_pr = pull_of(APP, 1200, f"{APP}#1103", *SIGNED)
        web_pr = pull_of(REPO, 300, f"{REPO}#273", *SIGNED)
        for _ in range(3):
            self.decide([self.brief, self.app_task, self.web_task, app_pr, web_pr])
        self.assertEqual(self.reads, [f"{API}#571"])
        self.decide([self.brief, self.app_task, self.web_task, pull_of(APP, 1200, f"{APP}#1103", "agent-pr-ready")])
        self.assertEqual(len(self.reads), 1)

    def test_with_no_section_the_open_pull_requests_decide_as_before_and_the_lead_says_so_once(self):
        for task in (self.app_task, self.web_task):
            del task["eval_order"]
        app_pr = pull_of(APP, 1200, f"{APP}#1103", *SIGNED)
        items = [self.brief, self.app_task, self.web_task, self.api_task, app_pr]
        steps = self.decide(items)
        self.assertEqual(steps[f"{APP}#1200"]["action"], "start")
        items.append(pull_of(REPO, 300, f"{REPO}#273", "agent-pr-ready"))
        steps = self.decide(items)
        self.assertEqual(steps[f"{APP}#1200"]["why"], "another pull request of this work is still in review, and they are evaluated together")
        lines = lead.eval_order_lines(items, list(steps.values()), CONFIG)
        self.assertEqual(lines, [f"{WORK} has 3 tasks and says nothing about how their final evals run, so a final eval waits only for the pull requests "
                                 "of the work that are open now. tools/task/order.py sets the order"])
        self.assertEqual(lead.eval_order_lines(items, list(steps.values()), CONFIG), [])
        self.assertEqual(self.reads, [])

    def test_a_declared_brief_s_final_eval_does_not_wait_for_a_pull_request_outside_its_group(self):
        self.app_task["eval_order"] = {"with": [], "after": []}
        del self.web_task["eval_order"]
        app_pr = pull_of(APP, 1200, f"{APP}#1103", *SIGNED)
        web_pr = pull_of(REPO, 300, f"{REPO}#273", "agent-pr-ready")
        self.assertEqual(self.why([self.brief, self.app_task, self.web_task, app_pr, web_pr], f"{APP}#1200")[0], "start")

    def test_one_final_eval_at_a_time_still_holds_with_a_group(self):
        self.app_task["eval_order"]["after"] = []
        self.web_task["eval_order"]["after"] = []
        elsewhere = f"{REPO}#400"
        items = [self.brief, self.app_task, self.web_task, pull_of(APP, 1200, f"{APP}#1103", *SIGNED), pull_of(REPO, 300, f"{REPO}#273", *SIGNED),
                 pull_of(REPO, 401, elsewhere, *SIGNED, work=elsewhere)]
        steps = self.decide(items)
        self.assertEqual(sorted(step["action"] for step in steps.values()), ["queued", "queued", "start"])
        live = [ended(next(ref for ref, step in steps.items() if step["action"] == "start"), "builder", "Final eval", [], lead.LIVE)]
        self.assertEqual(sorted(step["action"] for step in self.decide(items, live).values()), ["queued", "queued", "running"])

    def test_a_brief_shaped_like_1164_evaluates_studio_and_admin_once_together_after_the_server_merges(self):
        for task in (self.app_task, self.web_task):
            task["eval_order"]["after"] = [f"{API}#571"]
        api_pr = pull_of(API, 572, f"{API}#571", *SIGNED, "agent-pr-eval-skipped")
        app_pr = pull_of(APP, 1200, f"{APP}#1103", *SIGNED)
        items = [self.brief, self.app_task, self.web_task, self.api_task, api_pr, app_pr]
        self.assertNotIn(f"{API}#572", self.decide(items))
        self.assertEqual(self.why(items, f"{APP}#1200")[1], "its final eval waits: product-web#273 is evaluated together with it and has no pull request yet")
        web_pr = pull_of(REPO, 300, f"{REPO}#273", "agent-pr-ready")
        items.append(web_pr)
        self.assertEqual(self.why(items, f"{APP}#1200")[1],
                         "its final eval waits: product-web#273 is evaluated together with it, and its pull request product-web#300 isn't signed off yet")
        web_pr["labels"] |= set(SIGNED)
        steps = self.decide(items)
        self.assertEqual({ref: step["why"] for ref, step in steps.items()}, {
            f"{APP}#1200": "its final eval waits: product-api#571 has to merge first, and its pull request product-api#572 isn't merged yet",
            f"{REPO}#300": "its final eval waits: product-api#571 has to merge first, and its pull request product-api#572 isn't merged yet"})
        api_pr["labels"].add("agent-pr-approved")
        self.close(self.api_task)
        items = [self.brief, self.app_task, self.web_task, app_pr, web_pr]
        steps = self.decide(items)
        self.assertEqual(sorted(step["action"] for step in steps.values()), ["queued", "start"])
        started = next(ref for ref, step in steps.items() if step["action"] == "start")
        live = [ended(started, "builder", "Final eval", [], lead.LIVE)]
        self.assertEqual({step["action"] for step in self.decide(items, live).values()}, {"queued", "running"})
        for pr in (app_pr, web_pr):
            pr["labels"].add("agent-pr-eval-passed")
        self.assertEqual(self.decide(items, [dict(live[0], status=lead.DONE)]), {})
        self.assertEqual(self.reads, [f"{API}#571"])


NEW = f"{APP}#1400"
LOCKED = ("agent-eval", "agent-plan-ready", "agent-build-ready")


def eval_of(number, tasks, after=(), *labels, verdict="No run yet."):
    """Stand in for an eval issue under the brief NEW, as read_items gives it."""
    return dict(item(number, *(labels or LOCKED)), repo=APP, work=NEW, parent=NEW, state="open", url=f"https://github.com/{APP}/issues/{number}",
                eval_group={"tasks": list(tasks), "after": list(after)}, eval_verdict=verdict)


class Evals(unittest.TestCase):
    """An eval issue: the lead starts the evaluator on it once its group is ready, one eval at a time, and the old final eval stays for the rest."""

    def setUp(self):
        self.reads, self.closed, self.acts = [], {}, []
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name in ("STATE", "issue_facts", "act", "load_runs"):
            self.addCleanup(setattr, lead, name, getattr(lead, name))
        lead.STATE = pathlib.Path(folder.name)
        lead.ORDERS.update(read={}, unread={})
        self.addCleanup(lambda: lead.ORDERS.update(read={}, unread={}))
        lead.issue_facts = self.issue_facts
        lead.act = lambda doing, path, method="POST", fields=(): self.acts.append((method, path, list(fields))) or (True, "")
        self.runs = []
        lead.load_runs = lambda: list(self.runs)
        self.brief = dict(item(1400, "agent-brief", "agent-task-approved"), repo=APP, work=NEW, sub_issues=4)
        self.app_task = task_of(APP, 1401, parent=NEW)
        self.web_task = task_of(REPO, 401, parent=NEW)
        self.api_task = task_of(API, 601, parent=NEW)
        self.eval = eval_of(1410, [f"{APP}#1401", f"{REPO}#401"], [f"{API}#601"])
        self.app_pr = pull_of(APP, 1420, f"{APP}#1401", *SIGNED, work=NEW)
        self.web_pr = pull_of(REPO, 420, f"{REPO}#401", *SIGNED, work=NEW)

    def issue_facts(self, repo, number):
        ref = f"{repo}#{number}"
        self.reads.append(ref)
        if ref in self.closed:
            return dict({"is_pull_request": False, "body": ""}, **self.closed[ref], repo=repo, number=int(number)), ""
        return None, "gh: Not Found (HTTP 404)"

    def close(self, task, reason="completed"):
        self.closed[ref_of(task)] = {"state": "closed", "state_reason": reason, "labels": set(task["labels"]), "parent": task["parent"]}

    def steps(self, items, runs=()):
        lead.note_eval_orders(items, CONFIG)
        return {d["ref"]: d for d in lead.decide(items, list(runs), CONFIG)}

    def why(self, items, ref, runs=()):
        step = self.steps(items, runs)[ref]
        return step["routine"], step["action"], step["why"]

    def merged_api(self):
        self.close(self.api_task)
        return [self.brief, self.app_task, self.web_task, self.eval, self.app_pr, self.web_pr]

    def test_an_eval_issue_is_reviewed_revised_and_locked_like_a_task_and_never_built(self):
        self.assertEqual(route("agent-eval", "agent-plan-ready"), ("plan-reviewer", "Plan review"))
        self.assertEqual(route("agent-eval", "agent-plan-ready", "agent-plan-changes-requested"), ("planner", "Revise the plan"))
        self.assertIsNone(route(*LOCKED))
        self.assertEqual(route("agent-plan-ready", "agent-build-ready"), ("builder", "Build"))
        approve = next(rule for rule in CONFIG["slash_commands"] if rule["command"] == "changes" and rule["on"] == "issue")
        self.assertTrue(lead.matches(set(LOCKED), approve))

    def test_the_evaluator_starts_once_every_pull_request_of_the_group_is_signed_off_and_what_it_runs_after_has_merged(self):
        items = [self.brief, self.app_task, self.web_task, self.api_task, self.eval, pull_of(APP, 1420, f"{APP}#1401", *SIGNED, work=NEW)]
        self.assertEqual(self.why(items, f"{APP}#1410"), ("Evaluate", "queued", "its eval waits: product-web#401 is in this eval and has no pull request yet"))
        self.assertEqual(self.steps(items)[f"{APP}#1410"]["held"], "Eval waits: product-web#401 is in this eval and has no pull request yet")
        items.append(pull_of(REPO, 420, f"{REPO}#401", "agent-pr-ready", "agent-pr-signed-off-claude", work=NEW))
        self.assertEqual(self.why(items, f"{APP}#1410")[2], "its eval waits: product-web#401 is in this eval, and its pull request product-web#420 isn't signed off yet")
        items[-1]["labels"] |= set(SIGNED)
        self.assertEqual(self.why(items, f"{APP}#1410")[2], "its eval waits: product-api#601 has to merge first, and has no pull request yet")
        items.append(pull_of(API, 602, f"{API}#601", *SIGNED, "agent-pr-eval-skipped", work=NEW))
        self.assertEqual(self.why(items, f"{APP}#1410")[2], "its eval waits: product-api#601 has to merge first, and its pull request product-api#602 isn't merged yet")
        self.close(self.api_task, "not_planned")
        items = [self.brief, self.app_task, self.web_task, self.eval, self.app_pr, self.web_pr]
        self.assertIn("closed as not planned, so it never will. Revise the eval with tools/eval/open.py --revise", self.why(items, f"{APP}#1410")[2])
        lead.ORDERS.update(read={}, unread={})
        self.close(self.api_task)
        steps = self.steps(items)
        self.assertEqual((steps[f"{APP}#1410"]["role"], steps[f"{APP}#1410"]["action"]), ("evaluator", "start"))
        self.assertEqual({ref for ref, step in steps.items() if step["routine"] == "Final eval"}, set(), "the builder's final eval doesn't start on them")

    def test_nothing_starts_the_evaluator_before_a_pull_request_is_signed_off_or_after_every_one_has_its_result(self):
        items = self.merged_api()
        for pull in (self.app_pr, self.web_pr):
            pull["labels"] = {"agent-pr-ready", "agent-pr-signed-off-claude"}
        self.assertNotIn(f"{APP}#1410", self.steps(items))
        for pull in (self.app_pr, self.web_pr):
            pull["labels"] = set(SIGNED) | {"agent-pr-eval-passed"}
        self.assertNotIn(f"{APP}#1410", self.steps(items))
        self.eval["labels"] = {"agent-eval", "agent-plan-ready"}
        self.web_pr["labels"].discard("agent-pr-eval-passed")
        self.assertEqual(self.steps(items)[f"{APP}#1410"]["routine"], "Plan review")

    def test_a_failed_eval_holds_the_others_until_the_pull_request_at_fault_is_signed_off_again(self):
        items = self.merged_api()
        self.app_pr["labels"] = {"agent-pr-ready", "agent-pr-changes-requested"}
        steps = self.steps(items)
        self.assertEqual(steps[f"{APP}#1410"]["why"], "its eval waits: product-app#1401 is in this eval, and its pull request product-app#1420 isn't signed off yet")
        self.assertEqual(steps[f"{APP}#1420"]["routine"], "Fix")
        self.app_pr["labels"] = set(SIGNED)
        self.assertEqual(self.steps(items)[f"{APP}#1410"]["action"], "start")

    def test_one_eval_at_a_time_across_the_evaluator_and_the_builder_s_old_final_eval(self):
        items = self.merged_api()
        old = dict(pull_of(API, 700, f"{API}#699", *SIGNED, work=f"{API}#698"))
        steps = self.steps(items + [old])
        self.assertEqual(sorted((step["routine"], step["action"]) for step in steps.values() if step["routine"] in ("Evaluate", "Final eval")),
                         [("Evaluate", "queued"), ("Final eval", "start")])
        self.assertEqual(steps[f"{APP}#1410"]["why"], "another final eval is running, and they share one staging")
        live = [ended(f"{APP}#1410", "evaluator", "Evaluate", [], lead.LIVE)]
        self.assertEqual(self.steps(items + [old], live)[f"{API}#700"]["action"], "queued")
        live = [ended(f"{API}#700", "builder", "Final eval", [], lead.LIVE)]
        self.assertEqual(self.steps(items, live)[f"{APP}#1410"]["action"], "queued")

    def test_a_pull_request_with_no_eval_issue_is_evaluated_as_today_and_one_its_brief_s_evals_left_out_is_held(self):
        old = pull_of(APP, 1200, f"{APP}#1103", *SIGNED)
        self.assertEqual(self.why([old], f"{APP}#1200"), ("Final eval", "start", "nobody is on it"))
        self.assertEqual(self.steps([old])[f"{APP}#1200"]["role"], "builder")
        left_out = pull_of(APP, 1430, f"{APP}#1402", *SIGNED, work=NEW)
        routine, action, why = self.why(self.merged_api() + [left_out], f"{APP}#1430")
        self.assertEqual((routine, action), ("Final eval", "queued"))
        self.assertEqual(why, "its final eval waits: its brief has an eval issue, and none names its task product-app#1402. "
                              "The planner adds the task to an eval with tools/eval/open.py --revise")

    def test_when_a_pull_request_of_an_eval_loses_its_result_the_others_lose_theirs_and_the_eval_runs_again(self):
        items = self.merged_api()
        self.app_pr["labels"] = {"agent-pr-ready"}
        self.web_pr["labels"] = set(SIGNED) | {"agent-pr-eval-passed"}
        approved = pull_of(REPO, 421, f"{REPO}#401", *SIGNED, "agent-pr-eval-passed", "agent-pr-approved", work=NEW)
        self.runs = [ended(f"{APP}#1410", "evaluator", "Evaluate", [], lead.LIVE)]
        self.assertEqual([line.split(":")[0] for line in lead.settle_eval_results(items + [approved], CONFIG)], [f"{REPO}#421"])
        self.assertEqual(self.acts, [], "nothing comes off while the evaluator runs")
        self.runs = []
        said = lead.settle_eval_results(items + [approved], CONFIG)
        self.assertEqual(said, [f"{REPO}#420: product-app#1420 of the same eval has no result now, so this result came off too, "
                                "and product-app#1410 runs again once every pull request of it is signed off"])
        self.assertEqual(self.acts, [("DELETE", f"repos/{REPO}/issues/420/labels/agent-pr-eval-passed", [])])
        self.assertIn("agent-pr-eval-passed", approved["labels"])
        self.app_pr["labels"] = set(SIGNED)
        approved.pop("eval_stale", None)
        self.assertEqual(self.steps(items)[f"{APP}#1410"]["action"], "start")
        self.acts.clear()
        self.app_pr["labels"].add("agent-pr-eval-passed")
        self.web_pr["labels"].add("agent-pr-eval-passed")
        self.assertEqual((lead.settle_eval_results(items, CONFIG), self.acts), ([], []))

    def test_an_approved_pull_request_whose_partner_lost_its_result_keeps_its_approval_and_is_named_once_for_the_founders(self):
        items = self.merged_api()
        self.app_pr["labels"] = {"agent-pr-ready"}
        self.web_pr["labels"] = set(SIGNED) | {"agent-pr-eval-passed", "agent-pr-approved"}
        self.runs = [ended(f"{APP}#1410", "evaluator", "Evaluate", [], lead.LIVE)]
        said = lead.settle_eval_results(items, CONFIG)
        self.assertEqual(said, [f"{REPO}#420: it is approved, and its eval no longer covers the current commit of product-app#1420, which lost its "
                                "result. The approval stays: taking it off is a founder's call. product-app#1410 runs again once every pull request "
                                "of it is signed off"])
        self.assertEqual((self.acts, self.web_pr["eval_stale"]), ([], f"{APP}#1420"))
        self.runs = []
        self.assertEqual(lead.settle_eval_results(items, CONFIG), [], "it is said once")
        self.assertEqual(self.acts, [])
        state = lead.company_state(items, [], [], CONFIG)
        self.assertIn("Approved, and its eval no longer covers the current commit of product-app#1420. The eval runs again. "
                      "The approval stays until you take it off · product-web#420", [entry["what"] for entry in state["waiting"]])
        self.assertIn("Approved, and its eval no longer covers the current commit of product-app#1420", lead.render_page(items, [], [], CONFIG))
        self.app_pr["labels"] = set(SIGNED) | {"agent-pr-eval-passed"}
        self.assertEqual(lead.settle_eval_results(items, CONFIG), [])
        self.assertNotIn("eval_stale", self.web_pr)
        self.assertEqual(lead.load_marks("stale-evals.json"), {})

    def test_runs_that_posted_a_verdict_are_progress_and_only_runs_that_left_it_as_it_was_make_the_eval_stuck(self):
        items = self.merged_api()
        def run(verdict, status=lead.DONE):
            return dict(ended(f"{APP}#1410", "evaluator", "Evaluate", sorted(LOCKED), status), verdict=verdict)
        self.eval["eval_verdict"] = "Passed on 2027-01-01, in [run 2](x)."
        posted = [run("No run yet."), run("Failed on 2027-01-01, in [run 1](x).")]
        self.assertEqual(self.steps(items, posted)[f"{APP}#1410"]["action"], "start")
        stalled = [run("Passed on 2027-01-01, in [run 2](x)."), run("Passed on 2027-01-01, in [run 2](x).")]
        step = self.steps(items, posted + stalled)[f"{APP}#1410"]
        self.assertEqual((step["action"], step["why"]), ("stuck", "2 runs in a row left the eval's verdict line as it was"))
        self.assertEqual(self.steps(items, posted + stalled[:1])[f"{APP}#1410"]["action"], "start")

    def test_a_task_two_evals_name_holds_both_and_says_so(self):
        other = eval_of(1411, [f"{REPO}#401"])
        items = self.merged_api() + [other]
        steps = self.steps(items)
        why = ("its eval waits: product-web#401 is named by two evals, product-app#1410 and product-app#1411, and a task belongs to one. "
               "Revise them with tools/eval/open.py --revise")
        self.assertEqual((steps[f"{APP}#1410"]["action"], steps[f"{APP}#1410"]["why"]), ("queued", why))
        self.assertEqual(steps[f"{APP}#1411"]["why"], why)

    def test_an_approved_pull_request_whose_eval_then_failed_is_named_for_the_founders_on_the_panel_and_the_page(self):
        items = self.merged_api()
        for pull in (self.app_pr, self.web_pr):
            pull["labels"] = set(SIGNED) | {"agent-pr-eval-passed", "agent-pr-approved"}
        self.eval["eval_verdict"] = "Failed on 2027-01-01, in [run 2](x)."
        said = lead.settle_eval_results(items, CONFIG)
        self.assertEqual(said[0], f"{APP}#1420: it is approved, and the latest run of product-app#1410 failed. The approval stays: "
                                  "a founder takes it off with /changes to send it back")
        self.assertEqual((len(said), self.acts), (2, []))
        words = "Approved, and the latest run of its eval, product-app#1410, failed. Comment /changes to send it back · product-app#1420"
        self.assertIn(words, [entry["what"] for entry in lead.company_state(items, [], [], CONFIG)["waiting"]])
        self.assertIn(lead.html.escape(words.split(" · ")[0]), lead.render_page(items, [], [], CONFIG))
        self.assertEqual(lead.settle_eval_results(items, CONFIG), [])

    def test_a_pull_request_its_brief_s_evals_left_out_gets_no_old_flow_advice(self):
        left_out = pull_of(APP, 1430, f"{APP}#1402", *SIGNED, work=NEW)
        items = self.merged_api() + [left_out]
        steps = self.steps(items)
        self.assertEqual(lead.eval_order_lines(items, list(steps.values()), CONFIG), [])

    def test_the_eval_issue_is_closed_once_every_pull_request_it_covers_has_merged(self):
        items = self.merged_api()
        self.assertEqual(lead.close_finished_evals(items, CONFIG), [])
        items = [self.brief, self.web_task, self.eval, self.web_pr]
        self.close(self.app_task)
        self.assertEqual(lead.close_finished_evals(items, CONFIG), [])
        self.close(self.web_task)
        items = [self.brief, self.eval]
        self.assertEqual(lead.close_finished_evals(items, CONFIG), [f"every pull request of {APP}#1410 has merged, so the eval is closed"])
        self.assertEqual(self.acts, [("PATCH", f"repos/{APP}/issues/1410", [("state", "closed"), ("state_reason", "completed")])])
        self.assertEqual(items, [self.brief])
        self.acts.clear()
        lead.ORDERS.update(read={}, unread={}, look={})
        for task in (self.app_task, self.web_task):
            self.close(task, "not_planned")
        self.assertEqual((lead.close_finished_evals([self.eval], CONFIG), self.acts), ([], []))

    def test_an_eval_issue_s_group_a_hand_broke_holds_its_pull_requests_and_is_listed_as_a_problem(self):
        self.eval["eval_group"] = {"unreadable": "it has a line the section doesn't allow: - Tasks before: x"}
        items = self.merged_api()
        steps = self.steps(items)
        self.assertNotIn(f"{APP}#1410", steps)
        self.assertEqual({steps[ref]["action"] for ref in (f"{APP}#1420", f"{REPO}#420")}, {"queued"})
        self.assertIn("none names its task", steps[f"{APP}#1420"]["why"])
        self.assertIn("Its group can't be read, so its pull requests wait", dict((ref_of(i), what) for i, what in lead.check_problems(items, CONFIG))[f"{APP}#1410"])

    def test_the_panel_says_where_an_eval_stands_and_its_last_verdict(self):
        self.assertEqual(lead.stage_of(self.eval, CONFIG), "Eval locked. Runs once its pull requests are signed off")
        self.eval["eval_verdict"] = "Failed on 2027-01-01, in [run 2](https://github.com/x#issuecomment-9)."
        self.assertEqual(lead.stage_of(self.eval, CONFIG), "Eval locked. Runs once its pull requests are signed off. Last run: Failed on 2027-01-01, in run 2")
        self.eval["labels"] = {"agent-eval", "agent-plan-ready"}
        self.assertTrue(lead.stage_of(self.eval, CONFIG).startswith("Eval in review"))

    def test_an_eval_issue_s_group_and_verdict_are_read_from_its_body(self):
        body = ("Brief: x\n\n## Verdict\n\n<!-- eval-verdict -->\nPassed on 2027-01-01.\n<!-- /eval-verdict -->\n\n"
                + lead.eval_order.section([f"{APP}#1401"], [], lead.eval_order.GROUP))
        fact = {"number": 1410, "state": "open", "state_reason": None, "labels": {"agent-eval"}, "body": body, "is_pull_request": False,
                "title": "", "url": "", "parent": None, "sub_issues": 0}
        before, lead.read_repo = lead.read_repo, lambda repo: {1410: dict(fact), 1411: dict(fact, number=1411, labels=set())}
        try:
            found = {i["number"]: i for i in lead.read_items([APP])}
        finally:
            lead.read_repo = before
        self.assertEqual((found[1410]["eval_group"], found[1410]["eval_verdict"]), ({"tasks": [f"{APP}#1401"], "after": []}, "Passed on 2027-01-01."))
        self.assertNotIn("eval_group", found[1411])

    def test_the_lead_says_once_when_the_last_brief_on_the_old_final_eval_stops_using_it(self):
        old_brief = dict(item(1164, "agent-brief", "agent-task-approved"), repo=APP, work=WORK)
        old_task = task_of(APP, 1103)
        new = [self.brief, self.app_task, self.eval]
        self.assertEqual(lead.old_flow_lines(new, CONFIG), [])
        self.assertEqual(lead.old_flow_lines(new + [old_brief, old_task], CONFIG), [])
        said = lead.old_flow_lines(new + [old_brief], CONFIG)
        self.assertEqual(said, [CONFIG["evals"]["old_flow_gone"]])
        self.assertEqual(lead.old_flow_lines(new, CONFIG), [])


ROUTE = next(route for route in CONFIG["timed_routes"] if route["id"] == "clear-the-next")
TRIAGE = next(route for route in CONFIG["timed_routes"] if route["id"] == "triage-captures")
QUEUED = ("agent-brief", "agent-task")


def timed_run(status=lead.DONE, minutes_ago=0, **more):
    started = lead.stamp(lead.now() - __import__("datetime").timedelta(minutes=minutes_ago))
    return dict({"ref": "@clear-the-next", "role": "product-owner", "routine": "Clear the next", "labels": [],
                 "status": status, "started_at": started}, **more)


class Changes(unittest.TestCase):
    def setUp(self):
        import os
        import sys as system
        system.path.insert(0, str(HERE.parent / "lib"))
        import github
        self.github, self.folder = github, tempfile.TemporaryDirectory()
        self.root, self.path = pathlib.Path(self.folder.name), os.environ["PATH"]
        program = self.root / "gh"
        program.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$*\" >> '{self.root}/asked'\ncat '{self.root}/reply'\n")
        program.chmod(0o755)
        os.environ["PATH"] = f"{self.root}:{self.path}"
        github.SEEN_VERSIONS.clear()

    def tearDown(self):
        import os
        os.environ["PATH"] = self.path
        self.github.SEEN_VERSIONS.clear()
        let_runs_finish()
        self.folder.cleanup()

    def reply(self, text):
        (self.root / "reply").write_text(text)
        return self.github.changed_since(REPO, "2026-12-22T16:00:00Z")

    def test_a_small_question_tells_whether_a_repo_changed(self):
        newer = 'HTTP/2.0 200 OK\r\nEtag: W/"v1"\r\nX-Other: 1\r\n\r\n[{"updated_at": "2026-12-22T16:30:00Z"}]'
        self.assertTrue(self.reply(newer))
        self.assertFalse(self.reply("HTTP/2.0 304 Not Modified\r\n\r\n"))
        self.assertFalse(self.reply('HTTP/2.0 200 OK\r\nEtag: W/"v2"\r\n\r\n[{"updated_at": "2026-12-22T15:00:00Z"}]'))
        self.assertFalse(self.reply("HTTP/2.0 200 OK\r\n\r\n[]"))
        asked = (self.root / "asked").read_text().splitlines()
        self.assertEqual(asked[0], f"api -i repos/{REPO}/issues?state=all&sort=updated&direction=desc&per_page=1")
        self.assertTrue(asked[1].endswith('-H If-None-Match: W/"v1"'))
        self.assertTrue(asked[3].endswith('-H If-None-Match: W/"v2"'))

    def test_a_request_that_fails_is_not_a_change(self):
        for text in ("", "gh: Not Found (HTTP 404)", "HTTP/2.0 502 Bad Gateway\r\n\r\n", "HTTP/2.0 200 OK\r\n\r\nnot json"):
            self.assertFalse(self.reply(text), text)

    def test_comments_are_read_once_with_who_wrote_them_and_whether_they_carry_a_reaction(self):
        def comment(number, body, reactions=None):
            return {"id": number, "body": body, "user": {"login": "a-founder"}, "issue_url": f"https://api.github.com/repos/{REPO}/issues/7",
                    "html_url": f"https://github.com/{REPO}/issues/7#issuecomment-{number}", "created_at": "2026-12-22T16:00:00Z",
                    "reactions": reactions}
        asked = []
        before, self.github.gh_pages = self.github.gh_pages, lambda doing, path: asked.append(path) or [
            comment(1, "/approve", {"+1": 0, "confused": 0, "heart": 2}), comment(2, None), comment(3, "/approve", {"+1": 1, "confused": 0})]
        try:
            found = self.github.comments_since(REPO, "2026-12-08T00:00:00Z")
        finally:
            self.github.gh_pages = before
        self.assertEqual([(c["id"], c["number"], c["by"], c["body"], c["reacted"]) for c in found],
                         [(1, 7, "a-founder", "/approve", False), (2, 7, "a-founder", "", False), (3, 7, "a-founder", "/approve", True)])
        self.assertEqual(found[0]["url"], f"https://github.com/{REPO}/issues/7#issuecomment-1")
        self.assertEqual(asked, [f"repos/{REPO}/issues/comments?since=2026-12-08T00:00:00Z&sort=created&direction=asc"])

    def test_a_mention_is_the_whole_account_name(self):
        yes = ("@hq-agent why 20 minutes?", "cc @HQ-Agent, see above", "thanks\n\n@hq-agent")
        no = ("ask @hq-agent-two", "mail me at x@example.com", "no mention", "@hq-dev-agent look", "")
        self.assertEqual([self.github.mentions_account(body, "hq-agent") for body in yes + no], [True] * 3 + [False] * 5)

    def test_a_slash_command_is_the_first_thing_in_a_comment(self):
        found = [self.github.command_in(body) for body in (
            "/approve", "  /approve\n", "/changes the title is wrong", "/retry\nthanks", "please /approve", "> /approve\nyes",
            "/usr/bin/env is missing", "/approved", "/Approve", "/", "")]
        self.assertEqual(found, ["approve", "approve", "changes", "retry", None, None, None, "approved", None, None, None])

    def test_a_change_that_github_refuses_is_reported_and_not_raised(self):
        self.assertEqual(self.reply("HTTP 200"), False)
        worked, problem = self.github.act("set labels", f"repos/{REPO}/issues/1/labels", fields=[("labels[]", "agent-task-approved")])
        self.assertEqual((worked, problem), (True, ""))
        self.assertEqual((self.root / "asked").read_text().splitlines()[-1],
                         f"api -X POST repos/{REPO}/issues/1/labels -f labels[]=agent-task-approved")
        (self.root / "gh").write_text("#!/bin/sh\necho 'gh: Resource not accessible (HTTP 403)' >&2\nexit 1\n")
        worked, problem = self.github.act("set labels", f"repos/{REPO}/issues/1/labels")
        self.assertEqual((worked, problem), (False, "could not set labels: gh: Resource not accessible (HTTP 403)"))


class Checks(unittest.TestCase):
    """How the checks on a commit are read, against a stand-in for gh that answers each address from a file."""
    PASSED = ["success", "skipped", "neutral"]
    COMMIT = "a54c672ebb2583176eefa0228c05b8cfb97f5803"

    def setUp(self):
        import os
        import sys as system
        system.path.insert(0, str(HERE.parent / "lib"))
        import github
        self.github, self.folder = github, tempfile.TemporaryDirectory()
        self.root, self.path = pathlib.Path(self.folder.name), os.environ["PATH"]
        program = self.root / "gh"
        program.write_text(f"""#!/bin/sh
printf '%s\\n' "$2" >> '{self.root}/asked'
case "$2" in
  */jobs*) name=jobs;; */actions/runs*) name=runs;; */status*) name=status;; */pulls/*) name=pull;; *) name=none;;
esac
[ -f '{self.root}'/$name ] || {{ echo "gh: Resource not accessible by personal access token (HTTP 403)" >&2; exit 1; }}
cat '{self.root}'/$name
""")
        program.chmod(0o755)
        os.environ["PATH"] = f"{self.root}:{self.path}"

    def tearDown(self):
        import os
        os.environ["PATH"] = self.path
        self.folder.cleanup()

    def given(self, runs=None, statuses=None, jobs=None):
        for name, body in (("runs", runs if runs is None else {"workflow_runs": runs}), ("status", statuses if statuses is None else {"statuses": statuses}),
                           ("jobs", jobs if jobs is None else {"jobs": jobs})):
            (self.root / name).unlink(missing_ok=True)
            if body is not None:
                (self.root / name).write_text(json.dumps(body))
        return self.github.checks_of(REPO, self.COMMIT, self.PASSED)

    @staticmethod
    def run_of(number, name, status="completed", conclusion="success", workflow=None, at="2026-12-23T09:40:21Z", event="pull_request"):
        return {"id": number, "name": name, "status": status, "conclusion": conclusion, "workflow_id": workflow or number, "event": event, "created_at": at}

    def test_the_checks_of_the_commit_that_was_signed_off_while_failing_read_as_failed_by_job(self):
        runs = [self.run_of(1, "merge-checks"), self.run_of(2, "Lint & Static Analysis"), self.run_of(3, "CI", conclusion="failure")]
        jobs = [{"name": "Orchestrator (unittest 1/6)", "status": "completed", "conclusion": "success"},
                {"name": "Orchestrator (unittest 2/6)", "status": "completed", "conclusion": "failure"},
                {"name": "Promote to cloud-stable", "status": "completed", "conclusion": "skipped"}]
        self.assertEqual(self.given(runs, [], jobs), {"failed": ["CI / Orchestrator (unittest 2/6)"], "running": [], "passed": 2})
        asked = (self.root / "asked").read_text().split()
        self.assertEqual(asked, [f"repos/{REPO}/actions/runs?head_sha={self.COMMIT}&per_page=100", f"repos/{REPO}/commits/{self.COMMIT}/status?per_page=100",
                                 f"repos/{REPO}/actions/runs/3/jobs?filter=latest&per_page=100"])

    def test_success_skipped_and_neutral_pass_and_every_other_end_fails(self):
        ends = ["success", "skipped", "neutral", "failure", "cancelled", "timed_out", "action_required", "startup_failure", "stale"]
        found = self.given([self.run_of(n, end, conclusion=end) for n, end in enumerate(ends)], [])
        self.assertEqual((found["passed"], found["failed"]), (3, sorted(ends[3:])))
        found = self.given([], [{"context": "deploy", "state": "success"}, {"context": "lint", "state": "failure"}, {"context": "scan", "state": "error"}])
        self.assertEqual(found, {"failed": ["lint", "scan"], "running": [], "passed": 1})

    def test_a_run_that_has_not_ended_and_a_pending_status_read_as_still_running(self):
        runs = [self.run_of(1, "CI", status="in_progress", conclusion=None), self.run_of(2, "Lint", status="queued", conclusion=None), self.run_of(3, "Docs")]
        self.assertEqual(self.given(runs, [{"context": "deploy", "state": "pending"}]), {"failed": [], "running": ["CI", "Lint", "deploy"], "passed": 1})

    def test_a_commit_with_no_checks_reads_as_nothing_failed_and_nothing_running(self):
        self.assertEqual(self.given([], []), {"failed": [], "running": [], "passed": 0})

    def test_only_the_latest_run_of_a_workflow_counts(self):
        runs = [self.run_of(9, "CI", workflow=7, at="2026-12-23T10:00:00Z"), self.run_of(3, "CI", conclusion="failure", workflow=7),
                self.run_of(4, "CI", conclusion="failure", workflow=7, event="push")]
        self.assertEqual(self.given(runs, []), {"failed": ["CI"], "running": [], "passed": 1})

    def test_a_failed_run_whose_jobs_cannot_be_read_is_named_by_its_workflow(self):
        self.assertEqual(self.given([self.run_of(3, "CI", conclusion="failure")], [])["failed"], ["CI"])

    def test_a_sign_in_that_may_not_read_runs_or_statuses_reads_as_unreadable_with_what_github_said(self):
        refused = "gh: Resource not accessible by personal access token (HTTP 403)"
        self.assertEqual(self.given(None, []), {"unreadable": f"reading the workflow runs: {refused}"})
        self.assertEqual(self.given([], None), {"unreadable": f"reading the commit statuses: {refused}"})
        self.assertEqual(self.github.checks_reach(REPO, None), refused)
        self.given([], [])
        self.assertEqual(self.github.checks_reach(REPO, None), "")

    def test_a_pull_request_s_latest_commit_is_read_whole_and_is_none_when_it_cannot_be(self):
        self.assertEqual(self.github.pull_head(REPO, 5), (None, "gh: Resource not accessible by personal access token (HTTP 403)"))
        (self.root / "pull").write_text(json.dumps({"head": {"sha": self.COMMIT}}))
        self.assertEqual(self.github.pull_head(REPO, 5), (self.COMMIT, ""))

    def test_the_reviewers_command_prints_the_failed_checks_and_exits_with_how_they_stand(self):
        (self.root / "pull").write_text(json.dumps({"head": {"sha": self.COMMIT}}))
        tool = [sys.executable, str(HERE.parent / "checks" / "read.py"), f"https://github.com/{REPO}/pull/5"]
        self.given([self.run_of(3, "CI", conclusion="failure"), self.run_of(4, "Lint", status="queued")], [])
        done = subprocess.run(tool, capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout), (1, f"commit {self.COMMIT}\nfailed   CI\nrunning  Lint\n0 passed, 1 failed, 1 still running\n"))
        self.given([self.run_of(4, "Lint", status="queued")], [])
        self.assertEqual(subprocess.run(tool, capture_output=True, text=True).returncode, 3)
        self.given([self.run_of(4, "Lint")], [])
        self.assertEqual(subprocess.run(tool, capture_output=True, text=True).returncode, 0)
        self.given(None, [])
        done = subprocess.run(tool, capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout.splitlines()[-1][:37]), (2, "can't read: reading the workflow runs"))
        self.assertEqual(subprocess.run(tool[:2] + ["nonsense"], capture_output=True, text=True).returncode, 2)


def thread(number, by="hq-agent", last_by=None, resolved=False, outdated=False, turn=1):
    return {"last_id": f"PRRC_{number}_{turn}", "id": f"PRRT_{number}", "resolved": resolved, "outdated": outdated, "path": "app/page.tsx", "line": 10 + number, "by": by,
            "last_by": last_by or by, "words": f"Finding {number}", "url": f"https://github.com/{REPO}/pull/5#discussion_r{number}"}


class Threads(unittest.TestCase):
    """How review threads are read and changed, against a stand-in for gh that answers GraphQL from files."""
    def setUp(self):
        import os
        import sys as system
        system.path.insert(0, str(HERE.parent / "lib"))
        import github
        self.github, self.folder = github, tempfile.TemporaryDirectory()
        self.root, self.path = pathlib.Path(self.folder.name), os.environ["PATH"]
        program = self.root / "gh"
        program.write_text(f"""#!/bin/sh
[ "$1 $2" = "api graphql" ] || exit 1
shift 3
query=$1; shift
printf '%s\\n' "$(printf '%s' "$query" | grep -o 'resolveReviewThread\\|unresolveReviewThread\\|addPullRequestReviewThreadReply\\|reviewThreads' | head -1) $*" >> '{self.root}/asked'
case "$*" in *after=*) name=page2;; *) name=page1;; esac
[ -f '{self.root}'/$name ] || {{ echo "gh: Resource not accessible by personal access token" >&2; exit 1; }}
cat '{self.root}'/$name
""")
        program.chmod(0o755)
        os.environ["PATH"] = f"{self.root}:{self.path}"

    def tearDown(self):
        import os
        os.environ["PATH"] = self.path
        self.folder.cleanup()

    @staticmethod
    def node(number, by="hq-agent", last=None, resolved=False, outdated=False, kind="User"):
        return {"id": f"PRRT_{number}", "isResolved": resolved, "isOutdated": outdated, "path": "app/page.tsx", "line": None if outdated else 10 + number,
                "opened": {"nodes": [{"author": {"login": by, "__typename": kind}, "body": f"Finding {number}:\n  the  empty state", "url": f"https://x/r{number}"}]},
                "latest": {"nodes": [{"id": f"PRRC_{number}", "author": {"login": last or by, "__typename": "User"}}]}}

    def given(self, nodes, more=None, name="page1"):
        page = {"hasNextPage": more is not None, "endCursor": "cursor-1" if more is not None else None}
        (self.root / name).write_text(json.dumps({"data": {"viewer": {"login": "hq-dev-agent"}, "repository": {"pullRequest": {
            "reviewThreads": {"pageInfo": page, "nodes": nodes}}}}}))
        if more is not None:
            self.given(more, name="page2")

    def asked(self):
        return (self.root / "asked").read_text().splitlines()

    def tool(self, *arguments):
        done = subprocess.run([sys.executable, str(HERE.parent / "threads" / "threads.py"), *arguments], capture_output=True, text=True)
        return done.returncode, done.stdout + done.stderr

    def test_each_thread_reads_with_who_opened_it_who_wrote_last_and_whether_it_is_resolved(self):
        self.given([self.node(1), self.node(2, by="a-founder", last="hq-dev-agent", resolved=True), self.node(3, by="linear", kind="Bot", outdated=True)])
        found = self.github.threads_of(REPO, 5)
        self.assertEqual(found["viewer"], "hq-dev-agent")
        self.assertEqual([(t["id"], t["by"], t["last_by"], t["resolved"], t["outdated"], t["line"], t["last_id"]) for t in found["threads"]],
                         [("PRRT_1", "hq-agent", "hq-agent", False, False, 11, "PRRC_1"),
                          ("PRRT_2", "a-founder", "hq-dev-agent", True, False, 12, "PRRC_2"), ("PRRT_3", "linear[bot]", "linear", False, True, None, "PRRC_3")])
        self.assertEqual((found["threads"][0]["words"], found["threads"][0]["url"]), ("Finding 1: the empty state", "https://x/r1"))
        self.assertEqual(self.asked(), ["reviewThreads -f owner=your-org -f name=product-web -F number=5"])

    def test_a_pull_request_with_more_than_a_hundred_threads_is_read_to_the_end(self):
        self.given([self.node(1)], more=[self.node(2)])
        self.assertEqual([t["id"] for t in self.github.threads_of(REPO, 5)["threads"]], ["PRRT_1", "PRRT_2"])
        self.assertIn("-f after=cursor-1", self.asked()[1])

    def test_threads_github_will_not_show_read_as_unreadable_with_what_it_said(self):
        refused = "gh: Resource not accessible by personal access token"
        self.assertEqual(self.github.threads_of(REPO, 5), {"unreadable": refused})
        self.assertEqual(self.github.threads_reach(REPO, None), refused)
        (self.root / "page1").write_text(json.dumps({"data": {"viewer": {"login": "x"}, "repository": {"pullRequest": None}}}))
        self.assertEqual(self.github.threads_of(REPO, 5), {"unreadable": f"{REPO} has no pull request 5 that this sign-in can read"})
        self.assertEqual(self.github.threads_reach(REPO, None), "")
        (self.root / "page1").write_text(json.dumps({"data": None, "errors": [{"message": "Could not resolve to a Repository"}]}))
        self.assertEqual(self.github.threads_of(REPO, 5), {"unreadable": "Could not resolve to a Repository"})

    def test_the_command_lists_the_threads_and_its_exit_says_whether_one_is_open(self):
        url = f"https://github.com/{REPO}/pull/5"
        self.given([self.node(1), self.node(2, by="a-founder", last="hq-agent", resolved=True), self.node(3, outdated=True)])
        code, said = self.tool("list", url)
        self.assertEqual((code, said), (1, "open               PRRT_1  by hq-agent  app/page.tsx:11\n    Finding 1: the empty state\n    https://x/r1\n"
                                           "resolved           PRRT_2  by a-founder, last reply by hq-agent  app/page.tsx:12\n    Finding 2: the empty state\n    https://x/r2\n"
                                           "open, outdated     PRRT_3  by hq-agent  app/page.tsx\n    Finding 3: the empty state\n    https://x/r3\n"
                                           "2 open, 1 resolved\n"))
        self.given([self.node(2, resolved=True)])
        self.assertEqual(self.tool("list", url), (0, "resolved           PRRT_2  by hq-agent  app/page.tsx:12\n    Finding 2: the empty state\n    https://x/r2\n0 open, 1 resolved\n"))
        self.given([])
        self.assertEqual(self.tool("list", url), (0, "0 open, 0 resolved\n"))
        (self.root / "page1").unlink()
        code, said = self.tool("list", url)
        self.assertEqual((code, said), (2, f"can't read the review threads on {REPO}#5: gh: Resource not accessible by personal access token\n"))
        for wrong in (["list"], ["list", "nonsense"], ["resolve", url], ["reply", url, "PRRT_1"], ["delete", url, "PRRT_1"]):
            self.assertEqual(self.tool(*wrong)[0], 1)

    def test_the_command_resolves_reopens_and_answers_a_thread_of_that_pull_request_only(self):
        url = f"https://github.com/{REPO}/pull/5"
        self.given([self.node(1), self.node(2, resolved=True)])
        self.assertEqual(self.tool("resolve", url, "PRRT_1"), (0, "resolved\n"))
        self.assertEqual(self.tool("reopen", url, "PRRT_2"), (0, "reopened\n"))
        self.assertEqual(self.tool("reply", url, "PRRT_1", "Fixed in abc1234: the empty state shows."), (0, "replied\n"))
        self.assertEqual([line for line in self.asked() if not line.startswith("reviewThreads")],
                         ["resolveReviewThread -f thread=PRRT_1", "unresolveReviewThread -f thread=PRRT_2",
                          "addPullRequestReviewThreadReply -f thread=PRRT_1 -f body=Fixed in abc1234: the empty state shows."])
        self.assertEqual(self.tool("resolve", url, "PRRT_2"), (0, "already resolved\n"))
        self.assertEqual(self.tool("reopen", url, "PRRT_1"), (0, "already open\n"))
        code, said = self.tool("resolve", url, "PRRT_9")
        self.assertEqual((code, said), (1, f"refused: {REPO}#5 has no review thread with the id PRRT_9. Run list to see them.\n"))
        self.assertEqual(len([line for line in self.asked() if not line.startswith("reviewThreads")]), 3)

    def test_a_thread_a_person_opened_is_not_resolved_until_this_account_has_answered_it(self):
        url = f"https://github.com/{REPO}/pull/5"
        self.given([self.node(1, by="a-founder"), self.node(2, by="a-founder", last="hq-agent"), self.node(3, by="a-founder", last="hq-dev-agent"),
                    self.node(4, by="linear", kind="Bot")])
        for number in (1, 2):
            code, said = self.tool("resolve", url, f"PRRT_{number}")
            self.assertEqual(code, 1)
            self.assertIn("refused: a-founder opened this thread, and the last word in it isn't yours. Reply first", said)
        (self.root / "page1").write_text((self.root / "page1").read_text().replace('"viewer": {"login": "hq-dev-agent"}', '"viewer": {"login": "a-founder"}'))
        self.assertEqual(self.tool("resolve", url, "PRRT_2"), (0, "resolved\n"))
        self.given([self.node(1, by="a-founder"), self.node(2, by="a-founder", last="hq-agent"), self.node(3, by="a-founder", last="hq-dev-agent"),
                    self.node(4, by="linear", kind="Bot")])
        self.assertEqual(self.tool("resolve", url, "PRRT_3"), (0, "resolved\n"))
        self.assertEqual(self.tool("resolve", url, "PRRT_4"), (0, "resolved\n"))
        self.assertEqual(self.tool("reply", url, "PRRT_1", "Done in abc1234."), (0, "replied\n"))

    def test_a_change_github_refuses_is_reported_and_exits_2(self):
        url = f"https://github.com/{REPO}/pull/5"
        self.given([self.node(1)])
        (self.root / "gh").write_text((self.root / "gh").read_text().replace("case \"$*\" in", "case \"$query\" in *mutation*) echo 'gh: Forbidden' >&2; exit 1;; esac\ncase \"$*\" in"))
        self.assertEqual(self.tool("resolve", url, "PRRT_1"), (2, "could not resolve the thread: gh: Forbidden\n"))


API = "your-org/product-api"
SHIPPED = ("agent-brief", "agent-task", "agent-task-approved")
ACCEPTED = SHIPPED + ("agent-brief-accepted",)


class Briefs(unittest.TestCase):
    """When the lead closes a brief by itself, against a stand-in for what GitHub says of the brief and its tasks when each is read directly."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.before = (lead.STATE, lead.act, lead.issue_facts, lead.sub_issues_of, lead.history_of)
        lead.STATE = pathlib.Path(self.folder.name)
        self.acts, self.refuse, self.reads, self.unreadable = [], None, [], None
        self.brief = {"state": "open", "state_reason": None, "labels": set(ACCEPTED), "sub_issues": 2, "reopened": False}
        self.tasks = [self.task(REPO, 4, [self.pull(REPO, 5, 4)]), self.task(API, 564, [self.pull(API, 565, 564)])]
        lead.act = lambda doing, path, method="POST", fields=(): (
            self.acts.append((method, path, dict(fields))) or
            ((False, f"could not {doing}: refused") if self.refuse and path.endswith(self.refuse) else (True, "")))
        lead.issue_facts = lambda repo, number: self.read("brief", lambda: dict(self.brief, repo=repo, number=int(number)))
        lead.sub_issues_of = lambda repo, number: self.read("tasks", lambda: [dict(task) for task in self.tasks])
        lead.history_of = lambda repo, number: self.read(f"history {repo}#{number}", lambda: (
            {"reopened": self.brief["reopened"], "pulls": []} if f"{repo}#{number}" == f"{REPO}#1" else
            {"reopened": False, "pulls": next(task["pulls"] for task in self.tasks if lead.ref_of(task) == f"{repo}#{number}")}))
        self.items = [dict(item(1, *ACCEPTED), sub_issues=2, sub_issues_done=2, work=f"{REPO}#1")]
        self.config = json.loads(json.dumps(CONFIG))

    def tearDown(self):
        lead.STATE, lead.act, lead.issue_facts, lead.sub_issues_of, lead.history_of = self.before
        self.folder.cleanup()

    def read(self, what, answer):
        """Stand in for one direct read of GitHub, and note it. A read a test says fails answers the way a refused one does."""
        self.reads.append(what)
        return (None, "gh: Not Found (HTTP 404)") if self.unreadable and what.startswith(self.unreadable) else (answer(), "")

    @staticmethod
    def task(repo, number, pulls, reason="completed", state="closed"):
        return {"repo": repo, "number": number, "state": state, "state_reason": reason, "labels": {"agent-plan-ready", "agent-build-ready"},
                "is_pull_request": False, "pulls": pulls}

    @staticmethod
    def pull(repo, number, closes, merged=True, is_open=False):
        return {"ref": f"{repo}#{number}", "open": is_open, "merged": merged, "closes": [f"{repo}#{closes}"]}

    def look(self):
        return lead.close_shipped_briefs(self.items, self.config)

    def closes(self):
        return [(method, path) for method, path, fields in self.acts if fields.get("state") == "closed"]

    def left_open(self, why):
        """Check that a look closes nothing, writes nothing on GitHub, and says once why the brief stays open."""
        said = self.look()
        self.assertEqual((self.acts, len(self.items)), ([], 1), said)
        self.assertEqual(said, [f"{REPO}#1: every task under it is closed, and it stays open because {why}"])
        self.assertEqual(self.look(), [])
        self.assertEqual(self.acts, [])

    def test_a_brief_already_fully_shipped_is_closed_on_the_first_look_with_one_comment_naming_each_merged_pull_request(self):
        self.assertEqual(lead.load_marks("briefs.json"), {})
        said = self.look()
        self.assertEqual(said, [f"every task under {REPO}#1 has shipped, so it is closed: {REPO}#4, {API}#564"])
        self.assertEqual(self.acts, [
            ("POST", f"repos/{REPO}/issues/1/comments", {"body": (
                "Every task under this brief has shipped, and the feature owner checked what shipped against it, so the lead's tool has closed it.\n\n"
                f"- {REPO}#4 was closed by {REPO}#5, which was merged.\n"
                f"- {API}#564 was closed by {API}#565, which was merged.\n\n"
                "The feature owner's check is in its comment above. If something is still missing, reopen this brief. "
                "It comes back as live work, and the tool won't close it again by itself.")}),
            ("PATCH", f"repos/{REPO}/issues/1", {"state": "closed", "state_reason": "completed"})])
        self.assertEqual((self.items, lead.load_marks("briefs.json")), ([], {}))
        self.assertEqual(self.look(), [])

    def test_an_eval_issue_closed_as_completed_counts_as_shipped_without_a_pull_request_of_its_own(self):
        evaluation = dict(self.task(REPO, 6, []), labels={"agent-eval", "agent-plan-ready", "agent-build-ready"})
        self.tasks.append(evaluation)
        self.brief["sub_issues"] = 3
        self.items[0].update(sub_issues=3, sub_issues_done=3)
        said = self.look()
        self.assertEqual(said, [f"every task under {REPO}#1 has shipped, so it is closed: {REPO}#4, {API}#564, {REPO}#6"])
        self.assertIn(f"- {REPO}#6, the eval, was closed once the pull requests it covers had merged.", self.acts[0][2]["body"])
        self.assertNotIn(f"history {REPO}#6", self.reads)

    def test_an_eval_issue_closed_as_not_planned_leaves_the_brief_open_for_a_person(self):
        self.tasks.append(dict(self.task(REPO, 6, [], reason="not_planned"), labels={"agent-eval", "agent-plan-ready"}))
        self.brief["sub_issues"] = 3
        self.items[0].update(sub_issues=3, sub_issues_done=3)
        self.left_open(f"its task {REPO}#6 was closed as not planned, which is not shipped")

    def test_the_comment_is_written_once_when_github_refuses_the_close_and_the_close_is_tried_again(self):
        self.refuse = "issues/1"
        self.assertEqual(self.look(), [f"could not close {REPO}#1: refused"])
        self.assertEqual(self.look(), [f"could not close {REPO}#1: refused"])
        self.refuse = None
        self.look()
        self.assertEqual([method for method, path, fields in self.acts], ["POST", "PATCH", "PATCH", "PATCH"])
        self.assertEqual(self.items, [])

    def test_only_a_brief_with_tasks_all_of_them_done_is_looked_at(self):
        for labels, total, done in ((("agent-task", "agent-task-approved"), 2, 2), (SHIPPED, 0, 0), (SHIPPED, 2, 1)):
            self.items[:] = [dict(item(1, *labels), sub_issues=total, sub_issues_done=done, work=f"{REPO}#1")]
            self.assertEqual((self.look(), self.reads, self.acts), ([], [], []), (labels, total, done))
        self.items[:] = [dict(item(1, *SHIPPED, pull_request=True), sub_issues=2, sub_issues_done=2, work=f"{REPO}#1")]
        self.assertEqual((self.look(), self.reads, self.acts), ([], [], []))
        self.items[:] = [dict(item(1, *ACCEPTED), sub_issues=2, sub_issues_done=2, work=f"{REPO}#1")]
        self.brief["labels"] = {"agent-task"}
        self.assertEqual((self.look(), self.acts), ([], []))

    def test_a_brief_whose_only_sub_issue_was_closed_before_any_plan_is_not_closed_and_nothing_is_said(self):
        """A founder puts earlier work under a new brief: an issue with no plan label that a merged pull request closed."""
        self.brief["sub_issues"], self.tasks = 1, [dict(self.task(API, 564, [self.pull(API, 565, 564)]), labels={"bug"})]
        for labels in (SHIPPED, ("agent-brief", "agent-task", "agent-task-up-next"), ("agent-brief",)):
            self.brief["labels"], self.reads[:] = set(labels), []
            self.items[:] = [dict(item(1, *labels), sub_issues=1, sub_issues_done=1, work=f"{REPO}#1")]
            self.assertEqual((self.look(), self.acts, len(self.items), "tasks" in self.reads), ([], [], 1, True), labels)
            self.reads[:] = []
            self.assertEqual((self.look(), self.reads), ([], []), labels)
        self.items[:] = [dict(item(1, *ACCEPTED), sub_issues=1, sub_issues_done=1, work=f"{REPO}#1", planned=False)]
        lead.save_marks("briefs.json", {})
        self.assertEqual((self.look(), self.reads, self.acts), ([], [], []))
        self.tasks[0]["labels"] = {"agent-plan-ready", "agent-build-ready"}
        self.items[0]["planned"] = True
        self.assertEqual(self.look(), [f"every task under {REPO}#1 has shipped, so it is closed: {API}#564"])

    def test_an_issue_the_planner_left_out_and_a_person_closed_leaves_the_brief_open_for_a_person(self):
        self.tasks[1].update(labels=set(), pulls=[])
        self.left_open(f"no merged pull request says it closes its task {API}#564, so that task was closed by hand")

    def test_a_task_closed_as_not_planned_leaves_the_brief_open_for_a_person(self):
        self.tasks[1]["state_reason"] = "not_planned"
        self.left_open(f"its task {API}#564 was closed as not planned, which is not shipped")

    def test_a_task_closed_by_hand_with_no_merged_pull_request_leaves_the_brief_open(self):
        self.tasks[0]["pulls"] = [self.pull(REPO, 5, 4, merged=False), self.pull(REPO, 6, 99)]
        self.left_open(f"no merged pull request says it closes its task {REPO}#4, so that task was closed by hand")

    def test_an_open_pull_request_of_the_work_holds_the_brief_and_it_closes_once_that_is_merged(self):
        self.items.append(dict(item(7, "agent-pr-ready", pull_request=True), work=f"{REPO}#1"))
        self.assertEqual((self.look(), self.reads, self.acts), ([], [], []))
        del self.items[1]
        self.tasks[0]["pulls"].append(self.pull(REPO, 7, 4, merged=False, is_open=True))
        self.assertEqual(self.look(), [f"{REPO}#1: every task under it is closed, and it stays open because {REPO}#7, which closes its task {REPO}#4, is still open"])
        self.assertEqual(self.acts, [])
        self.tasks[0]["pulls"][1].update(open=False, merged=True)
        self.look()
        self.assertEqual(self.closes(), [("PATCH", f"repos/{REPO}/issues/1")])
        self.assertIn(f"- {REPO}#4 was closed by {REPO}#5 and {REPO}#7, which were merged.", self.acts[0][2]["body"])

    def test_a_live_run_on_the_work_holds_the_brief(self):
        live = dict(ended(f"{REPO}#4", "builder", "Final eval", [], lead.LIVE), id="r1", work=f"{REPO}#1", pid=__import__("os").getpid(), folder=self.folder.name)
        lead.save_runs([live])
        self.assertEqual((self.look(), self.reads, self.acts), ([], [], []))
        lead.save_runs([dict(live, status=lead.DONE, exit=0)])
        self.look()
        self.assertEqual(self.closes(), [("PATCH", f"repos/{REPO}/issues/1")])

    def test_a_brief_whose_planner_run_ended_badly_stays_open_because_a_task_may_never_have_been_opened(self):
        plan = dict(ended(f"{REPO}#1", "planner", "Plan", [], lead.DIED), id="r1", work=f"{REPO}#1", folder=self.folder.name)
        lead.save_runs([plan])
        self.left_open("the planner's run that opened its tasks ended badly, so a task may be missing")
        self.assertEqual(self.reads, [])
        lead.save_runs([dict(plan, status=lead.DONE, exit=0, trouble="the agent ended with an error")])
        self.assertEqual((self.look(), self.acts), ([], []))
        lead.save_runs([plan, dict(plan, id="r2", status=lead.DONE, exit=0)])
        self.look()
        self.assertEqual(self.closes(), [("PATCH", f"repos/{REPO}/issues/1")])

    def test_a_question_for_a_founder_holds_the_brief(self):
        self.brief["labels"] = set(ACCEPTED) | {"agent-needs-human-input"}
        self.left_open("it carries agent-needs-human-input, so it waits for a founder")
        self.brief["labels"] = set(ACCEPTED)
        self.items[0]["asked"] = f"{REPO}#1"
        self.items[0]["labels"].add("agent-needs-human-input")
        self.assertEqual((self.look(), self.acts), ([], []))

    def test_a_brief_a_person_reopened_is_never_closed_again_by_the_tool(self):
        self.look()
        self.assertEqual(len(self.closes()), 1)
        self.acts.clear()
        self.items[:] = [dict(item(1, *ACCEPTED), sub_issues=2, sub_issues_done=2, work=f"{REPO}#1")]
        self.brief["reopened"] = True
        self.left_open("it was closed before and a person reopened it, so a person closes it")
        (lead.STATE / "briefs.json").unlink()
        self.assertEqual((len(self.look()), self.acts), (1, []))

    def test_a_list_that_came_back_short_or_a_read_that_fails_closes_nothing(self):
        self.brief["sub_issues"] = 3
        self.left_open("GitHub listed 2 of its 3 tasks")
        self.brief["sub_issues"] = 2
        self.tasks[1].update(state="open", state_reason=None)
        self.assertEqual(self.look(), [f"{REPO}#1: every task under it is closed, and it stays open because its task {API}#564 is open"])
        self.tasks[1].update(state="closed", state_reason="completed")
        self.brief["state"] = "closed"
        self.assertEqual((self.look(), self.acts), ([], []))
        self.brief["state"] = "open"
        for what in ("brief", "tasks", f"history {REPO}#1", f"history {API}#564"):
            self.unreadable = what
            said = self.look()
            self.assertEqual((len(said), self.acts), (1, []), what)
            self.assertIn("can't be read. GitHub said: gh: Not Found (HTTP 404)", said[0])
        self.unreadable = None
        self.look()
        self.assertEqual(self.closes(), [("PATCH", f"repos/{REPO}/issues/1")])

    def test_a_brief_left_open_for_a_lasting_reason_is_read_again_only_when_it_changes_or_after_a_while(self):
        self.tasks[1]["state_reason"] = "not_planned"
        self.assertEqual(len(self.look()), 1)
        count = len(self.reads)
        self.look()
        self.assertEqual(len(self.reads), count)
        self.tasks[1]["state_reason"] = "completed"
        marks = lead.load_marks("briefs.json")
        old = lead.stamp(lead.now() - __import__("datetime").timedelta(minutes=61))
        lead.save_marks("briefs.json", {ref: dict(mark, read_at=old) for ref, mark in marks.items()})
        self.look()
        self.assertEqual(self.closes(), [("PATCH", f"repos/{REPO}/issues/1")])

    def test_a_shipped_brief_waits_for_the_feature_owner_s_check_and_closes_once_it_is_accepted(self):
        self.brief["labels"] = set(SHIPPED)
        self.items[:] = [dict(item(1, *SHIPPED), sub_issues=2, sub_issues_done=2, work=f"{REPO}#1")]
        said = self.look()
        self.assertEqual((said, self.acts), ([f"{REPO}#1: every task under it has shipped, so the feature owner checks what shipped "
                                              "against it before it is closed"], []))
        self.assertEqual(lead.route_for(self.items[0], self.config)["routine"], "Accept")
        self.assertEqual(lead.stage_of(self.items[0], self.config), "Every task has shipped. The feature owner checks it against the brief")
        reads = len(self.reads)
        again = [dict(item(1, *SHIPPED), sub_issues=2, sub_issues_done=2, work=f"{REPO}#1")]
        lead.note_shipped(again, self.config)
        self.assertEqual((lead.route_for(again[0], self.config) or {}).get("role"), "feature-owner")
        self.assertEqual((lead.close_shipped_briefs(again, self.config), len(self.reads), again[0].get("shipped")), ([], reads, True))
        asked = [dict(item(1, *SHIPPED, "agent-needs-human-input"), sub_issues=2, sub_issues_done=2, work=f"{REPO}#1")]
        lead.note_shipped(asked, self.config)
        self.assertIsNone(lead.route_for(asked[0], self.config))
        self.brief["labels"] = set(ACCEPTED)
        self.items[:] = [dict(item(1, *ACCEPTED), sub_issues=2, sub_issues_done=2, work=f"{REPO}#1")]
        lead.note_shipped(self.items, self.config)
        self.assertIsNone(lead.route_for(self.items[0], self.config))
        self.look()
        self.assertEqual(self.closes(), [("PATCH", f"repos/{REPO}/issues/1")])

    def test_without_accepted_by_in_the_rule_a_shipped_brief_closes_as_before(self):
        del self.config["when_every_task_has_shipped"]["accepted_by"]
        self.brief["labels"] = set(SHIPPED)
        self.items[:] = [dict(item(1, *SHIPPED), sub_issues=2, sub_issues_done=2, work=f"{REPO}#1")]
        self.look()
        self.assertEqual(self.closes(), [("PATCH", f"repos/{REPO}/issues/1")])

    def test_a_brief_that_stays_open_for_a_person_is_listed_for_the_founders_with_why(self):
        def listed():
            return [entry["what"] for entry in lead.company_state(self.items, [], [], self.config)["waiting"]]
        self.tasks[1]["state_reason"] = "not_planned"
        self.look()
        why = f"its task {API}#564 was closed as not planned, which is not shipped"
        self.assertEqual(self.items[0]["stays_open"], why)
        self.assertEqual(listed(), [f"Every task under it is closed, and it stays open because {why}. Close it on GitHub once you are "
                                    "satisfied, or put right what holds it · product-web#1"])
        self.look()
        self.assertEqual(self.items[0]["stays_open"], why)
        self.assertIn(why, lead.render_page(self.items, [], [], self.config))
        self.tasks[1]["state_reason"] = "completed"
        self.brief["labels"] = set(ACCEPTED) | {"agent-needs-human-input"}
        self.items[0]["labels"].add("agent-needs-human-input")
        self.look()
        self.assertNotIn("stays_open", self.items[0])

    def test_an_issue_the_planner_left_out_lists_the_brief_for_the_founders(self):
        self.items[0].update(sub_issues=3, sub_issues_done=2, left_out=[f"{API}#9"])
        self.look()
        self.assertIn(f"{API}#9 under it is open and was never planned", self.items[0]["stays_open"])

    def test_a_shipped_brief_that_was_never_approved_for_planning_is_still_checked(self):
        brief = dict(item(1, "agent-brief"), sub_issues=2, sub_issues_done=2, work=f"{REPO}#1", shipped=True)
        self.assertEqual(lead.route_for(brief, self.config)["routine"], "Accept")

    def test_the_setting_in_routes_json_switches_it_off(self):
        self.assertEqual(CONFIG["when_every_task_has_shipped"]["of"], "agent-brief")
        del self.config["when_every_task_has_shipped"]
        self.assertEqual((self.look(), self.reads, self.acts, len(self.items)), ([], [], [], 1))


class Plans(unittest.TestCase):
    """Whether a brief counts as planned, against a stand-in for the issues GitHub lists under it."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.reads, self.under, self.acts = [], [], []
        for name in ("sub_issues_of", "act", "STATE"):
            self.addCleanup(setattr, lead, name, getattr(lead, name))
        self.addCleanup(self.folder.cleanup)
        lead.STATE = pathlib.Path(self.folder.name)
        lead.sub_issues_of = lambda repo, number: self.reads.append(f"{repo}#{number}") or (
            self.under if isinstance(self.under, tuple) else ([dict(issue) for issue in self.under], ""))
        lead.act = lambda doing, path, method="POST", fields=(): self.acts.append((method, path)) or (True, "")

    @staticmethod
    def sub(number, *labels, state="open", repo=REPO):
        return {"repo": repo, "number": number, "state": state, "labels": set(labels), "is_pull_request": False}

    @staticmethod
    def brief(total=2, done=0, labels=SHIPPED):
        return dict(item(1, *labels), sub_issues=total, sub_issues_done=done, work=f"{REPO}#1")

    def planner(self, brief, *others, runs=()):
        """Take one look at a brief, and return what the tool decides for it and whether the planner is in its loop."""
        items = [brief, *others]
        lead.note_plans(items, CONFIG)
        step = next((d for d in lead.decide(items, list(runs), CONFIG) if d["ref"] == f"{REPO}#1"), None)
        return (step and (step["routine"], step["action"])), lead.in_the_loop("planner", f"{REPO}#1", items, CONFIG)

    def test_issues_under_a_brief_do_not_make_it_planned_and_one_task_among_them_does_open_or_closed(self):
        self.under = [self.sub(2), self.sub(273, "enhancement", repo=API)]
        self.assertEqual(self.planner(self.brief()), (("Plan", "start"), True))
        for label in ("agent-plan-ready", "agent-plan-changes-requested", "agent-build-ready"):
            for state in ("open", "closed"):
                self.under = [self.sub(2), self.sub(273, label, state=state, repo=API)]
                self.assertEqual(self.planner(self.brief()), (None, False), (label, state))
        task_stages = {label for label, _ in CONFIG["stages"]["task"]} - {"agent-rejection-proposed", "agent-needs-human-input"}
        self.assertEqual(set(CONFIG["planned_when_a_task_has"]), task_stages)

    def test_a_brief_whose_planner_has_not_said_every_task_is_open_is_planned_again_and_never_closed(self):
        task = dict(item(2, "agent-plan-ready"), parent=f"{REPO}#1", work=f"{REPO}#1")
        self.assertEqual(self.planner(self.brief(), task), (None, True))
        still = self.brief(labels=SHIPPED + ("agent-planning",))
        self.assertEqual((self.planner(still, task), self.reads), ((("Plan", "start"), True), []))
        self.assertEqual(still["planned"], False)
        runs = [dict(ended(f"{REPO}#1", "planner", "Plan", sorted(still["labels"])), id=f"r{n}") for n in (1, 2)]
        self.assertEqual(self.planner(self.brief(labels=SHIPPED + ("agent-planning",)), task, runs=runs)[0], ("Plan", "stuck"))
        shipped = dict(self.brief(total=1, done=1, labels=ACCEPTED + ("agent-planning",)), planned=None)
        self.assertEqual((lead.close_shipped_briefs([shipped], CONFIG), self.acts), ([], []))

    def test_the_issues_under_a_brief_are_read_only_when_the_planner_could_otherwise_start(self):
        self.under = [self.sub(2), self.sub(3)]
        for brief in (self.brief(total=0), self.brief(labels=("agent-brief", "agent-task", "agent-task-up-next")),
                      dict(self.brief(), is_pull_request=True), dict(self.brief(), repo="linear/AGT")):
            lead.note_plans([brief], CONFIG)
            self.assertEqual((self.reads, "planned" in brief), ([], False), brief)
        task = dict(item(2, "agent-plan-ready"), parent=f"{REPO}#1", work=f"{REPO}#1")
        self.assertEqual((self.planner(self.brief(), task, dict(item(3), parent=f"{REPO}#1")), self.reads), ((None, True), []))
        brief = self.brief()
        self.assertEqual((self.planner(brief, dict(item(2), parent=f"{REPO}#1"), dict(item(3), parent=f"{REPO}#1")), self.reads),
                         ((("Plan", "start"), True), [f"{REPO}#1"]))
        lead.note_plans([brief], CONFIG, again=True)
        self.under = [self.sub(2, "agent-plan-ready", state="closed"), self.sub(3)]
        lead.note_plans([brief], CONFIG, again=True)
        self.assertEqual((brief["planned"], len(self.reads)), (True, 3))
        lead.note_plans([brief], CONFIG, again=True)
        self.assertEqual(len(self.reads), 3)

    def test_a_read_that_fails_or_comes_back_short_starts_no_planner_and_is_listed_as_a_problem(self):
        for under, said in (((None, "gh: Bad Gateway (HTTP 502)"), "gh: Bad Gateway (HTTP 502)"),
                            ([self.sub(2)], "it listed 1 of the 2 issues under it"), ([], "it listed 0 of the 2 issues under it")):
            self.under, brief = under, self.brief()
            self.assertEqual(self.planner(brief), (None, False), said)
            self.assertEqual((brief["planned"], brief["plans_unread"]), (None, said))
            problems = lead.check_problems([brief], CONFIG)
            self.assertEqual(len(problems), 1)
            self.assertIn(f"The issues under it can't be read, so the planner isn't started on it. GitHub said: {said}.", problems[0][1])
            self.under = [self.sub(2), self.sub(3)]
            self.assertEqual(self.planner(brief), (("Plan", "start"), True))
            self.assertEqual(("plans_unread" in brief, lead.check_problems([brief], CONFIG)), (False, []))
        self.assertIsNone(lead.route_for(self.brief(), CONFIG))

    def test_a_read_that_lists_more_issues_than_the_older_list_counted_is_newer_and_is_believed(self):
        self.under, brief = [self.sub(2), self.sub(3), self.sub(4)], self.brief()
        self.assertEqual(self.planner(brief), (("Plan", "start"), True))
        self.under, brief = [self.sub(2), self.sub(3), self.sub(4, "agent-plan-ready")], self.brief()
        self.assertEqual((self.planner(brief), brief["planned"], "plans_unread" in brief, lead.check_problems([brief], CONFIG)),
                         ((None, False), True, False, []))

    def test_no_order_of_looks_starts_a_second_planner_and_a_planner_that_changes_nothing_is_stuck_after_two_tries(self):
        labels = sorted(SHIPPED)
        live, done = ended(f"{REPO}#1", "planner", "Plan", labels, lead.LIVE), ended(f"{REPO}#1", "planner", "Plan", labels)
        self.under = [self.sub(2), self.sub(3)]
        self.assertEqual(self.planner(self.brief(), runs=[live])[0], ("Plan", "running"))
        self.assertEqual(self.planner(self.brief(), runs=[done])[0], ("Plan", "start"))
        self.assertEqual(self.planner(self.brief(), runs=[done, done])[0], ("Plan", "stuck"))
        self.assertEqual(self.planner(self.brief(total=0), runs=[done, done])[0], ("Plan", "stuck"))
        self.under = [self.sub(2, "agent-plan-ready"), self.sub(3)]
        for runs in ([live], [done], [done, done], [dict(done, status=lead.DIED)], []):
            self.assertEqual(self.planner(self.brief(), runs=runs), (None, False), runs)
        self.under = (None, "gh: Bad Gateway (HTTP 502)")
        self.assertEqual(self.planner(self.brief(), runs=[done]), (None, False))

    def test_an_issue_the_planner_left_out_keeps_the_brief_open_and_the_tool_says_why_once(self):
        self.under = [self.sub(2, "agent-plan-ready", "agent-build-ready", state="closed"), self.sub(32, repo="your-org/agent-hq")]
        brief = self.brief(done=1)
        self.assertEqual(self.planner(brief), (None, False))
        said = lead.close_shipped_briefs([brief], CONFIG)
        self.assertEqual(said, [f"{REPO}#1: every task under it is closed, and it stays open because your-org/agent-hq#32 under it is open "
                                "and was never planned, so a person decides what becomes of it"])
        self.assertEqual((lead.close_shipped_briefs([brief], CONFIG), self.acts), ([], []))
        self.under = (None, "gh: Bad Gateway (HTTP 502)")
        self.assertEqual((self.planner(brief), lead.close_shipped_briefs([brief], CONFIG)), ((None, False), []))
        self.under = [self.sub(32, repo="your-org/agent-hq"), self.sub(2, "agent-plan-ready", "agent-build-ready", state="closed")]
        self.assertEqual((self.planner(brief), lead.close_shipped_briefs([brief], CONFIG), self.acts), ((None, False), [], []))

    def test_what_was_left_out_is_named_in_one_order_and_only_once_nothing_of_the_work_is_still_going(self):
        self.under = [self.sub(9), self.sub(2, "agent-build-ready", state="closed"), self.sub(3)]
        brief, said = self.brief(total=3, done=1), f"{REPO}#3 and {REPO}#9 under it are open and were never planned, so a person decides what becomes of them"
        pull = dict(item(7, "agent-pr-ready", pull_request=True), work=f"{REPO}#1")
        live = dict(ended(f"{REPO}#3", "builder", "Build", [], lead.LIVE), work=f"{REPO}#1", id="live", folder="/nowhere", pid=__import__("os").getpid())
        self.assertEqual(self.planner(brief, pull), (None, False))
        self.assertEqual(lead.close_shipped_briefs([brief, pull], CONFIG), [])
        self.assertEqual(lead.close_shipped_briefs([dict(brief, asked=f"{REPO}#1")], CONFIG), [])
        lead.save_runs([live])
        self.assertEqual(lead.close_shipped_briefs([brief], CONFIG), [])
        lead.save_runs([])
        self.assertEqual(lead.close_shipped_briefs([brief], CONFIG), [f"{REPO}#1: every task under it is closed, and it stays open because {said}"])
        self.under.reverse()
        self.assertEqual((self.planner(brief), lead.close_shipped_briefs([brief], CONFIG)), ((None, False), []))
        self.assertEqual(lead.close_shipped_briefs([brief, pull], CONFIG), [])
        self.assertEqual((lead.close_shipped_briefs([brief], CONFIG), self.acts), ([], []))

    def test_a_brief_being_built_is_not_said_to_have_anything_left_out(self):
        self.under = [self.sub(2, "agent-plan-ready", "agent-build-ready"), self.sub(3)]
        building = self.brief()
        self.assertEqual(self.planner(building), (None, False))
        self.assertEqual((lead.close_shipped_briefs([building], CONFIG), self.acts, building.get("left_out")), ([], [], None))


class BriefReads(unittest.TestCase):
    """How a brief, its tasks and their histories are read by themselves, against a stand-in for gh that answers each address from a file."""

    def setUp(self):
        import os
        import sys as system
        system.path.insert(0, str(HERE.parent / "lib"))
        import github
        self.github, self.folder = github, tempfile.TemporaryDirectory()
        self.root, self.path = pathlib.Path(self.folder.name), os.environ["PATH"]
        program = self.root / "gh"
        program.write_text(f"""#!/bin/sh
printf '%s\\n' "$2" >> '{self.root}/asked'
case "$2" in
  */timeline*page=1) name=timeline;; */timeline*) name=timeline-more;; */sub_issues*) name=sub_issues;; */issues/*) name=issue;; *) name=none;;
esac
[ -f '{self.root}'/$name ] || {{ echo "gh: Not Found (HTTP 404)" >&2; exit 1; }}
cat '{self.root}'/$name
""")
        program.chmod(0o755)
        os.environ["PATH"] = f"{self.root}:{self.path}"

    def tearDown(self):
        import os
        os.environ["PATH"] = self.path
        self.folder.cleanup()

    def given(self, name, body):
        (self.root / name).write_text(json.dumps(body))

    @staticmethod
    def issue(repo, number, state="closed", reason="completed", total=0, done=0):
        return {"number": number, "state": state, "state_reason": reason, "labels": [{"name": "agent-plan-ready"}], "body": "",
                "title": "T", "html_url": "", "url": f"https://api.github.com/repos/{repo}/issues/{number}",
                "sub_issues_summary": {"total": total, "completed": done, "percent_completed": 0}}

    @staticmethod
    def mention(repo, number, body, merged=None, state="closed", pull_request=True):
        source = {"number": number, "state": state, "body": body, "repository": {"full_name": repo}}
        if pull_request:
            source["pull_request"] = {"merged_at": merged}
        return {"event": "cross-referenced", "source": {"type": "issue", "issue": source}}

    def test_a_brief_reads_with_how_many_tasks_it_has_and_how_many_are_done(self):
        self.given("issue", self.issue(REPO, 1, state="open", reason=None, total=2, done=1))
        found, said = self.github.issue_facts(REPO, 1)
        self.assertEqual((found["repo"], found["state"], found["sub_issues"], found["sub_issues_done"], said), (REPO, "open", 2, 1, ""))
        (self.root / "issue").unlink()
        self.assertEqual(self.github.issue_facts(REPO, 1), (None, "gh: Not Found (HTTP 404)"))

    def test_the_tasks_under_a_brief_read_with_the_repo_each_is_in_and_how_each_was_closed(self):
        self.given("sub_issues", [self.issue(REPO, 4), self.issue(API, 564, reason="not_planned")])
        found, said = self.github.sub_issues_of(REPO, 1)
        self.assertEqual([(task["repo"], task["number"], task["state"], task["state_reason"]) for task in found],
                         [(REPO, 4, "closed", "completed"), (API, 564, "closed", "not_planned")])
        self.assertIn(f"repos/{REPO}/issues/1/sub_issues?per_page=100&page=1", (self.root / "asked").read_text())
        (self.root / "sub_issues").unlink()
        self.assertEqual(self.github.sub_issues_of(REPO, 1), (None, "gh: Not Found (HTTP 404)"))

    def test_a_task_s_history_names_the_pull_requests_that_say_they_close_it_in_any_repo_and_whether_each_was_merged(self):
        self.given("timeline", [{"event": "labeled"}, self.mention(REPO, 5, "Closes #4", merged="2026-12-27T16:38:45Z"),
                                self.mention(API, 565, f"Fixes {REPO}#4\n\nIt also closed the gap.", state="open"),
                                self.mention(REPO, 6, "See #4"), self.mention(REPO, 3, "Closes #4", pull_request=False), {"event": "closed"}])
        found, said = self.github.history_of(REPO, 4)
        self.assertEqual((found, said), ({"reopened": False, "pulls": [
            {"ref": f"{REPO}#5", "open": False, "merged": True, "closes": [f"{REPO}#4"]},
            {"ref": f"{API}#565", "open": True, "merged": False, "closes": [f"{REPO}#4"]},
            {"ref": f"{REPO}#6", "open": False, "merged": False, "closes": []}]}, ""))

    def test_a_history_longer_than_one_page_is_read_to_the_end_and_one_that_stops_short_is_unreadable(self):
        self.given("timeline", [{"event": "labeled"}] * 100)
        self.given("timeline-more", [{"event": "closed"}, {"event": "reopened"}])
        self.assertEqual(self.github.history_of(REPO, 1), ({"reopened": True, "pulls": []}, ""))
        (self.root / "timeline-more").unlink()
        self.assertEqual(self.github.history_of(REPO, 1), (None, "gh: Not Found (HTTP 404)"))


def said(number, issue, body, by="a-founder", reacted=False):
    return {"id": number, "number": issue, "by": by, "at": "2026-12-22T16:00:00Z", "body": body, "reacted": reacted,
            "url": f"https://github.com/{REPO}/issues/{issue}#issuecomment-{number}"}


def ask(number, issue=1, mention="hq-agent"):
    return {"id": number, "number": issue, "by": "a-founder", "at": "2026-12-22T16:00:00Z", "mention": mention,
            "url": f"https://github.com/{REPO}/issues/{issue}#issuecomment-{number}"}


def answer(asks, status=lead.DONE, exit=0, issue=1):
    return dict(ended(f"{REPO}#{issue}", "feature-owner", "Answer a question", ["agent-brief"], status), asks=asks, exit=exit)


class Asks(unittest.TestCase):
    def steps(self, items, runs=()):
        return {d["ref"]: d for d in lead.decide(items, list(runs), CONFIG)}

    def test_a_mention_on_a_brief_starts_the_feature_owner_ahead_of_the_label_s_step(self):
        step = self.steps([dict(item(1, "agent-brief"), asks=[ask(11)])])[f"{REPO}#1"]
        self.assertEqual((step["role"], step["routine"], step["action"], step["why"]),
                         ("feature-owner", "Answer a question", "start", "it is mentioned in a comment"))
        self.assertEqual((step["asks"], step["ask_urls"]), ([11], [f"https://github.com/{REPO}/issues/1#issuecomment-11"]))

    def test_a_mention_reaches_the_role_that_owns_what_it_is_written_on(self):
        later = dict(item(1, "agent-brief", "agent-task", "agent-task-approved"), asks=[ask(11)], sub_issues=1)
        self.assertEqual(self.steps([later])[f"{REPO}#1"]["role"], "feature-owner")
        for account in ("hq-agent", "hq-dev-agent"):
            task = dict(item(4, "agent-plan-ready", "agent-build-ready"), asks=[ask(14, issue=4, mention=account)])
            step = self.steps([task])[f"{REPO}#4"]
            self.assertEqual((step["role"], step["routine"]), ("planner", "Answer a question"), account)
        for account, role in (("hq-dev-agent", "builder"), ("hq-agent", "build-reviewer")):
            pull = dict(item(5, "agent-pr-ready", "agent-pr-signed-off", pull_request=True), asks=[ask(15, issue=5, mention=account)])
            step = self.steps([pull])[f"{REPO}#5"]
            self.assertEqual((step["role"], step["routine"], step["action"]), (role, "Answer a question", "start"), account)
        unlabelled = dict(item(6, pull_request=True), asks=[ask(16, issue=6, mention="hq-dev-agent")])
        self.assertEqual(self.steps([unlabelled]), {})
        other = dict(item(2, "agent-task"), asks=[ask(12, issue=2)])
        self.assertEqual(self.steps([other]), {})
        wrong_account = dict(item(1, "agent-brief"), asks=[ask(13, mention="hq-dev-agent")])
        self.assertEqual(self.steps([wrong_account])[f"{REPO}#1"]["role"], "product-owner")

    def test_an_answered_mention_gives_the_task_back_to_its_label(self):
        asked = dict(item(1, "agent-brief"), asks=[ask(11)])
        step = self.steps([asked], [answer([11])])[f"{REPO}#1"]
        self.assertEqual((step["role"], step["action"]), ("product-owner", "start"))
        newer = dict(item(1, "agent-brief"), asks=[ask(11), ask(12)])
        step = self.steps([newer], [answer([11])])[f"{REPO}#1"]
        self.assertEqual((step["role"], step["asks"]), ("feature-owner", [12]))

    def test_two_runs_that_do_not_answer_leave_it_stuck(self):
        asked = dict(item(1, "agent-brief"), asks=[ask(11)])
        self.assertEqual(self.steps([asked], [answer([11], exit=1)])[f"{REPO}#1"]["action"], "start")
        step = self.steps([asked], [answer([11], exit=1), answer([11], status=lead.DIED)])[f"{REPO}#1"]
        self.assertEqual((step["action"], step["why"]), ("stuck", "2 runs in a row did not answer the comment"))

    def test_a_live_run_on_the_task_makes_the_answer_wait(self):
        asked = dict(item(1, "agent-brief"), asks=[ask(11)])
        live = ended(f"{REPO}#1", "product-owner", "Review a brief", ["agent-brief"], lead.LIVE)
        self.assertEqual(self.steps([asked], [live])[f"{REPO}#1"]["action"], "running")

    def test_an_agent_s_own_comment_and_a_bot_s_are_not_asks(self):
        comments = {REPO: [said(1, 1, "@hq-agent why?"), said(2, 1, "@hq-agent see above", by="hq-agent"),
                           said(3, 1, "@hq-agent done", by="hq-dev-agent"), said(4, 1, "@hq-agent", by="linear[bot]"),
                           said(5, 4, "hey @hq-agent", by="someone-else"), said(6, 1, "no mention here")]}
        asks = lead.asks_in(comments, CONFIG)
        self.assertEqual({ref: [a["id"] for a in listed] for ref, listed in asks.items()}, {f"{REPO}#1": [1], f"{REPO}#4": [5]})
        self.assertEqual(asks[f"{REPO}#1"][0], dict(ask(1), by="a-founder"))
        self.assertEqual(lead.asks_in(comments, dict(CONFIG, mention_routes=[])), {})

    def test_comments_are_read_only_when_something_uses_them(self):
        asked = []
        before, lead.comments_since = lead.comments_since, lambda repo, since: asked.append(repo) or []
        try:
            self.assertEqual(lead.read_comments([REPO], CONFIG), {REPO: []})
            self.assertEqual(lead.read_comments([REPO], dict(CONFIG, mention_routes=[], slash_commands=[])), {})
        finally:
            lead.comments_since = before
        self.assertEqual(asked, [REPO])


def capture(team, number, *labels, github=None, why=""):
    labels = labels or ("agent-intake",)
    return {"repo": f"linear/{team}", "number": number, "labels": set(labels), "is_pull_request": False, "has_open_pull_request": False,
            "title": f"Capture {number}", "url": f"https://linear.app/x/issue/{team}-{number}", "work": f"linear/{team}#{number}", "sub_issues": 0,
            "linear": {"id": f"id-{team}-{number}", "labels": {name: f"label-{name}" for name in labels}}, "github": github, "why": why}


class Intake(unittest.TestCase):
    def test_tagged_captures_start_the_product_owner_s_triage_and_a_card_starts_a_feature_owner(self):
        items = [capture("CAP", 12), capture("CAP", 40), capture("AGT", 31, "agent-shape"), item(1, "agent-brief")]
        steps = {d["ref"]: (d["role"], d["routine"], d["action"]) for d in lead.decide(items, [], CONFIG)}
        self.assertEqual(steps["@triage-captures"], ("product-owner", "Triage captures", "start"))
        self.assertEqual(steps["linear/AGT#31"], ("feature-owner", "Shape a brief", "start"))
        self.assertNotIn("linear/CAP#12", steps)
        self.assertEqual(lead.situation(TRIAGE, items), [["linear/CAP#12", "linear/CAP#40"]])
        self.assertIsNone(lead.timed_step(TRIAGE, [item(1, "agent-brief")], [], CONFIG))

    def test_triage_runs_again_only_when_the_tagged_captures_change(self):
        seen = [capture("CAP", 12)]
        done = dict(timed_run(minutes_ago=30, settled=lead.situation(TRIAGE, seen)), ref="@triage-captures", routine="Triage captures")
        self.assertIsNone(lead.timed_step(TRIAGE, seen, [done], CONFIG))
        self.assertEqual(lead.timed_step(TRIAGE, seen + [capture("CAP", 13)], [done], CONFIG)["action"], "start")

    def test_linear_is_read_with_the_account_s_own_key_and_not_at_all_without_one(self):
        asked = []

        def node(identifier, labels, links=(), notes=()):
            return {"id": f"id-{identifier}", "identifier": identifier, "title": f"Title of {identifier}", "url": f"https://linear.app/x/issue/{identifier}",
                    "labels": {"nodes": [{"id": f"label-{name}", "name": name} for name in labels]},
                    "attachments": {"nodes": [{"url": url} for url in links]},
                    "comments": {"nodes": [{"body": body, "createdAt": f"2026-12-22T10:0{index}:00Z"} for index, body in enumerate(notes)]}}

        def answer(query, variables=None, key=None):
            asked.append((variables["f"]["labels"], key, variables["f"]["state"]))
            return {"issues": {"nodes": [
                node("CAP-12", ["agent-intake", "Bug"]),
                node("AGT-31", ["agent-shape"]),
                node("AGT-23", ["agent-intake", "agent-rejection-proposed"], [f"https://github.com/{REPO}/issues/55", "https://example.com/x"],
                     ["Proposed for rejection: an older reason", "A question", "Proposed for rejection: the import is already fast on main"])]}}
        before = (lead.linear.ask, lead.STATE)
        with tempfile.TemporaryDirectory() as folder:
            lead.STATE = pathlib.Path(folder)
            try:
                lead.linear.ask = answer
                self.assertIsNone(lead.read_intake(CONFIG))
                self.assertEqual(asked, [])
                (lead.STATE / "accounts").mkdir()
                (lead.STATE / "accounts" / "hq-agent.env").write_text("GH_TOKEN=t\nLINEAR_API_KEY=lin-agent\n")
                found = lead.read_intake(CONFIG)
                self.assertEqual([(i["repo"], i["number"], sorted(i["labels"]), i["work"], i["url"], i["github"], i["why"]) for i in found],
                                 [("linear/AGT", 23, ["agent-intake", "agent-rejection-proposed"], "linear/AGT#23", "https://linear.app/x/issue/AGT-23",
                                   f"{REPO}#55", "the import is already fast on main"),
                                  ("linear/AGT", 31, ["agent-shape"], "linear/AGT#31", "https://linear.app/x/issue/AGT-31", None, ""),
                                  ("linear/CAP", 12, ["agent-intake"], "linear/CAP#12", "https://linear.app/x/issue/CAP-12", None, "")])
                self.assertEqual(found[0]["linear"], {"id": "id-AGT-23", "labels": {"agent-intake": "label-agent-intake",
                                                                                 "agent-rejection-proposed": "label-agent-rejection-proposed"}})
                self.assertEqual(asked, [({"name": {"in": ["agent-intake", "agent-shape", "agent-rejection-proposed"]}}, "lin-agent",
                                          {"type": {"nin": ["completed", "canceled"]}})])

                def refuse(query, variables=None, key=None):
                    raise lead.linear.Refused("HTTP 401")
                lead.linear.ask = refuse
                with contextlib.redirect_stdout(io.StringIO()) as said:
                    self.assertIsNone(lead.read_intake(CONFIG))
                self.assertIn("Linear could not be read for captures: HTTP 401", said.getvalue())
            finally:
                lead.linear.ask, lead.STATE = before


class Trouble(unittest.TestCase):
    def test_a_failed_run_with_a_retry_coming_is_not_trouble_yet(self):
        failed = dict(ended(f"{REPO}#1", "product-owner", "Review a brief", ["agent-brief"]), id="a", exit=3)
        decisions = lead.decide([item(1, "agent-brief")], [failed], CONFIG)
        self.assertEqual((decisions[0]["action"], lead.trouble(decisions, [failed])), ("start", []))

    def test_a_stuck_step_and_a_failed_run_nothing_retries_are_trouble(self):
        twice = [dict(ended(f"{REPO}#1", "product-owner", "Review a brief", ["agent-brief"]), id=name, exit=3) for name in ("a", "b")]
        timed = dict(timed_run(status=lead.DIED, minutes_ago=5), id="c", settled=[[], [], []])
        fine = dict(ended(f"{REPO}#7", "builder", "Build", ["agent-build-ready"]), id="d", exit=0)
        runs = twice + [timed, fine]
        found = lead.trouble(lead.decide([item(1, "agent-brief")], runs, CONFIG), runs)
        self.assertEqual([(run["id"], what) for run, what in found],
                         [("b", "2 runs in a row ended and its labels did not change"), ("c", "the run died without finishing")])


class Timed(unittest.TestCase):
    def step(self, items, runs=(), **config):
        return lead.timed_step(ROUTE, items, list(runs), dict(CONFIG, **config))

    def test_nothing_queued_means_nothing_to_do(self):
        self.assertIsNone(self.step([item(1, "agent-brief"), item(2, *QUEUED, "agent-task-approved")]))
        self.assertIsNone(self.step([item(3, *QUEUED, pull_request=True)]))

    def test_an_older_issue_with_agent_task_alone_is_not_in_the_queue(self):
        self.assertIsNone(self.step([item(618, "enhancement", "agent-task"), item(613, "agent-task")]))
        self.assertEqual(self.step([item(618, "agent-task"), item(1, *QUEUED)])["seen"], [[f"{REPO}#1"], [], []])

    def test_a_queued_task_starts_the_product_owner_the_first_time(self):
        step = self.step([item(1, *QUEUED)])
        self.assertEqual((step["ref"], step["role"], step["routine"], step["action"]),
                         ("@clear-the-next", "product-owner", "Clear the next", "start"))
        self.assertEqual(step["seen"], [[f"{REPO}#1"], [], []])

    def test_it_does_not_run_again_until_what_it_watches_changes(self):
        items = [item(1, *QUEUED)]
        same = lead.situation(ROUTE, items)
        self.assertIsNone(self.step(items, [timed_run(minutes_ago=60, settled=same)]))
        more = items + [item(2, *QUEUED)]
        self.assertEqual(self.step(more, [timed_run(minutes_ago=60, settled=same)])["action"], "start")
        shipped = [item(1, *QUEUED), item(5, *QUEUED, "agent-task-approved")]
        before = lead.situation(ROUTE, shipped)
        self.assertEqual(self.step(items, [timed_run(minutes_ago=60, settled=before)])["why"], "what it watches has changed since it last ran")

    def test_it_never_runs_more_often_than_its_route_allows(self):
        items = [item(1, *QUEUED), item(2, *QUEUED)]
        self.assertIsNone(self.step(items, [timed_run(minutes_ago=3, settled=[[], [], []])]))

    def test_its_own_changes_do_not_start_it_again(self):
        after = [item(1, *QUEUED, "agent-task-up-next")] + [item(2, *QUEUED)]
        runs = [timed_run(minutes_ago=30, seen=[[f"{REPO}#1", f"{REPO}#2"], [], []])]
        saved, lead.save_runs = lead.save_runs, lambda runs: None
        try:
            lead.settle_timed_runs(after, runs, CONFIG)
        finally:
            lead.save_runs = saved
        self.assertEqual(runs[0]["settled"], [[f"{REPO}#2"], [f"{REPO}#1"], []])
        self.assertIsNone(self.step(after, runs))

    def test_a_day_without_a_run_makes_it_due(self):
        items = [item(1, *QUEUED)]
        self.assertEqual(self.step(items, [timed_run(minutes_ago=1500, settled=lead.situation(ROUTE, items))])["action"], "start")

    def test_a_live_run_or_a_switched_off_role_holds_it(self):
        items = [item(1, *QUEUED)]
        self.assertEqual(self.step(items, [timed_run(status=lead.LIVE)])["action"], "running")
        self.assertEqual(self.step(items, only=["builder"])["action"], "off")

    def test_it_counts_toward_the_limit_on_live_runs(self):
        live = [ended(f"{REPO}#9{n}", "builder", "Build", [], lead.LIVE) for n in range(3)]
        decisions = lead.decide([item(1, *QUEUED)], live, CONFIG)
        self.assertEqual([(d["ref"], d["action"]) for d in decisions], [("@clear-the-next", "queued")])


class Runs(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.state, lead.STATE = lead.STATE, pathlib.Path(self.folder.name)
        self.read, self.items = lead.read_items, [item(1, "agent-brief"), item(2, "agent-task", "agent-task-up-next")]
        lead.read_items = lambda repos: [dict(i) for i in self.items]
        self.comments, self.read_comments, lead.read_comments = {}, lead.read_comments, lambda repos, config: self.comments
        self.reviews, self.read_reviews, lead.read_reviews = {}, lead.read_reviews, lambda items, config: self.reviews
        self.pulls, self.pull_state, lead.pull_state = {}, lead.pull_state, lambda repo, number: self.pulls.get(int(number))
        self.issue_state, lead.issue_state = lead.issue_state, lambda repo, number: None
        stand_in_for_sub_issues(self)
        self.head, self.pull_head = "a54c672ebb25", lead.pull_head
        lead.pull_head = lambda repo, number: (self.head, "" if self.head else "gh: Not Found (HTTP 404)")
        self.checks, self.checks_of = {"failed": [], "running": [], "passed": 0}, lead.checks_of
        lead.checks_of = lambda repo, commit, passed: self.checks
        self.threads, self.threads_of, lead.threads_of = [], lead.threads_of, lambda repo, number: self.threads_read()
        self.acts, self.refuse, self.act = [], None, lead.act
        lead.act = lambda doing, path, method="POST", fields=(): (
            self.acts.append((method, path.replace(f"repos/{REPO}/", ""), list(fields))) or
            ((False, f"could not {doing}: refused") if self.refuse and self.refuse in path else (True, "")))
        lead.SEEN["items"], lead.LEAD["process"] = None, None
        lead.UNREAD.clear()
        self.config = dict(CONFIG, runner="background", fetch_repo=["true"],
                           commands=dict(CONFIG["commands"], claude=["sh", "-c", "echo did the work; exit 0"]))

    def tearDown(self):
        if lead.LEAD["process"]:
            lead.LEAD["process"].wait(timeout=20)
        lead.STATE, lead.read_items, lead.read_comments, lead.act = self.state, self.read, self.read_comments, self.act
        lead.read_reviews, lead.pull_state, lead.issue_state = self.read_reviews, self.pull_state, self.issue_state
        lead.pull_head, lead.checks_of, lead.threads_of = self.pull_head, self.checks_of, self.threads_of
        lead.CHECKS_WAIT.clear()
        let_runs_finish()
        self.folder.cleanup()

    def threads_read(self):
        """Stand in for reading a pull request's review threads: a list of them, or a string for what GitHub said when it refused."""
        return {"unreadable": self.threads} if isinstance(self.threads, str) else {"viewer": "hq-agent", "threads": self.threads}

    def wait_for_end(self):
        for _ in range(100):
            runs = lead.load_runs()
            if runs and all(run["status"] != lead.LIVE for run in runs):
                return runs
            time.sleep(0.05)
        self.fail("the run did not end")

    def call(self, command, *arguments):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = command(*arguments, self.config)
        return code, out.getvalue() + err.getvalue()

    def test_start_runs_the_program_and_records_how_it_ended(self):
        code, said = self.call(lead.cmd_start, f"{REPO}#1")
        self.assertEqual(code, 0, said)
        run = self.wait_for_end()[0]
        self.assertEqual((run["role"], run["routine"], run["status"], run["exit"]), ("product-owner", "Review a brief", lead.DONE, 0))
        folder = pathlib.Path(run["folder"])
        self.assertIn("did the work", (folder / "log.txt").read_text())
        self.assertTrue((folder / "agent-hq" / "AGENTS.md").exists())
        prompt = json.loads((folder / "run.json").read_text())["command"]
        self.assertEqual(prompt, self.config["commands"]["claude"])

    def test_the_prompt_reaches_the_program_as_one_argument_with_a_link_and_no_task_text(self):
        self.config["commands"]["claude"] = ["sh", "-c", 'printf "%s" "$1" > got', "run", "{prompt}"]
        self.call(lead.cmd_start, f"{REPO}#1")
        got = (pathlib.Path(self.wait_for_end()[0]["folder"]) / "got").read_text()
        self.assertIn("You are the product owner at the company.", got)
        self.assertIn("Run this routine: Review a brief.", got)
        self.assertIn(f"Task: https://github.com/{REPO}/issues/1", got)
        self.assertNotIn("Title 1", got)

    def start_with_accounts(self, ref):
        """Start a run the way the tool does when the lead calls it: with the lead's own sign-ins in the air."""
        import os
        before = dict(os.environ)
        own = lead.run_sign_ins(self.config["roles"]["lead"]["acts_as"], self.config)
        os.environ.pop("GH_TOKEN", None)
        os.environ.pop("LINEAR_API_KEY", None)
        os.environ.update(own, AGENT_HQ_LENT=",".join(own))
        try:
            self.call(lead.cmd_start, ref)
            return (pathlib.Path(self.wait_for_end()[-1]["folder"]) / "got").read_text()
        finally:
            os.environ.clear()
            os.environ.update(before)

    def test_a_run_gets_the_github_token_of_its_own_account_and_nothing_else(self):
        accounts = lead.STATE / "accounts"
        accounts.mkdir()
        (accounts / "hq-agent.env").write_text("# reviews and briefs\nGH_TOKEN=agent-token\n")
        (accounts / "hq-dev-agent.env").write_text("GH_TOKEN=dev-token\nLINEAR_API_KEY=linear-key\n")
        show = ["sh", "-c", 'printf "%s|%s" "$GH_TOKEN" "$LINEAR_API_KEY" > got']
        self.config["commands"].update(claude=show, antigravity=show)
        self.items.append(item(3, "agent-task", "agent-task-approved"))
        self.assertEqual(self.start_with_accounts(f"{REPO}#1"), "agent-token|")
        self.assertEqual(self.start_with_accounts(f"{REPO}#3"), "dev-token|")

    def test_the_evaluator_acts_as_hq_agent_with_nothing_else_and_starts_on_the_eval_issue(self):
        accounts = lead.STATE / "accounts"
        accounts.mkdir()
        (accounts / "hq-agent.env").write_text("GH_TOKEN=agent-token\n")
        (accounts / "hq-dev-agent.env").write_text("GH_TOKEN=dev-token\nLINEAR_API_KEY=linear-key\n")
        self.config["commands"].update(claude=["sh", "-c", 'printf "%s|%s" "$GH_TOKEN" "$LINEAR_API_KEY" > got'])
        task = dict(item(3, "agent-plan-ready", "agent-build-ready", has_open_pull_request=True), work=f"{REPO}#1", parent=f"{REPO}#1", state="open")
        pull = dict(item(4, "agent-pr-ready", "agent-pr-signed-off-claude", "agent-pr-signed-off-gemini", "agent-pr-signed-off", pull_request=True),
                    closes=f"{REPO}#3", work=f"{REPO}#1")
        evaluation = dict(item(5, "agent-eval", "agent-plan-ready", "agent-build-ready"), work=f"{REPO}#1", parent=f"{REPO}#1", state="open",
                          eval_group={"tasks": [f"{REPO}#3"], "after": []}, eval_verdict="No run yet.")
        self.items[:] = [dict(item(1, "agent-brief", "agent-task"), sub_issues=2), task, pull, evaluation]
        self.assertEqual(self.start_with_accounts(f"{REPO}#5"), "agent-token|")
        run = lead.load_runs()[-1]
        self.assertEqual((run["role"], run["routine"], run["url"]), ("evaluator", "Evaluate", f"https://github.com/{REPO}/issues/5"))

    def test_no_sign_in_is_written_anywhere_in_a_run_folder(self):
        accounts = lead.STATE / "accounts"
        accounts.mkdir()
        (accounts / "hq-agent.env").write_text("GH_TOKEN=agent-token-123456\n")
        self.config["commands"]["claude"] = ["sh", "-c", 'echo "my token is $GH_TOKEN"; printf done > got']
        self.start_with_accounts(f"{REPO}#1")
        folder = pathlib.Path(lead.load_runs()[-1]["folder"])
        for path in folder.iterdir():
            if path.is_file() and path.name != "log.txt":
                self.assertNotIn("agent-token-123456", path.read_text(), path.name)
        self.assertIn("agent-token-123456", (folder / "log.txt").read_text())
        self.assertEqual(lead.secrets_on_this_machine(), ["agent-token-123456"])

    def test_run_files_from_the_earlier_version_are_scrubbed(self):
        folder = lead.STATE / "runs" / "old-run"
        folder.mkdir(parents=True)
        (folder / "run.json").write_text(json.dumps({"sign_ins": {"GH_TOKEN": "leaked"}, "command": ["x"], "fetch": None}))
        lead.scrub_run_folders()
        self.assertEqual(json.loads((folder / "run.json").read_text()), {"command": ["x"], "fetch": None})

    def test_a_run_whose_account_has_no_file_does_not_borrow_the_leads_token(self):
        accounts = lead.STATE / "accounts"
        accounts.mkdir()
        (accounts / "hq-agent.env").write_text("GH_TOKEN=agent-token\n")
        self.config["commands"]["antigravity"] = ["sh", "-c", 'printf "%s" "${GH_TOKEN:-none}" > got']
        self.items.append(item(3, "agent-task", "agent-task-approved"))
        self.assertEqual(self.start_with_accounts(f"{REPO}#3"), "none")

    def test_only_the_two_agent_accounts_are_used(self):
        self.assertEqual({entry["acts_as"] for entry in CONFIG["roles"].values()} | {CONFIG["mirror_acts_as"]},
                         {"hq-agent", "hq-dev-agent"})
        makers = {name for name, entry in CONFIG["roles"].items() if entry["acts_as"] == "hq-dev-agent"}
        self.assertEqual(makers, {"planner", "builder"})

    def test_an_role_that_is_switched_off_is_not_started(self):
        self.config["only"] = ["plan-reviewer"]
        code, said = self.call(lead.cmd_start, f"{REPO}#1")
        self.assertEqual(code, 1)
        self.assertIn("switched off", said)

    def test_a_run_out_of_sight_never_gets_an_api_key_for_claude(self):
        import os
        self.config["commands"]["claude"] = ["sh", "-c", 'printf "%s" "${ANTHROPIC_API_KEY:-none}" > got']
        os.environ["ANTHROPIC_API_KEY"] = "sk-key"
        try:
            self.call(lead.cmd_start, f"{REPO}#1")
            got = (pathlib.Path(self.wait_for_end()[0]["folder"]) / "got").read_text()
        finally:
            del os.environ["ANTHROPIC_API_KEY"]
        self.assertEqual(got, "none")

    def test_a_timed_routine_is_started_by_its_name_with_no_task_and_no_task_text(self):
        self.items.append(item(4, "agent-brief", "agent-task"))
        self.config["commands"]["claude"] = ["sh", "-c", 'printf "%s" "$1" > got', "run", "{prompt}"]
        code, said = self.call(lead.cmd_waiting)
        self.assertIn("start    @clear-the-next", said)
        code, said = self.call(lead.cmd_start, "@clear-the-next")
        self.assertEqual(code, 0, said)
        run = next(r for r in self.wait_for_end() if r["ref"] == "@clear-the-next")
        got = (pathlib.Path(run["folder"]) / "got").read_text()
        self.assertIn("You are the product owner at the company.", got)
        self.assertIn("Run this routine: Clear the next.", got)
        self.assertIn("Started by the lead's timer, because it has not run yet.", got)
        self.assertNotIn("Task:", got)
        self.assertNotIn("Title", got)
        self.assertEqual(run["seen"], [[f"{REPO}#4"], [f"{REPO}#2"], []])
        code, said = self.call(lead.cmd_start, "@clear-the-next")
        self.assertEqual(code, 1)
        self.assertIn("starts nobody", said)
        self.assertEqual(lead.load_runs()[-1]["settled"], [[f"{REPO}#4"], [f"{REPO}#2"], []])

    def test_a_finished_run_wakes_the_lead_but_the_lead_s_own_check_does_not(self):
        self.call(lead.cmd_start, f"{REPO}#1")
        self.wait_for_end()
        self.assertTrue((lead.STATE / "check-now").exists())
        (lead.STATE / "check-now").unlink()
        self.config["commands"]["lead"] = ["sh", "-c", "echo checked"]
        _, process = lead.launch("lead", "Check", "", [], "", "", self.config)
        process.wait(timeout=20)
        self.assertFalse((lead.STATE / "check-now").exists())

    def lead_runs(self):
        return sorted((lead.STATE / "runs").glob("*-lead-*")) if (lead.STATE / "runs").exists() else []

    def look_and_start_nobody(self):
        self.config["only"] = ["lead"]
        return self.look()

    def look(self, *arguments):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            lead.look_once(list(arguments), self.config)
        return out.getvalue()

    def test_a_brief_with_two_issues_under_it_gets_one_planner_and_an_adopted_issue_goes_to_the_plan_reviewer(self):
        self.config["commands"]["antigravity"] = ["true"]
        brief = dict(item(60, *SHIPPED), sub_issues=2, sub_issues_done=0, work=f"{REPO}#60")
        app_task, web_task = (dict(item(number), work=f"{REPO}#60", parent=f"{REPO}#60") for number in (61, 62))
        self.items[:] = [brief, app_task, web_task]
        self.assertIn(f"started planner on {REPO}#60: Plan", self.look())
        self.wait_for_end()
        app_task["labels"] = {"agent-plan-ready"}
        said = self.look()
        self.assertIn(f"started plan reviewer on {REPO}#61: Plan review", said)
        self.assertNotIn("started planner", said)
        self.wait_for_end()
        self.assertNotIn("started planner", self.look())
        self.wait_for_end()
        self.assertEqual([(run["role"], run["ref"]) for run in lead.load_runs() if run["role"] != "lead"][:2],
                         [("planner", f"{REPO}#60"), ("plan-reviewer", f"{REPO}#61")])
        self.assertEqual(sum(run["role"] == "planner" for run in lead.load_runs()), 1)

    def test_the_issues_under_a_brief_are_read_after_the_runs_so_a_plan_run_that_just_ended_is_seen_with_what_it_wrote(self):
        """The planner adopts an issue and its run ends while a look is under way: the list of open issues is already old."""
        brief = dict(item(60, *SHIPPED), sub_issues=2, sub_issues_done=0, work=f"{REPO}#60")
        self.items[:] = [brief, dict(item(61), work=f"{REPO}#60", parent=f"{REPO}#60"), dict(item(62), work=f"{REPO}#60", parent=f"{REPO}#60")]
        lead.STATE.mkdir(parents=True, exist_ok=True)
        lead.save_runs([dict(ended(f"{REPO}#60", "planner", "Plan", sorted(SHIPPED)), exit=0, id="run-plan", folder="/nowhere")])
        seen, load_runs = [], lead.load_runs
        self.addCleanup(setattr, lead, "load_runs", load_runs)
        lead.load_runs = lambda: seen.append("the run has ended") or load_runs()
        adopted = {"repo": REPO, "number": 61, "state": "open", "labels": {"agent-plan-ready"}, "is_pull_request": False}
        lead.sub_issues_of = lambda repo, number: ([adopted if seen else dict(adopted, labels=set()), dict(adopted, number=62, labels=set())], "")
        self.assertNotIn("started planner", self.look())
        self.assertEqual([run["id"] for run in lead.load_runs() if run["role"] == "planner"], ["run-plan"])

    def test_a_look_says_once_that_the_issues_under_a_brief_cannot_be_read_and_starts_no_planner(self):
        self.items[:] = [dict(item(60, *SHIPPED), sub_issues=2, sub_issues_done=0, work=f"{REPO}#60")]
        self.under = (None, "gh: Bad Gateway (HTTP 502)")
        said = self.look()
        self.assertIn(f"{REPO}#60: the issues under it can't be read, so the planner isn't started on it. GitHub said: gh: Bad Gateway (HTTP 502)", said)
        self.assertNotIn("started planner", said)
        self.assertEqual(self.look(), "")
        self.assertEqual([entry["what"][:34] for entry in lead.company_state(lead.SEEN["items"], [], [], self.config)["attention"]],
                         ["The issues under it can't be read,"])

    def test_a_brief_approved_in_this_look_whose_sub_issues_cannot_be_read_is_reported_in_the_same_look(self):
        self.items[:] = [dict(item(60, "agent-brief", "agent-task", "agent-task-up-next"), sub_issues=2, sub_issues_done=0, work=f"{REPO}#60")]
        self.under = (None, "gh: Bad Gateway (HTTP 502)")
        self.comments = {REPO: [said(21, 60, "/approve")]}
        looked = self.look()
        self.assertIn(f"/approve on {REPO}#60 by a-founder: done", looked)
        self.assertIn(f"{REPO}#60: the issues under it can't be read, so the planner isn't started on it. GitHub said: gh: Bad Gateway (HTTP 502)", looked)
        self.assertNotIn("started planner", looked)
        self.assertEqual(lead.UNREAD, {f"{REPO}#60": "gh: Bad Gateway (HTTP 502)"})
        state = json.loads((lead.STATE / "state.json").read_text())
        self.assertEqual([entry["what"][:34] for entry in state["attention"]], ["The issues under it can't be read,"])

    def test_a_read_that_fails_and_then_works_within_one_look_starts_the_planner_and_reports_no_problem(self):
        self.config["commands"]["antigravity"] = ["true"]
        self.items[:] = [dict(item(60, *SHIPPED), sub_issues=2, sub_issues_done=0, work=f"{REPO}#60"),
                         item(2, "agent-brief", "agent-task", "agent-task-up-next")]
        asked, under = [], [{"repo": REPO, "number": number, "state": "open", "labels": set(), "is_pull_request": False} for number in (61, 62)]
        lead.sub_issues_of = lambda repo, number: asked.append(1) or ((None, "gh: Bad Gateway (HTTP 502)") if len(asked) == 1 else (under, ""))
        self.comments = {REPO: [said(21, 2, "/approve")]}
        looked = self.look()
        self.assertIn(f"started planner on {REPO}#60: Plan", looked)
        self.assertNotIn("can't be read", looked)
        self.assertEqual((lead.UNREAD, len(asked)), ({}, 2))
        self.wait_for_end()

    def test_a_look_starts_what_is_due_without_any_agent(self):
        self.assertEqual(self.look("--no-lead"), "")
        self.assertEqual(lead.load_runs(), [])
        said = self.look()
        self.assertIn(f"started product owner on {REPO}#1: Review a brief", said)
        run = self.wait_for_end()[0]
        self.assertEqual((run["role"], run["exit"]), ("product-owner", 0))
        self.assertEqual(self.lead_runs(), [])
        self.assertTrue((lead.STATE / "heartbeat").exists())

    def test_a_run_this_process_started_that_dies_without_a_word_is_seen_as_dead(self):
        import os
        import signal
        self.config["commands"]["claude"] = ["sleep", "2"]
        self.look()
        run = lead.load_runs()[0]
        os.kill(run["pid"], signal.SIGKILL)
        self.assertEqual(self.wait_for_end()[0]["status"], lead.DIED)

    def test_the_lead_is_woken_once_for_a_step_that_is_stuck(self):
        self.config["commands"]["claude"] = ["sh", "-c", "echo could not; exit 3"]
        self.config["commands"]["lead"] = ["sh", "-c", 'printf "%s" "$1" > got', "run", "{prompt}"]
        self.look()
        self.wait_for_end()
        self.assertEqual(self.lead_runs(), [])
        self.look()
        last = self.wait_for_end()[-1]
        said = self.look()
        self.assertIn("woke the lead to look into 1 run(s)", said)
        lead.LEAD["process"].wait(timeout=20)
        got = (self.lead_runs()[0] / "got").read_text()
        self.assertIn("Run this routine: Look into trouble.", got)
        self.assertIn(f"Runs to look into: {last['id']}", got)
        self.assertEqual(len(lead.load_runs()), 2)
        self.look()
        self.assertEqual(len(self.lead_runs()), 1)

    def test_the_lead_reads_a_run_s_output_and_leaves_a_note_for_a_founder(self):
        self.config["commands"]["claude"] = ["sh", "-c", "echo could not reach the repo; exit 3"]
        self.call(lead.cmd_start, f"{REPO}#1")
        self.wait_for_end()
        self.call(lead.cmd_start, f"{REPO}#1")
        run = self.wait_for_end()[-1]
        code, said = self.call(lead.cmd_trouble)
        self.assertRegex(said, rf"new    {run['id']}  {REPO}#1 +product-owner: Review a brief  \(2 runs in a row ended")
        code, said = self.call(lead.cmd_output, run["id"])
        self.assertIn("could not reach the repo", said)
        code, said = self.call(lead.cmd_note, run["id"], "The repo could not be fetched.   Check the token for hq-agent.")
        self.assertEqual(code, 0, said)
        self.assertIn("noted ", self.call(lead.cmd_trouble)[1])
        items, decisions = lead.waiting(self.config)
        page = lead.render_page(items, decisions, lead.load_runs(), self.config)
        self.assertIn("The lead: The repo could not be fetched. Check the token for hq-agent.", page)
        for bad in ("../../etc", "nope"):
            self.assertEqual(self.call(lead.cmd_note, bad, "x")[0], 1)
            self.assertEqual(self.call(lead.cmd_output, bad)[0], 1)

    def test_a_mention_starts_the_feature_owner_with_links_to_the_task_and_the_comment(self):
        self.comments = {REPO: [said(11, 1, "@hq-agent why 20 minutes?"), said(12, 1, "And @hq-agent, what about retries?")]}
        self.config["commands"]["claude"] = ["sh", "-c", 'printf "%s" "$1" > got', "run", "{prompt}"]
        self.assertIn(f"started feature owner on {REPO}#1: Answer a question", self.look())
        run = self.wait_for_end()[0]
        got = (pathlib.Path(run["folder"]) / "got").read_text()
        self.assertIn("You are the feature owner at the company.", got)
        self.assertIn("Run this routine: Answer a question.", got)
        self.assertIn(f"Task: https://github.com/{REPO}/issues/1\n", got)
        self.assertIn(f"Comments to answer: https://github.com/{REPO}/issues/1#issuecomment-11 "
                      f"https://github.com/{REPO}/issues/1#issuecomment-12\n", got)
        self.assertEqual(run["asks"], [11, 12])
        self.assertIn(f"started product owner on {REPO}#1: Review a brief", self.look())

    def test_approve_on_a_proposed_task_clears_it_and_design_starts_in_the_same_look(self):
        self.config["commands"]["antigravity"] = ["true"]
        self.comments = {REPO: [said(21, 2, "/approve")]}
        looked = self.look()
        self.assertEqual(self.acts, [("POST", "issues/2/labels", [("labels[]", "agent-task-approved")]),
                                     ("POST", "issues/comments/21/reactions", [("content", "+1")])])
        self.assertIn(f"/approve on {REPO}#2 by a-founder: done", looked)
        self.assertIn(f"started planner on {REPO}#2: Plan", looked)
        self.wait_for_end()
        self.look()
        self.assertEqual(len(self.acts), 2)

    def test_approve_on_a_signed_off_pull_request_leaves_the_merge_to_a_founder(self):
        self.config["commands"]["antigravity"] = ["true"]
        self.items[:] = [item(5, "agent-pr-ready", "agent-pr-signed-off", "agent-pr-eval-passed", pull_request=True)]
        self.comments = {REPO: [said(22, 5, "/approve\nLooks right to me.")]}
        looked = self.look()
        self.assertEqual(self.acts[0], ("POST", "issues/5/labels", [("labels[]", "agent-pr-approved")]))
        self.assertNotIn("started", looked)
        state = lead.company_state(lead.SEEN["items"], [], lead.load_runs(), self.config)
        self.assertEqual([(w["what"], w["command"]) for w in state["waiting"]],
                         [("Merge it. Approved pull requests are merged by a founder for now · product-web#5", None)])

    def test_an_issue_proposed_for_rejection_starts_nobody_and_waits_for_a_founder_with_the_reason(self):
        self.items[:] = [item(1, "agent-brief", "agent-rejection-proposed"), item(3, "agent-plan-ready", "agent-rejection-proposed")]
        self.comments = {REPO: [said(40, 1, "Proposed for rejection: an older reason", by="hq-agent"),
                                said(41, 1, "Proposed for rejection: the export already works on main.\nI ran it twice.", by="hq-agent")]}
        looked = self.look()
        self.assertNotIn("started", looked)
        self.assertEqual(self.acts, [])
        state = lead.company_state(lead.SEEN["items"], [], lead.load_runs(), self.config)
        self.assertEqual([(w["what"], w["choices"], w["repo"], w["number"]) for w in state["waiting"]],
                         [("Proposed for rejection: the export already works on main. I ran it twice. · product-web#1", ["reject", "keep"], REPO, 1),
                          ("Proposed for rejection: the reason is in its comments · product-web#3", ["reject", "keep"], REPO, 3)])
        self.assertEqual(state["briefs"][0]["stage"], "Proposed for rejection. Waits for you")

    def test_reject_closes_a_proposed_issue_as_not_planned(self):
        self.items[:] = [item(1, "agent-brief", "agent-rejection-proposed")]
        self.comments = {REPO: [said(42, 1, "/reject agreed, it is fixed")]}
        looked = self.look()
        self.assertEqual(self.acts, [("PATCH", "issues/1", [("state", "closed"), ("state_reason", "not_planned")]),
                                     ("DELETE", "issues/1/labels/agent-rejection-proposed", []),
                                     ("POST", "issues/comments/42/reactions", [("content", "+1")])])
        self.assertIn(f"/reject on {REPO}#1 by a-founder: done", looked)
        self.assertNotIn("started", looked)
        self.assertEqual(lead.SEEN["items"], [])

    def test_keep_takes_the_proposal_off_and_the_role_goes_on(self):
        self.items[:] = [item(1, "agent-brief", "agent-rejection-proposed")]
        self.comments = {REPO: [said(43, 1, "/keep it still fails with long files")]}
        looked = self.look()
        self.assertEqual(self.acts, [("DELETE", "issues/1/labels/agent-rejection-proposed", []),
                                     ("POST", "issues/comments/43/reactions", [("content", "+1")])])
        self.assertIn(f"started product owner on {REPO}#1: Review a brief", looked)
        self.wait_for_end()

    def test_reject_and_keep_only_work_on_a_proposal(self):
        self.comments = {REPO: [said(44, 1, "/reject")]}
        self.look_and_start_nobody()
        self.assertEqual(self.acts[0], ("POST", "issues/comments/44/reactions", [("content", "confused")]))
        self.assertEqual(self.acts[1][2][0][1], "`/reject` doesn't apply here as the labels stand. It works on an issue a role proposed for rejection.")

    def work_with_a_question(self, asked=True):
        """A case seen in real work: a brief, its task with the plan sent back, and its pull request sent back."""
        brief = dict(item(42, "agent-brief", "agent-task", "agent-task-up-next", "agent-task-approved", *(["agent-needs-human-input"] if asked else [])),
                     sub_issues=1, work=f"{REPO}#42")
        task = dict(item(43, "agent-plan-ready", "agent-plan-changes-requested"), work=f"{REPO}#42")
        pull = dict(item(44, "agent-pr-ready", "agent-pr-changes-requested", pull_request=True), work=f"{REPO}#42")
        self.items[:] = [brief, task, pull]
        self.config["commands"]["antigravity"] = ["true"]
        self.comments = {REPO: [said(60, 42, "Question for a founder: The criterion can't pass as the brief stands. Which way?\n\n"
                                             "1. Allow a check in code\n2. Relax the criterion\n\n" + CONFIG["founder_question"]["ends"],
                                     by="hq-dev-agent")]} if asked else {}

    def test_a_question_left_as_a_plain_comment_starts_the_planner_and_the_builder_again(self):
        self.work_with_a_question(asked=False)
        self.assertEqual([(d["ref"], d["role"], d["routine"], d["action"]) for d in lead.waiting(self.config)[1]],
                         [(f"{REPO}#43", "planner", "Revise the plan", "start"), (f"{REPO}#44", "builder", "Fix", "start")])
        self.assertEqual(lead.company_state(lead.SEEN["items"], [], [], self.config)["waiting"], [])

    def test_a_question_for_a_founder_holds_the_whole_piece_of_work_and_shows_once_with_its_words(self):
        self.work_with_a_question()
        looked = self.look()
        self.assertNotIn("started", looked)
        self.assertEqual((self.acts, lead.load_runs(), lead.waiting(self.config)[1]), ([], [], []))
        state = lead.company_state(lead.SEEN["items"], [], [], self.config)
        self.assertEqual([(w["what"], w["choices"], w["repo"], w["number"], w["work"]) for w in state["waiting"]],
                         [("A role asks: The criterion can't pass as the brief stands. Which way? 1. Allow a check in code 2. Relax the criterion · "
                           "Answer with a comment that starts /answer · product-web#42 · Holds product-web#43, product-web#44", [], REPO, 42, f"{REPO}#42")])
        only = state["briefs"][0]
        self.assertEqual((only["stage"], only["waits"]), ("A role asks you a question. Waits for your answer", 1))
        self.assertEqual([(p["short"], p["stage"]) for p in only["parts"]],
                         [("product-web#43", "Held until you answer the question on product-web#42"),
                          ("product-web#44", "Held until you answer the question on product-web#42")])
        self.assertIn("A role asks you a question. Comment /answer and your answer · your-org/product-web#42",
                      lead.render_page(lead.SEEN["items"], [], [], self.config))

    def test_a_founder_s_answer_lets_the_work_go_on_even_where_a_step_had_run_twice(self):
        self.work_with_a_question()
        labels = ["agent-plan-changes-requested", "agent-plan-ready"]
        lead.save_runs([dict(ended(f"{REPO}#43", "planner", "Revise the plan", labels), id=f"r{n}", exit=0, started_at="2026-01-01T00:00:00Z",
                             ended_at="2026-01-01T00:01:00Z", work=f"{REPO}#42", folder=self.folder.name, lead_saw=True) for n in (1, 2)])
        self.comments[REPO] += [said(61, 42, "/answer 2", by="hq-agent"), said(62, 43, "/answer 2"), said(63, 42, "/answer Option 2. Relax it.")]
        looked = self.look()
        self.assertEqual(self.acts, [("POST", "issues/comments/62/reactions", [("content", "confused")]),
                                     ("POST", "issues/43/comments", [("body", "`/answer` doesn't apply here as the labels stand. It works on an issue where a role asked "
                                                                             "a founder a question, or on a pull request where a role asked a founder a question. "
                                                                             f"The question that holds this is on {REPO}#42. Answer it there.")]),
                                     ("DELETE", "issues/42/labels/agent-needs-human-input", []),
                                     ("POST", "issues/comments/63/reactions", [("content", "+1")])])
        self.assertIn(f"/answer on {REPO}#42 by a-founder: done", looked)
        self.assertIn(f"started planner on {REPO}#43: Revise the plan", looked)
        self.assertNotIn("asked", lead.SEEN["items"][1])
        self.wait_for_end()

    def test_a_founder_can_still_ask_a_role_about_work_that_is_held(self):
        self.work_with_a_question()
        self.comments[REPO].append(said(64, 43, "@hq-agent what would option 1 cost?"))
        self.assertEqual([(d["ref"], d["role"], d["routine"], d["action"]) for d in lead.waiting(self.config)[1]],
                         [(f"{REPO}#43", "planner", "Answer a question", "start")])

    def test_a_question_on_one_piece_of_work_holds_no_other(self):
        self.work_with_a_question()
        self.items.append(dict(item(50, "agent-plan-ready", "agent-plan-changes-requested"), work=f"{REPO}#49"))
        self.assertEqual([d["ref"] for d in lead.waiting(self.config)[1]], [f"{REPO}#50"])
        self.assertEqual([i.get("asked") for i in lead.SEEN["items"]], [f"{REPO}#42"] * 3 + [None])

    def linear_stand_in(self, captures):
        asked = []

        def answer(query, variables=None, key=None):
            asked.append((query.split("(")[0].split("{")[0].strip() + ":" + next(word for word in ("commentCreate", "issueRemoveLabel", "issueUpdate", "states")
                                                                                 if word in query), variables, key))
            return {"issue": {"team": {"states": {"nodes": [{"id": "s-dup", "name": "Duplicate", "type": "duplicate"},
                                                             {"id": "s-cancel", "name": "Canceled", "type": "canceled"}]}}}}
        (lead.STATE / "accounts").mkdir()
        (lead.STATE / "accounts" / "hq-agent.env").write_text("GH_TOKEN=t\nLINEAR_API_KEY=lin-agent\n")
        saved = (lead.read_intake, lead.linear.ask, lead.repos_in_scope)
        lead.read_intake, lead.linear.ask, lead.repos_in_scope = (lambda config: [dict(c, labels=set(c["labels"])) for c in captures]), answer, lambda: [REPO]
        self.addCleanup(lambda: setattr(lead, "read_intake", saved[0]) or setattr(lead.linear, "ask", saved[1]) or setattr(lead, "repos_in_scope", saved[2]))
        return asked

    def decide_in_the_panel(self, name):
        (lead.STATE / "decisions").mkdir(exist_ok=True)
        (lead.STATE / "decisions" / name).write_text("")

    def test_a_capture_proposed_for_rejection_waits_for_a_founder_and_triage_leaves_it_alone(self):
        self.items[:] = []
        self.linear_stand_in([capture("CAP", 12, "agent-intake", "agent-rejection-proposed", why="it no longer happens on main")])
        looked = self.look()
        self.assertNotIn("started", looked)
        state = lead.company_state(lead.SEEN["items"], [], lead.load_runs(), self.config)
        self.assertEqual([(w["what"], w["choices"], w["decision"], w["url"], "repo" in w) for w in state["waiting"]],
                         [("Proposed for rejection: it no longer happens on main · CAP-12", ["reject", "keep"], "linear-CAP-12",
                           "https://linear.app/x/issue/CAP-12", False)])

    def test_rejecting_a_capture_in_the_panel_cancels_it_in_linear(self):
        self.items[:] = []
        asked = self.linear_stand_in([capture("CAP", 12, "agent-intake", "agent-rejection-proposed", why="gone")])
        self.decide_in_the_panel("linear-CAP-12.reject")
        looked = self.look()
        self.assertIn("reject on CAP-12 by a founder, from the panel: cancelled in Linear", looked)
        self.assertEqual([(what, key) for what, variables, key in asked],
                         [("query:states", "lin-agent"), ("mutation:issueUpdate", "lin-agent"), ("mutation:commentCreate", "lin-agent"),
                          ("mutation:issueRemoveLabel", "lin-agent"), ("mutation:issueRemoveLabel", "lin-agent")])
        self.assertEqual(asked[1][1], {"id": "id-CAP-12", "i": {"stateId": "s-cancel"}})
        self.assertEqual(self.acts, [])
        self.assertEqual(list((lead.STATE / "decisions").iterdir()), [])
        self.assertEqual(lead.SEEN["items"], [])

    def test_rejecting_a_card_made_from_a_github_issue_closes_that_issue(self):
        self.items[:] = [item(55, "enhancement")]
        asked = self.linear_stand_in([capture("AGT", 23, "agent-intake", "agent-rejection-proposed", github=f"{REPO}#55", why="already fast")])
        self.decide_in_the_panel("linear-AGT-23.reject")
        looked = self.look_and_start_nobody()
        self.assertIn(f"reject on AGT-23 by a founder, from the panel: closed {REPO}#55 as not planned", looked)
        self.assertEqual(self.acts, [("POST", "issues/55/comments", [("body", "Rejected by a founder, from the company panel.\n\nThe reason proposed: already fast")]),
                                     ("PATCH", "issues/55", [("state", "closed"), ("state_reason", "not_planned")])])
        self.assertNotIn("mutation:issueUpdate", [what for what, variables, key in asked])

    def test_keeping_a_capture_in_the_panel_hands_it_back_to_triage(self):
        self.items[:] = []
        asked = self.linear_stand_in([capture("CAP", 12, "agent-intake", "agent-rejection-proposed", why="gone")])
        self.decide_in_the_panel("linear-CAP-12.keep")
        looked = self.look()
        self.assertIn("keep on CAP-12 by a founder, from the panel: kept", looked)
        self.assertEqual([(what, variables.get("l")) for what, variables, key in asked],
                         [("mutation:commentCreate", None), ("mutation:issueRemoveLabel", "label-agent-rejection-proposed")])
        self.assertIn("started product owner on @triage-captures: Triage captures", looked)
        self.wait_for_end()

    def test_a_decision_the_panel_could_not_have_offered_is_dropped(self):
        self.items[:] = []
        asked = self.linear_stand_in([capture("CAP", 12, "agent-intake")])
        for name in ("linear-CAP-12.reject", "linear-CAP-99.keep", "linear-CAP-12.delete", "nonsense"):
            self.decide_in_the_panel(name)
        self.config["only"] = ["lead"]
        self.assertNotIn("by a founder", self.look())
        self.assertEqual((asked, self.acts, list((lead.STATE / "decisions").iterdir())), ([], [], []))

    def test_a_card_that_only_copies_its_github_issue_s_proposal_is_not_asked_about_twice(self):
        github = [item(55, "agent-brief", "agent-rejection-proposed"), item(56, "agent-brief")]
        both = lead.with_intake(github, [capture("AGT", 23, "agent-rejection-proposed", github=f"{REPO}#55"),
                                         capture("AGT", 24, "agent-intake", "agent-rejection-proposed", github=f"{REPO}#56"),
                                         capture("CAP", 12, "agent-rejection-proposed")], {})
        self.assertEqual([f"{i['repo']}#{i['number']}" for i in both], [f"{REPO}#55", f"{REPO}#56", "linear/AGT#24", "linear/CAP#12"])

    def test_changes_sends_a_pull_request_back_and_drops_the_sign_off(self):
        self.config["commands"]["antigravity"] = ["true"]
        self.items[:] = [item(5, "agent-pr-ready", "agent-pr-signed-off", pull_request=True)]
        self.comments = {REPO: [said(23, 5, "/changes the empty state is missing")]}
        looked = self.look()
        self.assertEqual(self.acts, [("POST", "issues/5/labels", [("labels[]", "agent-pr-changes-requested")]),
                                     ("POST", "issues/comments/23/reactions", [("content", "+1")]),
                                     ("DELETE", "issues/5/labels/agent-pr-signed-off", [])])
        self.assertIn(f"{REPO}#5: sent back, so every sign-off came off", looked)
        self.assertIn(f"started builder on {REPO}#5: Fix", looked)

    def test_changes_on_an_approved_pull_request_takes_the_approval_off_and_sends_it_back(self):
        self.config["commands"]["antigravity"] = ["true"]
        approved = ("agent-pr-ready", "agent-pr-signed-off-claude", "agent-pr-signed-off-gemini", "agent-pr-signed-off",
                    "agent-pr-eval-passed", "agent-pr-approved")
        self.items[:] = [item(5, *approved, pull_request=True)]
        self.comments = {REPO: [said(24, 5, "/changes the empty state is still missing")]}
        looked = self.look()
        self.assertEqual(self.acts[:3], [("POST", "issues/5/labels", [("labels[]", "agent-pr-changes-requested")]),
                                         ("DELETE", "issues/5/labels/agent-pr-approved", []),
                                         ("POST", "issues/comments/24/reactions", [("content", "+1")])])
        self.assertEqual({path for method, path, _ in self.acts[3:] if method == "DELETE"},
                         {f"issues/5/labels/{label}" for label in approved[1:5]})
        self.assertIn(f"started builder on {REPO}#5: Fix", looked)

    def test_requesting_changes_in_github_on_an_approved_pull_request_does_the_same(self):
        self.config["commands"]["antigravity"] = ["true"]
        self.items[:] = [item(5, "agent-pr-ready", "agent-pr-signed-off", "agent-pr-eval-passed", "agent-pr-approved", pull_request=True)]
        sent_back = {"id": 903, "by": "a-founder", "state": "CHANGES_REQUESTED", "commit": "abc1234", "at": "2026-12-22T21:10:00Z"}
        self.reviews = {f"{REPO}#5": {"head": "abc1234", "reviews": [sent_back]}}
        looked = self.look()
        self.assertEqual(self.acts[:2], [("POST", "issues/5/labels", [("labels[]", "agent-pr-changes-requested")]),
                                         ("DELETE", "issues/5/labels/agent-pr-approved", [])])
        self.assertIn(f"a-founder's review on {REPO}#5 counts as /changes: done", looked)
        self.assertIn(f"started builder on {REPO}#5: Fix", looked)

    def test_a_task_the_builder_hands_back_goes_to_the_planner_and_its_pull_request_waits_for_the_plan(self):
        """What tools/task/handback.py leaves behind: the task as /changes leaves it, and its pull request sent back."""
        self.config["commands"]["antigravity"] = ["true"]
        task = dict(item(1143, "agent-plan-ready", "agent-plan-changes-requested"), has_open_pull_request=True)
        pull = dict(item(1144, "agent-pr-ready", "agent-pr-changes-requested", pull_request=True), closes=f"{REPO}#1143", work=f"{REPO}#1143")
        self.items[:] = [task, pull]
        looked = self.look()
        self.assertIn(f"started planner on {REPO}#1143: Revise the plan", looked)
        self.assertNotIn(f"on {REPO}#1144", looked)
        self.wait_for_end()
        self.items[:] = [dict(task, labels={"agent-plan-ready", "agent-build-ready"}), pull]
        looked = self.look()
        self.assertIn(f"started builder on {REPO}#1144: Fix", looked)
        self.assertNotIn(f"on {REPO}#1143", looked)

    def test_a_pull_request_that_names_no_task_goes_back_once_before_code_review_and_then_waits_as_a_problem(self):
        self.config["commands"]["antigravity"] = ["true"]
        unlinked = item(5, "agent-pr-ready", pull_request=True)
        del unlinked["closes"]
        self.items[:] = [unlinked]
        looked = self.look()
        self.assertEqual(self.acts[0][:2], ("POST", "issues/5/comments"))
        self.assertIn("doesn't say which task it closes", self.acts[0][2][0][1])
        self.assertEqual(self.acts[1], ("POST", "issues/5/labels", [("labels[]", "agent-pr-changes-requested")]))
        self.assertIn(f"{REPO}#5: its description doesn't say which task it closes, so it went back to the builder before code review", looked)
        self.assertIn(f"started builder on {REPO}#5: Fix", looked)
        self.assertNotIn("build reviewer", looked)
        self.wait_for_end()
        self.items[:] = [dict(unlinked, labels={"agent-pr-ready"})]
        self.acts.clear()
        looked = self.look()
        self.assertEqual(self.acts, [])
        self.assertIn("came back without a line that says which task it closes", looked)
        self.assertNotIn("started", looked)
        self.assertIn("Its description doesn't say which task it closes", json.dumps(lead.company_state(lead.SEEN["items"], [], [], self.config)))
        self.assertNotIn("came back without", self.look())
        self.items[:] = [dict(unlinked, labels={"agent-pr-ready"}, closes=f"{REPO}#4")]
        looked = self.look()
        self.assertIn(f"started build reviewer (claude) on {REPO}#5: Code review", looked)
        self.assertEqual((self.acts, lead.load_marks("unlinked.json")), ([], {}))

    def test_a_pull_request_held_for_a_founder_is_not_sent_back_for_its_closes_line(self):
        for label in ("agent-needs-human-input", "agent-rejection-proposed"):
            held = item(5, *SIGNED, label, pull_request=True)
            del held["closes"]
            self.items[:] = [held]
            self.acts.clear()
            self.look_and_start_nobody()
            self.assertEqual(self.acts, [], label)

    def test_an_approval_github_will_not_take_off_is_reported_and_nothing_counts_as_done(self):
        approved = ("agent-pr-ready", "agent-pr-signed-off", "agent-pr-eval-passed", "agent-pr-approved")
        self.items[:] = [item(5, *approved, pull_request=True)]
        self.comments = {REPO: [said(25, 5, "/changes not yet")]}
        self.refuse = "labels/agent-pr-approved"
        looked = self.look_and_start_nobody()
        self.assertIn(("POST", "issues/comments/25/reactions", [("content", "confused")]), self.acts)
        self.assertNotIn(("POST", "issues/comments/25/reactions", [("content", "+1")]), self.acts)
        self.assertIn("could not remove agent-pr-approved", looked)
        self.comments = {}
        sent_back = {"id": 904, "by": "a-founder", "state": "CHANGES_REQUESTED", "commit": "abc1234", "at": "2026-12-22T21:10:00Z"}
        self.reviews = {f"{REPO}#5": {"head": "abc1234", "reviews": [sent_back]}}
        self.acts.clear()
        self.assertIn("is tried again on the next look", self.look_and_start_nobody())
        self.assertNotIn("review-904", lead.load_marks("commands.json"))
        self.refuse = None
        self.assertIn(f"a-founder's review on {REPO}#5 counts as /changes: done", self.look_and_start_nobody())

    def test_an_answer_on_a_shipped_brief_starts_the_feature_owner_s_check_in_the_same_look(self):
        self.config["commands"]["claude"] = ["true"]
        before = (lead.issue_facts, lead.history_of)
        self.addCleanup(lambda: (setattr(lead, "issue_facts", before[0]), setattr(lead, "history_of", before[1])))
        labels = {"agent-brief", "agent-task", "agent-task-approved"}
        lead.issue_facts = lambda repo, number: ({"state": "open", "labels": set(labels), "sub_issues": 1}, "")
        lead.history_of = lambda repo, number: ({"reopened": False, "pulls": [] if int(number) == 60 else [
            {"ref": f"{REPO}#62", "open": False, "merged": True, "closes": [f"{REPO}#61"]}]}, "")
        self.under = ([{"repo": REPO, "number": 61, "state": "closed", "state_reason": "completed", "labels": {"agent-build-ready"},
                        "is_pull_request": False}], "")
        self.items[:] = [dict(item(60, *labels, "agent-needs-human-input"), sub_issues=1, sub_issues_done=1, work=f"{REPO}#60")]
        self.look_and_start_nobody()
        del self.config["only"]
        self.comments = {REPO: [said(41, 60, "/answer close it as it is")]}
        labels.discard("agent-needs-human-input")
        self.assertIn(f"started feature owner on {REPO}#60: Accept", self.look())

    def test_a_pull_request_that_names_its_task_and_one_already_approved_are_not_sent_back(self):
        approved = item(6, "agent-pr-ready", "agent-pr-signed-off", "agent-pr-approved", pull_request=True)
        del approved["closes"]
        self.items[:] = [item(5, "agent-pr-ready", pull_request=True), approved]
        self.look_and_start_nobody()
        self.assertEqual(self.acts, [])

    def test_approving_a_pull_request_in_github_counts_as_approve(self):
        self.config["commands"]["antigravity"] = ["true"]
        signed = ["agent-pr-ready", "agent-pr-signed-off-claude", "agent-pr-signed-off-gemini", "agent-pr-signed-off", "agent-pr-eval-passed"]
        self.items[:] = [item(5, *signed, pull_request=True)]
        approval = {"id": 900, "by": "a-founder", "state": "APPROVED", "commit": "abc1234", "at": "2026-12-22T21:01:52Z"}
        self.reviews = {f"{REPO}#5": {"head": "def5678", "reviews": [approval]}}
        self.assertEqual((self.look(), self.acts), ("", []))
        self.reviews = {f"{REPO}#5": {"head": "abc1234", "reviews": [approval]}}
        looked = self.look()
        self.assertEqual(self.acts, [("POST", "issues/5/labels", [("labels[]", "agent-pr-approved")])])
        self.assertIn(f"a-founder's review on {REPO}#5 counts as /approve: done", looked)
        self.assertNotIn("started", looked)
        self.look()
        self.assertEqual(len(self.acts), 1)

    def test_an_approval_waits_for_the_reviewers_and_an_old_single_sign_off_still_counts_for_it(self):
        self.config["commands"]["antigravity"] = ["true"]
        self.config["only"] = ["builder"]
        approval = {"id": 901, "by": "a-founder", "state": "APPROVED", "commit": "abc1234", "at": "2026-12-22T21:01:52Z"}
        self.reviews = {f"{REPO}#5": {"head": "abc1234", "reviews": [approval]}}
        self.items[:] = [item(5, "agent-pr-ready", "agent-pr-signed-off-claude", pull_request=True)]
        self.assertEqual(self.look(), "")
        self.items[:] = [item(5, "agent-pr-ready", "agent-pr-signed-off", "agent-pr-eval-skipped", pull_request=True)]
        looked = self.look()
        self.assertEqual(self.acts, [("POST", "issues/5/labels", [("labels[]", "agent-pr-approved")])])
        self.assertNotIn("a sign-off is missing", looked)
        self.assertNotIn("started", looked)

    def test_a_task_is_closed_once_a_founder_has_merged_its_pull_request_and_is_not_built_again(self):
        self.config["commands"]["antigravity"] = ["true"]
        task = item(4, "agent-plan-ready", "agent-build-ready", has_open_pull_request=True)
        pull = dict(item(5, "agent-pr-ready", "agent-pr-signed-off", "agent-pr-approved", pull_request=True), closes=f"{REPO}#4")
        self.items[:] = [task, pull]
        self.assertEqual(self.look(), "")
        self.assertEqual(list(lead.load_marks("pulls.json")["open"]), [f"{REPO}#5"])
        self.items[:] = [item(4, "agent-plan-ready", "agent-build-ready")]
        self.pulls = {5: {"open": False, "merged": True, "closes": [(REPO, 4)]}}
        looked = self.look()
        self.assertEqual(self.acts, [("PATCH", "issues/4", [("state", "closed"), ("state_reason", "completed")])])
        self.assertIn(f"{REPO}#5 was merged, so its task {REPO}#4 is closed", looked)
        self.assertNotIn("started", looked)
        self.assertEqual((lead.load_marks("pulls.json")["open"], list(lead.load_marks("pulls.json")["settled"])), ({}, [f"{REPO}#5"]))
        self.look()
        self.assertEqual(len(self.acts), 1)

    def test_a_pull_request_merged_while_the_tool_was_stopped_is_found_from_the_reviewers_runs(self):
        self.config["commands"]["antigravity"] = ["true"]
        here = {"folder": str(lead.STATE), "ended_at": lead.stamp(), "closed": True, "exit": 0, "work": f"{REPO}#4"}
        lead.save_runs([dict(ended(f"{REPO}#5", "build-reviewer", "Code review", ["agent-pr-ready"]), id="r1", **here),
                        dict(ended(f"{REPO}#4", "planner", "Plan", []), id="r2", **here)])
        self.items[:] = [item(4, "agent-plan-ready", "agent-build-ready")]
        self.pulls = {5: {"open": False, "merged": True, "closes": [(REPO, 4)]}}
        looked = self.look()
        self.assertEqual(self.acts, [("PATCH", "issues/4", [("state", "closed"), ("state_reason", "completed")])])
        self.assertNotIn("started", looked)
        self.look()
        self.assertEqual(len(self.acts), 1)

    def test_a_pull_request_closed_without_a_merge_leaves_its_task_open_to_be_built_again(self):
        self.config["commands"]["antigravity"] = ["true"]
        self.items[:] = [item(4, "agent-plan-ready", "agent-build-ready", has_open_pull_request=True),
                         item(5, "agent-pr-ready", pull_request=True), item(6, pull_request=True)]
        self.config["only"] = ["builder"]
        self.look()
        self.assertEqual(list(lead.load_marks("pulls.json")["open"]), [f"{REPO}#5"])
        self.items[:] = [item(4, "agent-plan-ready", "agent-build-ready")]
        self.assertIn(f"started builder on {REPO}#4: Build", self.look())
        self.assertEqual(self.acts, [])
        self.pulls = {5: {"open": False, "merged": False, "closes": [(REPO, 4)]}}
        self.wait_for_end()
        self.look()
        self.assertEqual((self.acts, lead.load_marks("pulls.json")["open"]), ([], {}))

    def test_requesting_changes_in_github_counts_as_changes_once(self):
        self.config["commands"]["antigravity"] = ["true"]
        self.items[:] = [item(5, "agent-pr-ready", "agent-pr-signed-off-claude", pull_request=True)]
        sent_back = {"id": 902, "by": "a-founder", "state": "CHANGES_REQUESTED", "commit": "abc1234", "at": "2026-12-22T21:10:00Z"}
        self.reviews = {f"{REPO}#5": {"head": "abc1234", "reviews": [sent_back]}}
        looked = self.look()
        self.assertEqual(self.acts[0], ("POST", "issues/5/labels", [("labels[]", "agent-pr-changes-requested")]))
        self.assertIn(("DELETE", "issues/5/labels/agent-pr-signed-off-claude", []), self.acts)
        self.assertIn(f"started builder on {REPO}#5: Fix", looked)
        self.wait_for_end()
        self.items[:] = [item(5, "agent-pr-ready", pull_request=True)]
        self.config["only"] = ["builder"]
        before = len(self.acts)
        self.look()
        self.assertEqual(len(self.acts), before)

    def test_only_a_person_s_latest_verdict_is_read_from_the_reviews(self):
        def review(number, by, state, at):
            return {"id": number, "by": by, "state": state, "commit": "abc1234", "at": at}
        asked = []
        before = (lead.pull_heads, lead.reviews_of)
        lead.pull_heads = lambda repo: asked.append(("heads", repo)) or {5: "abc1234"}
        lead.reviews_of = lambda repo, number: asked.append(("reviews", number)) or [
            review(1, "a-founder", "APPROVED", "2026-12-22T20:00:00Z"), review(2, "hq-agent", "COMMENTED", "2026-12-22T20:05:00Z"),
            review(3, "a-founder", "COMMENTED", "2026-12-22T20:06:00Z"), review(4, "a-founder", "CHANGES_REQUESTED", "2026-12-22T20:10:00Z"),
            review(5, "hq-dev-agent", "APPROVED", "2026-12-22T20:11:00Z"), review(6, "founder-two", "APPROVED", "2026-12-22T20:08:00Z"),
            review(7, "linear[bot]", "APPROVED", "2026-12-22T20:12:00Z")]
        try:
            found = self.read_reviews([item(5, "agent-pr-ready", pull_request=True), item(6, pull_request=True), item(1, "agent-brief")], self.config)
        finally:
            lead.pull_heads, lead.reviews_of = before
        self.assertEqual(list(found), [f"{REPO}#5"])
        self.assertEqual((found[f"{REPO}#5"]["head"], [(r["id"], r["by"]) for r in found[f"{REPO}#5"]["reviews"]]), ("abc1234", [(6, "founder-two"), (4, "a-founder")]))
        self.assertEqual(asked, [("heads", REPO), ("reviews", 5)])

    def test_the_sign_off_a_founder_waits_for_follows_the_two_reviewers_own_labels(self):
        def settle(*labels):
            self.acts.clear()
            pull = item(5, *labels, pull_request=True)
            said = lead.settle_sign_offs([pull], self.config)
            return sorted(pull["labels"]), [(method, path.split("/")[-1]) if method == "DELETE" else (method, fields[0][1]) for method, path, fields in self.acts], said
        one, two, both = "agent-pr-signed-off-claude", "agent-pr-signed-off-gemini", "agent-pr-signed-off"
        self.assertEqual(settle("agent-pr-ready"), (["agent-pr-ready"], [], []))
        self.assertEqual(settle("agent-pr-ready", one)[1], [])
        labels, acts, said = settle("agent-pr-ready", one, two)
        self.assertEqual((both in labels, acts, said), (True, [("POST", both)], [f"{REPO}#5: every reviewer has signed off"]))
        self.assertEqual(settle("agent-pr-ready", one, two, both)[1], [])
        labels, acts, said = settle("agent-pr-ready", one, both)
        self.assertEqual((both in labels, acts), (False, [("DELETE", both)]))
        self.assertIn("a sign-off is missing", said[0])
        labels, acts, said = settle("agent-pr-ready", one, two, both, "agent-pr-changes-requested")
        self.assertEqual((labels, sorted(acts)), (["agent-pr-changes-requested", "agent-pr-ready"], [("DELETE", both), ("DELETE", one), ("DELETE", two)]))
        self.assertEqual(settle(one, two)[1], [])
        self.assertEqual(settle("agent-pr-ready", both, "agent-pr-approved")[1], [])
        issue = item(6, "agent-pr-ready", one, two)
        self.assertEqual(lead.settle_sign_offs([issue], self.config), [])

    def test_the_second_reviewer_starts_once_the_first_has_signed_and_a_founder_waits_for_both(self):
        self.config["commands"]["antigravity"] = ["sh", "-c", 'printf "%s" "$1" > got', "run", "{prompt}"]
        self.items[:] = [item(5, "agent-pr-ready", "agent-pr-signed-off-claude", pull_request=True)]
        self.assertIn(f"started build reviewer (gemini) on {REPO}#5: Code review", self.look())
        run = self.wait_for_end()[0]
        got = (pathlib.Path(run["folder"]) / "got").read_text()
        self.assertIn("You are the build reviewer at the company.", got)
        self.assertIn("\nYour seat is Gemini. Your sign-off label is agent-pr-signed-off-gemini.\n", got)
        self.assertEqual(run["role"], "build-reviewer-gemini")
        self.items[:] = [item(5, "agent-pr-ready", "agent-pr-signed-off-claude", "agent-pr-signed-off-gemini", pull_request=True)]
        looked = self.look()
        self.assertIn("every reviewer has signed off", looked)
        self.assertIn(f"started builder on {REPO}#5: Final eval", looked)
        self.assertEqual(self.acts, [("POST", "issues/5/labels", [("labels[]", "agent-pr-signed-off")])])
        run = self.wait_for_end()[-1]
        self.assertIn("Run this routine: Final eval.", (pathlib.Path(run["folder"]) / "got").read_text())
        state = lead.company_state(lead.SEEN["items"], [], lead.load_runs(), self.config)
        self.assertEqual(state["waiting"], [])
        self.items[0]["labels"] |= {"agent-pr-signed-off", "agent-pr-eval-passed"}
        self.assertNotIn("started", self.look())
        state = lead.company_state(lead.SEEN["items"], [], lead.load_runs(), self.config)
        self.assertEqual([(w["what"], w["command"]) for w in state["waiting"]],
                         [("Approve the merge: comment /approve. Its final eval passed · product-web#5", "approve")])

    def signed_by_both(self):
        self.items[:] = [item(5, "agent-pr-ready", "agent-pr-signed-off-claude", "agent-pr-signed-off-gemini", pull_request=True)]
        return self.items[0]

    def stage(self):
        return lead.stage_of(next(i for i in lead.SEEN["items"] if i["number"] == 5), self.config)

    def problems(self):
        return [(a["role"], a["short"], a["what"]) for a in lead.company_state(lead.SEEN["items"], [], [], self.config)["attention"]]

    def test_a_pull_request_both_reviewers_signed_goes_back_to_the_builder_once_when_a_check_failed(self):
        self.config["commands"]["antigravity"] = ["true"]
        self.signed_by_both()
        self.checks = {"failed": ["CI / Orchestrator (unittest 2/6)"], "running": [], "passed": 2}
        looked = self.look()
        self.assertEqual([(method, path) for method, path, fields in self.acts],
                         [("POST", "issues/5/comments"), ("POST", "issues/5/labels"),
                          ("DELETE", "issues/5/labels/agent-pr-signed-off-claude"), ("DELETE", "issues/5/labels/agent-pr-signed-off-gemini")])
        body = self.acts[0][2][0][1]
        self.assertIn("checks failed on commit a54c672:\n\n- CI / Orchestrator (unittest 2/6)\n", body)
        self.assertEqual(self.acts[1][2], [("labels[]", "agent-pr-changes-requested")])
        self.assertNotIn("agent-pr-signed-off", [value for method, path, fields in self.acts[1:] for name, value in fields])
        self.assertEqual(lead.SEEN["items"][0]["labels"], {"agent-pr-ready", "agent-pr-changes-requested"})
        self.assertIn(f"{REPO}#5: both reviewers signed off, and its checks failed (CI / Orchestrator (unittest 2/6)), so it went back to the builder", looked)
        self.assertIn(f"started builder on {REPO}#5: Fix", looked)
        self.assertNotIn("Final eval", looked)
        self.wait_for_end()
        self.acts.clear()
        self.signed_by_both()
        looked = self.look()
        self.assertEqual(self.acts, [])
        self.assertIn("the commit that was sent back for its checks still fails them: CI / Orchestrator (unittest 2/6)", looked)
        self.assertNotIn("started", looked)
        self.assertEqual(self.stage(), "Both reviewers signed off. Its checks still fail, so it waits")
        self.assertEqual([(role, short) for role, short, what in self.problems()], [("Lead", "product-web#5")])
        self.assertIn("Re-run them on GitHub, or have the builder push a fix.", self.problems()[0][2])
        self.assertNotIn("still fails", self.look())
        self.assertEqual(self.acts, [])
        self.head = "bbbbbbb11111"
        looked = self.look()
        self.assertIn("so it went back to the builder", looked)
        self.assertEqual(len(self.acts), 4)

    def test_a_check_that_passes_when_it_is_run_again_lets_the_sent_back_commit_through(self):
        self.config["only"] = ["lead"]
        self.signed_by_both()
        self.checks = {"failed": ["CI"], "running": [], "passed": 0}
        self.look()
        self.signed_by_both()
        self.checks = {"failed": [], "running": [], "passed": 1}
        self.acts.clear()
        self.assertIn(f"{REPO}#5: every reviewer has signed off", self.look())
        self.assertEqual(self.acts, [("POST", "issues/5/labels", [("labels[]", "agent-pr-signed-off")])])
        self.assertEqual(self.problems(), [])

    def test_a_comment_or_a_label_github_refuses_is_tried_again_and_the_comment_is_never_posted_twice(self):
        self.config["only"] = ["lead"]
        self.signed_by_both()
        self.checks = {"failed": ["CI"], "running": [], "passed": 0}
        self.refuse = "issues/5/labels"
        self.assertIn("could not set labels", self.look())
        self.assertEqual([path for method, path, fields in self.acts], ["issues/5/comments", "issues/5/labels"])
        self.assertEqual(lead.SEEN["items"][0]["labels"], self.signed_by_both()["labels"])
        self.refuse = None
        self.acts.clear()
        self.assertIn("so it went back to the builder", self.look())
        self.assertEqual([path.split("/")[-1] for method, path, fields in self.acts], ["labels", "agent-pr-signed-off-claude", "agent-pr-signed-off-gemini"])

    def test_a_signed_pull_request_waits_while_its_checks_run_and_is_signed_off_when_they_pass(self):
        self.config["commands"]["antigravity"] = ["true"]
        self.signed_by_both()
        self.checks = {"failed": [], "running": ["CI", "Lint & Static Analysis"], "passed": 1}
        looked = self.look()
        self.assertEqual(self.acts, [])
        self.assertIn(f"{REPO}#5: both reviewers signed off, and it waits for its checks: 2 still running", looked)
        self.assertNotIn("started", looked)
        self.assertEqual(self.stage(), "Both reviewers signed off. Waits for its checks")
        self.assertEqual(self.problems(), [])
        self.assertEqual(lead.CHECKS_WAIT, {f"{REPO}#5": (REPO, "a54c672ebb25")})
        self.assertEqual(self.look(), "")
        self.checks = {"failed": [], "running": [], "passed": 3}
        looked = self.look()
        self.assertEqual(self.acts, [("POST", "issues/5/labels", [("labels[]", "agent-pr-signed-off")])])
        self.assertIn(f"started builder on {REPO}#5: Final eval", looked)
        self.assertEqual((lead.CHECKS_WAIT, self.stage()), ({}, "Signed off. Final eval is next"))
        self.wait_for_end()

    def test_a_check_that_fails_after_the_wait_sends_the_pull_request_back(self):
        self.config["only"] = ["lead"]
        self.signed_by_both()
        self.checks = {"failed": [], "running": ["CI"], "passed": 0}
        self.look()
        self.checks = {"failed": ["CI / Orchestrator (unittest 2/6)"], "running": ["Lint"], "passed": 0}
        self.assertIn("so it went back to the builder", self.look())
        self.assertEqual(lead.SEEN["items"][0]["labels"], {"agent-pr-ready", "agent-pr-changes-requested"})

    def test_a_commit_with_no_checks_at_all_is_signed_off(self):
        self.config["only"] = ["lead"]
        self.signed_by_both()
        self.checks = {"failed": [], "running": [], "passed": 0}
        self.assertIn(f"{REPO}#5: every reviewer has signed off", self.look())
        self.assertEqual(self.acts, [("POST", "issues/5/labels", [("labels[]", "agent-pr-signed-off")])])

    def test_checks_that_cannot_be_read_hold_the_sign_off_and_are_reported_once_with_the_fix(self):
        self.config["only"] = ["lead"]
        self.signed_by_both()
        self.checks = {"unreadable": "reading the workflow runs: Resource not accessible by personal access token (HTTP 403)"}
        looked = self.look()
        self.assertEqual(self.acts, [])
        self.assertIn(f"{REPO}#5: both reviewers signed off, and its checks can't be read, so it isn't marked as signed off. GitHub said: "
                      "reading the workflow runs: Resource not accessible by personal access token (HTTP 403). The lead reads GitHub as "
                      "hq-agent. Edit that account's token on GitHub: under Repository permissions, set Actions and Commit statuses "
                      f"to Read-only for {REPO}. Then run tools/setup --check.", looked)
        self.assertEqual(self.stage(), "Both reviewers signed off. Its checks can't be read, so it waits")
        self.assertIn("set Actions and Commit statuses to Read-only", self.problems()[0][2])
        self.assertEqual(self.look(), "")
        self.assertEqual(len(self.problems()), 1)
        self.head = None
        self.assertEqual(self.look(), "")
        self.assertEqual(self.problems()[0][2], "Its checks can't be read, so it can't count as signed off. GitHub said: reading the pull request: "
                                                "gh: Not Found (HTTP 404).")
        self.assertEqual(self.acts, [])

    def test_a_moment_when_the_commit_cannot_be_read_does_not_send_the_same_commit_back_twice(self):
        self.config["only"] = ["lead"]
        self.signed_by_both()
        self.checks = {"failed": ["CI"], "running": [], "passed": 0}
        self.assertIn("so it went back to the builder", self.look())
        self.signed_by_both()
        self.acts.clear()
        self.head = None
        self.assertIn("its checks can't be read, so it isn't marked as signed off. GitHub said: reading the pull request: gh: Not Found (HTTP 404).\n", self.look())
        self.head = "a54c672ebb25"
        looked = self.look()
        self.assertIn("the commit that was sent back for its checks still fails them", looked)
        self.assertNotIn("went back to the builder", looked)
        self.assertEqual(self.acts, [])

    def a_stuck_chain(self):
        """Set up the case from product-app 1142, 1143 and 1144: a plan sent back and a pull request sent back, each tried twice with nothing changed."""
        self.config["commands"]["antigravity"] = self.config["commands"]["lead"] = ["sh", "-c", 'printf "%s" "$1" > got', "run", "{prompt}"]
        brief = dict(item(1142, "agent-brief", "agent-task", "agent-task-up-next", "agent-task-approved"), sub_issues=1)
        task = dict(item(1143, "agent-plan-ready", "agent-plan-changes-requested"), work=f"{REPO}#1142", has_open_pull_request=True)
        pull = dict(item(1144, "agent-pr-ready", "agent-pr-changes-requested", pull_request=True), work=f"{REPO}#1142", closes=f"{REPO}#1143")
        self.items[:] = [brief, task, pull]
        before = lead.stamp(lead.now() - __import__("datetime").timedelta(hours=12))
        lead.STATE.mkdir(parents=True, exist_ok=True)
        lead.save_runs([dict(ended(f"{REPO}#{number}", role, routine, labels), started_at=before, exit=0, id=f"run-{number}-{turn}", folder="/nowhere")
                        for number, role, routine, labels in ((1143, "planner", "Revise the plan", task["labels"]), (1144, "builder", "Fix", pull["labels"]))
                        for turn in (1, 2)])
        return lead.stamp(lead.now() - __import__("datetime").timedelta(hours=11))

    def steps(self):
        return {s["ref"].split("#")[1]: (s["routine"], s["action"], s["why"]) for s in lead.decide(
            lead.SEEN["items"], lead.load_runs(), self.config, lead.load_marks("retries.json")) if s["ref"].startswith(REPO)}

    def stages(self):
        state = lead.company_state(lead.SEEN["items"], lead.decide(lead.SEEN["items"], lead.load_runs(), self.config, lead.load_marks("retries.json")),
                                   lead.load_runs(), self.config)
        return {part["short"]: part["stage"] for brief in state["briefs"] for part in brief["parts"]}

    def test_a_founder_s_comment_on_the_brief_lets_its_stuck_task_try_again_and_its_pull_request_waits_for_the_plan(self):
        after = self.a_stuck_chain()
        looked = self.look()
        self.assertNotIn("started", looked.replace("started builder on @", ""))
        self.assertEqual(self.steps(), {"1143": ("Revise the plan", "stuck", "2 runs in a row ended and its labels did not change"),
                                        "1144": ("Fix", "queued", "waits for its task's plan: product-web#1143 is not ready to build")})
        self.assertEqual(self.stages()["product-web#1144"], "Waits for its task's plan")
        self.comments = {REPO: [dict(said(31, 1142, "@hq-agent Drop it, and update the brief as proposed."), at=after)]}
        looked = self.look()
        self.assertIn(f"{REPO}#1143: planner's revise the plan was stuck and is tried again, because a-founder commented on product-web#1142", looked)
        self.assertIn(f"started planner on {REPO}#1143: Revise the plan", looked)
        self.assertNotIn(f"on {REPO}#1144", looked)
        run = self.wait_for_end()[-1]
        self.assertIn("This step ran 2 times with nothing changed. It is tried again because a-founder commented on product-web#1142. Read that first.",
                      (pathlib.Path(run["folder"]) / "got").read_text())
        self.assertEqual(self.stages(), {"product-web#1143": "Plan sent back. Tried again, because a-founder commented on product-web#1142",
                                         "product-web#1144": "Waits for its task's plan"})
        self.assertEqual(len([r for r in lead.load_runs() if r["ref"] == f"{REPO}#1144"]), 2)

    def test_a_step_let_go_gets_the_usual_tries_and_the_same_comment_does_not_let_it_go_twice(self):
        after = self.a_stuck_chain()
        self.comments = {REPO: [dict(said(31, 1142, "Drop it."), at=after)]}
        for _ in range(2):
            self.assertIn(f"started planner on {REPO}#1143: Revise the plan", self.look())
            self.wait_for_end()
        looked = self.look()
        self.assertNotIn("tried again", looked)
        self.assertNotIn("started planner", looked)
        self.assertEqual(self.steps()["1143"][1], "stuck")
        self.assertEqual(self.stages()["product-web#1143"], "Plan sent back")
        if lead.LEAD["process"]:
            lead.LEAD["process"].wait(timeout=20)

    def test_an_agent_s_comment_an_old_comment_and_the_item_s_own_labels_let_nothing_go(self):
        after = self.a_stuck_chain()
        self.comments = {REPO: [dict(said(31, 1142, "Done. The brief now matches.", by="hq-agent"), at=after),
                                dict(said(32, 1143, "Leaving the rest for a founder.", by="hq-dev-agent"), at=after),
                                dict(said(33, 1142, "Looks fine to me.", by="linear[bot]"), at=after),
                                dict(said(34, 1142, "An earlier thought."), at="2026-12-01T00:00:00Z"),
                                dict(said(35, 77, "On another piece of work."), at=after)]}
        self.items.append(item(77, "agent-brief", "agent-task"))
        for _ in range(2):
            looked = self.look()
            self.assertNotIn("tried again", looked)
            self.assertNotIn("started planner", looked)
        self.assertEqual(self.steps()["1143"][1], "stuck")
        if lead.LEAD["process"]:
            lead.LEAD["process"].wait(timeout=20)

    def test_the_task_becoming_ready_to_build_lets_its_stuck_pull_request_s_fix_try_again(self):
        self.a_stuck_chain()
        self.look()
        self.items[1]["labels"] = {"agent-plan-ready", "agent-build-ready"}
        looked = self.look()
        self.assertIn(f"{REPO}#1144: builder's fix was stuck and is tried again, because the labels of product-web#1143 changed", looked)
        self.assertIn(f"started builder on {REPO}#1144: Fix", looked)
        self.wait_for_end()
        self.assertEqual(lead.load_marks("labels.json")[f"{REPO}#1142"]["at"], "")
        if lead.LEAD["process"]:
            lead.LEAD["process"].wait(timeout=20)

    def test_a_pull_request_with_no_task_or_whose_task_is_ready_still_gets_its_fix(self):
        self.config["commands"]["antigravity"] = ["true"]
        alone = item(1136, "agent-pr-ready", "agent-pr-changes-requested", pull_request=True)
        ready = dict(item(8, "agent-pr-ready", "agent-pr-changes-requested", pull_request=True), closes=f"{REPO}#7")
        plain = dict(item(10, "agent-pr-ready", "agent-pr-changes-requested", pull_request=True), closes=f"{REPO}#9")
        gone = dict(item(12, "agent-pr-ready", "agent-pr-changes-requested", pull_request=True), closes=f"{REPO}#11")
        self.items[:] = [alone, item(7, "agent-plan-ready", "agent-build-ready"), ready, item(9, "bug"), plain, gone]
        self.config["live_runs_at_once"] = 9
        looked = self.look()
        for number in (1136, 8, 10, 12):
            self.assertIn(f"started builder on {REPO}#{number}: Fix", looked)
        self.wait_for_end()

    def waits_on_you(self):
        return [w["what"] for w in lead.company_state(lead.SEEN["items"], [], [], self.config)["waiting"]]

    def test_an_open_review_thread_holds_the_sign_off_and_starts_the_builder_with_the_sign_offs_left_on(self):
        self.config["commands"]["antigravity"] = ["sh", "-c", 'printf "%s" "$1" > got', "run", "{prompt}"]
        both = self.signed_by_both()["labels"]
        self.threads = [thread(1), thread(2, resolved=True), thread(3, outdated=True), thread(4, by="linear[bot]")]
        looked = self.look()
        self.assertEqual(self.acts, [])
        self.assertIn(f"{REPO}#5: both reviewers signed off, and 3 review threads are still open, so it isn't marked as signed off. "
                      "It waits: 3 for the builder to answer and resolve\n", looked)
        self.assertIn(f"started builder on {REPO}#5: Resolve threads", looked)
        self.assertEqual(lead.SEEN["items"][0]["labels"], both)
        self.assertEqual(self.stage(), "Both reviewers signed off. 3 review threads still open: the builder answers them")
        self.threads = [thread(1)]
        self.look("--no-lead")
        lead.settle_sign_offs(lead.SEEN["items"], self.config)
        self.assertEqual(self.stage(), "Both reviewers signed off. 1 review thread still open: the builder answers it")
        self.threads = [thread(1), thread(2, resolved=True), thread(3, outdated=True), thread(4, by="linear[bot]")]
        self.assertEqual((self.problems(), self.waits_on_you()), ([], []))
        run = self.wait_for_end()[0]
        self.assertIn("Run this routine: Resolve threads.", (pathlib.Path(run["folder"]) / "got").read_text())
        self.threads = [thread(number, resolved=True) for number in (1, 2, 3, 4)]
        looked = self.look()
        self.assertEqual(self.acts, [("POST", "issues/5/labels", [("labels[]", "agent-pr-signed-off")])])
        self.assertIn(f"{REPO}#5: every reviewer has signed off", looked)
        self.assertIn(f"started builder on {REPO}#5: Final eval", looked)
        self.wait_for_end()

    def test_a_pull_request_whose_threads_are_all_resolved_or_that_has_none_is_signed_off(self):
        self.config["only"] = ["lead"]
        for self.threads in ([], [thread(1, resolved=True), thread(2, by="a-founder", resolved=True, outdated=True)]):
            self.signed_by_both()
            self.acts.clear()
            self.assertIn(f"{REPO}#5: every reviewer has signed off", self.look())
            self.assertEqual(self.acts, [("POST", "issues/5/labels", [("labels[]", "agent-pr-signed-off")])])

    def test_a_thread_a_person_opened_goes_to_the_builder_until_it_is_answered_and_then_waits_for_that_person(self):
        self.config["commands"]["antigravity"] = ["true"]
        self.signed_by_both()
        self.threads = [thread(1, by="a-founder")]
        looked = self.look()
        self.assertIn("1 review thread is still open, so it isn't marked as signed off. It waits: 1 for the builder to answer and resolve", looked)
        self.assertIn(f"started builder on {REPO}#5: Resolve threads", looked)
        self.wait_for_end()
        self.threads = [thread(1, by="a-founder", last_by="hq-dev-agent")]
        looked = self.look()
        self.assertIn("It waits: 1 for the person who opened it", looked)
        self.assertNotIn("started", looked)
        self.assertEqual(self.acts, [])
        self.assertEqual(self.stage(), "Both reviewers signed off. 1 review thread still open: waits for you to resolve it")
        self.assertEqual(self.waits_on_you(), ["1 review thread you opened has an answer and is still open. Resolve it on GitHub, or reply there. "
                                               "The sign-off waits · product-web#5"])
        self.assertEqual(self.look(), "")
        self.threads = [thread(1, by="a-founder", last_by="hq-dev-agent"), thread(2)]
        self.assertIn("It waits: 1 for the builder to answer and resolve and 1 for the person who opened it", self.look())
        self.wait_for_end()
        self.threads = [thread(1, by="a-founder", last_by="hq-dev-agent", resolved=True), thread(2, resolved=True)]
        self.assertIn(f"started builder on {REPO}#5: Final eval", self.look())
        self.assertEqual(self.waits_on_you(), [])
        self.wait_for_end()

    def test_the_builder_is_not_started_a_third_time_on_threads_it_left_open_and_the_step_shows_as_stuck(self):
        self.config["commands"]["antigravity"] = self.config["commands"]["lead"] = ["true"]
        self.signed_by_both()
        self.threads = [thread(1)]
        for _ in range(2):
            self.assertIn("Resolve threads", self.look())
            self.wait_for_end()
        self.assertNotIn("started builder", self.look())
        steps = lead.decide(lead.SEEN["items"], lead.load_runs(), self.config)
        self.assertEqual([(s["routine"], s["action"], s["why"]) for s in steps if s["ref"] == f"{REPO}#5"],
                         [("Resolve threads", "stuck", "2 runs in a row left the same review threads open")])
        self.assertEqual(len(lead.trouble(steps, lead.load_runs())), 1)
        self.assertEqual([run["threads"] for run in lead.load_runs() if run["role"] == "builder"], [["PRRT_1:PRRC_1_1"]] * 2)
        if lead.LEAD["process"]:
            lead.LEAD["process"].wait(timeout=20)

    def test_a_founder_who_keeps_talking_in_a_thread_gets_an_answer_each_time_and_the_step_is_never_stuck(self):
        self.config["commands"]["antigravity"] = ["true"]
        self.signed_by_both()
        for turn in (1, 2, 3, 4):
            self.threads = [thread(1, by="a-founder", turn=turn)] + ([thread(2, by="a-founder", turn=1)] if turn == 4 else [])
            self.assertIn(f"started builder on {REPO}#5: Resolve threads", self.look(), turn)
            self.wait_for_end()
            self.threads = [thread(1, by="a-founder", last_by="hq-dev-agent", turn=turn)]
            self.assertNotIn("started", self.look())
        self.assertEqual(lead.trouble(lead.decide(lead.SEEN["items"], lead.load_runs(), self.config), lead.load_runs()), [])

    def test_open_threads_hold_the_sign_off_when_checks_are_not_part_of_the_rule(self):
        self.config = dict(self.config, only=["lead"], sign_off={key: value for key, value in self.config["sign_off"].items() if key != "checks"})
        lead.checks_of = lambda repo, commit, passed: self.fail("the checks were read")
        self.signed_by_both()
        self.threads = [thread(1)]
        self.assertIn("1 review thread is still open, so it isn't marked as signed off", self.look())
        self.assertEqual(self.acts, [])
        self.threads = []
        self.assertIn("every reviewer has signed off", self.look())
        self.assertEqual(self.acts, [("POST", "issues/5/labels", [("labels[]", "agent-pr-signed-off")])])

    def test_review_threads_that_cannot_be_read_hold_the_sign_off_and_are_reported_once_with_the_fix(self):
        self.config["only"] = ["lead"]
        self.signed_by_both()
        self.threads = "gh: Resource not accessible by personal access token"
        looked = self.look()
        self.assertEqual(self.acts, [])
        self.assertIn(f"{REPO}#5: both reviewers signed off, and its review threads can't be read, so it isn't marked as signed off. GitHub said: "
                      "gh: Resource not accessible by personal access token. The lead reads GitHub as hq-agent. Edit that account's token "
                      f"on GitHub: under Repository permissions, set Pull requests to Read and write for {REPO}. Then run tools/setup --check.", looked)
        self.assertEqual(self.stage(), "Both reviewers signed off. Its review threads can't be read, so it waits")
        self.assertIn("set Pull requests to Read and write", self.problems()[0][2])
        self.assertEqual(self.look(), "")
        self.threads = []
        self.assertIn("every reviewer has signed off", self.look())

    def test_open_threads_and_running_checks_both_hold_and_a_failed_check_still_sends_it_back(self):
        self.config["only"] = ["lead"]
        self.signed_by_both()
        self.threads, self.checks = [thread(1)], {"failed": [], "running": ["CI"], "passed": 0}
        looked = self.look()
        self.assertIn("it waits for its checks: 1 still running", looked)
        self.assertIn("1 review thread is still open", looked)
        self.assertEqual(self.stage(), "Both reviewers signed off. Waits for its checks")
        self.threads = []
        self.assertEqual((self.look(), self.acts), ("", []))
        self.threads, self.checks = [thread(1)], {"failed": ["CI"], "running": [], "passed": 0}
        self.assertIn("so it went back to the builder", self.look())
        self.assertNotIn("threads", lead.SEEN["items"][0])

    def test_checks_are_read_only_for_a_pull_request_every_reviewer_has_signed_and_nothing_else(self):
        asked = []
        lead.checks_of = lambda repo, commit, passed: asked.append((repo, commit, passed)) or self.checks
        both = ["agent-pr-signed-off-claude", "agent-pr-signed-off-gemini"]
        pulls = [item(5, "agent-pr-ready", both[0], pull_request=True), item(6, "agent-pr-ready", *both, "agent-pr-signed-off", pull_request=True),
                 item(7, "agent-pr-ready", *both, "agent-pr-changes-requested", pull_request=True),
                 item(8, "agent-pr-ready", *both, "agent-pr-approved", pull_request=True), item(9, "agent-pr-ready", *both, pull_request=True)]
        read = []
        lead.threads_of = lambda repo, number: read.append(number) or self.threads_read()
        lead.settle_sign_offs(pulls, self.config)
        self.assertEqual((asked, read), ([(REPO, "a54c672ebb25", ["success", "skipped", "neutral"])], [9]))

    def test_a_fix_or_a_missing_sign_off_takes_the_final_eval_s_result_off_too(self):
        def settle(*labels):
            self.acts.clear()
            pull = item(5, *labels, pull_request=True)
            said = lead.settle_sign_offs([pull], self.config)
            return said, [(method, path.rsplit("/", 1)[-1]) for method, path, fields in self.acts], sorted(pull["labels"])
        seats = ["agent-pr-signed-off-claude", "agent-pr-signed-off-gemini"]
        said, acts, left = settle("agent-pr-ready", *seats, "agent-pr-signed-off", "agent-pr-eval-passed")
        self.assertEqual((said, acts), ([], []))
        said, acts, left = settle("agent-pr-ready", *seats, "agent-pr-signed-off", "agent-pr-eval-passed", "agent-pr-changes-requested")
        self.assertEqual(left, ["agent-pr-changes-requested", "agent-pr-ready"])
        self.assertEqual(len(acts), 4)
        said, acts, left = settle("agent-pr-ready", "agent-pr-signed-off-claude", "agent-pr-eval-skipped")
        self.assertEqual((acts, left), ([("DELETE", "agent-pr-eval-skipped")], ["agent-pr-ready", "agent-pr-signed-off-claude"]))
        said, acts, left = settle("agent-pr-ready", *seats, "agent-pr-signed-off", "agent-pr-eval-passed", "agent-pr-approved")
        self.assertEqual(acts, [])

    def test_one_final_eval_at_a_time_because_they_share_staging(self):
        signed = ["agent-pr-ready", "agent-pr-signed-off"]
        items = [item(5, *signed, pull_request=True), item(6, *signed, pull_request=True), item(7, "agent-pr-changes-requested", pull_request=True)]
        steps = {d["ref"]: (d["routine"], d["action"], d["why"]) for d in lead.decide(items, [], CONFIG)}
        self.assertEqual(steps[f"{REPO}#5"][:2], ("Final eval", "start"))
        self.assertEqual(steps[f"{REPO}#6"], ("Final eval", "queued", "another final eval is running, and they share one staging"))
        self.assertEqual(steps[f"{REPO}#7"][:2], ("Fix", "start"))
        live = [ended(f"{REPO}#9", "builder", "Final eval", [], lead.LIVE)]
        steps = {d["ref"]: d["action"] for d in lead.decide(items[:1], live, CONFIG)}
        self.assertEqual(steps[f"{REPO}#5"], "queued")

    def test_final_evals_go_in_the_order_they_became_ready_and_the_line_survives_a_restart(self):
        signed = ["agent-pr-ready", "agent-pr-signed-off"]
        self.addCleanup(lambda: lead.IN_LINE.update(since={}))
        lead.note_the_line([item(6, *signed, pull_request=True), item(1, "agent-brief")], self.config)
        first = lead.load_marks("line.json")
        self.assertEqual(list(first), [f"{REPO}#6"])
        lead.save_marks("line.json", {f"{REPO}#6": "2026-12-22T10:00:00Z"})
        items = [item(5, *signed, pull_request=True), item(6, *signed, pull_request=True)]
        lead.IN_LINE["since"] = {}
        lead.note_the_line(items, self.config)
        self.assertEqual(lead.load_marks("line.json")[f"{REPO}#6"], "2026-12-22T10:00:00Z")
        steps = {d["ref"]: d["action"] for d in lead.decide(items, [], self.config)}
        self.assertEqual(steps, {f"{REPO}#6": "start", f"{REPO}#5": "queued"})
        lead.note_the_line(items[:1], self.config)
        self.assertEqual(list(lead.load_marks("line.json")), [f"{REPO}#5"])

    def test_the_pull_requests_of_one_piece_of_work_wait_for_each_other_and_are_evaluated_together(self):
        signed = ["agent-pr-ready", "agent-pr-signed-off-claude", "agent-pr-signed-off-gemini", "agent-pr-signed-off"]
        work = f"{REPO}#1"
        web_task = dict(item(5, *signed, pull_request=True), work=work)
        app_task = dict(item(6, "agent-pr-ready", "agent-pr-signed-off-claude", pull_request=True), work=work)
        other = dict(item(7, "agent-pr-ready", pull_request=True), work=f"{REPO}#2")
        steps = {d["ref"]: (d["routine"], d["action"], d["why"]) for d in lead.decide([web_task, app_task, other], [], CONFIG)}
        self.assertEqual(steps[f"{REPO}#5"], ("Final eval", "queued", "another pull request of this work is still in review, and they are evaluated together"))
        app_task["labels"] |= {"agent-pr-signed-off-gemini", "agent-pr-signed-off"}
        steps = {d["ref"]: (d["routine"], d["action"]) for d in lead.decide([web_task, app_task, other], [], CONFIG)}
        self.assertEqual((steps[f"{REPO}#5"], steps[f"{REPO}#6"]), (("Final eval", "start"), ("Final eval", "queued")))
        web_task["labels"].add("agent-pr-eval-passed")
        app_task["labels"].add("agent-pr-eval-passed")
        self.assertEqual([d["ref"] for d in lead.decide([web_task, app_task], [], CONFIG)], [])

    def test_changes_on_a_task_sends_its_plan_back_to_the_planner(self):
        self.config["commands"]["antigravity"] = ["true"]
        self.items[:] = [item(4, "agent-plan-ready", "agent-build-ready", has_open_pull_request=True)]
        self.comments = {REPO: [said(25, 4, "/changes I need a flow diagram for this")]}
        looked = self.look()
        self.assertEqual(self.acts[:2], [("POST", "issues/4/labels", [("labels[]", "agent-plan-changes-requested")]),
                                         ("DELETE", "issues/4/labels/agent-build-ready", [])])
        self.assertIn(f"started planner on {REPO}#4: Revise the plan", looked)

    def test_a_command_that_does_not_apply_gets_a_confused_face_and_a_reply(self):
        self.comments = {REPO: [said(24, 1, "/approve")]}
        self.look_and_start_nobody()
        self.assertEqual(self.acts[0], ("POST", "issues/comments/24/reactions", [("content", "confused")]))
        method, path, fields = self.acts[1]
        self.assertEqual((method, path), ("POST", "issues/1/comments"))
        self.assertEqual(fields[0][1], "`/approve` doesn't apply here as the labels stand. It works on a task that is queued or proposed "
                                       "for clearing, or on a pull request that is signed off and has passed its final eval, or on a signed-off pull request "
                                       "whose final eval left something unproven.")
        self.assertEqual(len(self.acts), 2)

    def test_a_word_that_is_nearly_a_command_gets_a_reply_naming_the_command_and_changes_nothing(self):
        self.comments = {REPO: [said(27, 2, "/approved")]}
        self.look_and_start_nobody()
        self.assertEqual(self.acts, [
            ("POST", "issues/comments/27/reactions", [("content", "confused")]),
            ("POST", "issues/2/comments", [("body", "`/approved` isn't a command, so nothing changed. Did you mean `/approve`? Comment it to go on.")])])
        self.acts.clear()
        self.look_and_start_nobody()
        self.assertEqual(self.acts, [], "it is answered once")

    def test_a_slash_word_that_is_no_slip_of_a_command_is_left_alone(self):
        self.comments = {REPO: [said(28, 2, "/shrug not sure about this"), said(29, 2, "/approved", by="hq-agent")]}
        self.look_and_start_nobody()
        self.assertEqual(self.acts, [], "a word far from every command, and an agent's own comment, get no reply")

    def test_a_refused_command_says_everywhere_it_does_work(self):
        self.comments = {REPO: [said(26, 1, "/changes not this")]}
        self.look_and_start_nobody()
        self.assertEqual(self.acts[-1][2][0][1], "`/changes` doesn't apply here as the labels stand. It works on a task whose plan "
                                                 "is written, or on a pull request that is in review, signed off or approved.")

    def test_only_a_person_s_new_command_on_an_open_task_is_obeyed(self):
        self.comments = {REPO: [said(31, 2, "/approve", by="hq-agent"), said(32, 2, "/approve", by="hq-dev-agent"),
                                said(33, 2, "/approve", by="linear[bot]"), said(34, 2, "/approve", reacted=True),
                                said(35, 99, "/approve"), said(36, 2, "please /approve"), said(37, 2, "/usr/bin is gone"),
                                said(38, 2, "> /approve\nagreed")]}
        self.assertEqual(self.look_and_start_nobody(), "")
        self.assertEqual(self.acts, [])
        self.comments = {REPO: [said(39, 2, "/approve")]}
        self.look("--no-lead")
        self.assertEqual(self.acts, [])

    def test_a_label_github_refuses_is_reported_on_the_comment(self):
        self.refuse = "issues/2/labels"
        self.comments = {REPO: [said(41, 2, "/approve")]}
        looked = self.look_and_start_nobody()
        self.assertEqual([act[1] for act in self.acts], ["issues/2/labels", "issues/comments/41/reactions", "issues/2/comments"])
        self.assertEqual(self.acts[1][2], [("content", "confused")])
        self.assertIn("could not set labels", self.acts[2][2][0][1])
        self.assertNotIn("started planner", looked)

    def test_retry_on_a_task_that_lost_its_section_lets_the_final_evals_go_on_without_it(self):
        brief = dict(item(60, *SHIPPED), sub_issues=1, work=f"{REPO}#60")
        task = dict(item(61, "agent-plan-ready", "agent-build-ready"), work=f"{REPO}#60", parent=f"{REPO}#60")
        self.items[:] = [brief, task]
        lead.save_marks("orders.json", {f"{REPO}#61": {"brief": f"{REPO}#60"}})
        self.look_and_start_nobody()
        self.assertEqual(lead.load_marks("orders.json"), {f"{REPO}#61": {"brief": f"{REPO}#60"}})
        self.comments = {REPO: [said(40, 61, "/retry it was dropped on purpose")]}
        looked = self.look_and_start_nobody()
        self.assertIn(f"/retry on {REPO}#61 by a-founder: done", looked)
        self.assertIn(("POST", "issues/comments/40/reactions", [("content", "+1")]), self.acts)
        self.assertEqual(lead.load_marks("orders.json"), {})

    def test_retry_lets_a_stuck_step_run_again(self):
        self.config["commands"]["claude"] = ["sh", "-c", "exit 3"]
        self.comments = {REPO: [said(51, 1, "/retry")]}
        self.look()
        self.wait_for_end()
        self.assertEqual(self.acts[0], ("POST", "issues/comments/51/reactions", [("content", "confused")]))
        self.assertEqual(self.acts[1][2], [("body", "Nothing here is stuck.")])
        self.look()
        self.wait_for_end()
        self.assertEqual(lead.waiting(self.config)[1][0]["action"], "stuck")
        time.sleep(1.1)
        self.comments = {REPO: [said(51, 1, "/retry"), said(52, 1, "/retry")]}
        self.config["commands"]["lead"] = ["true"]
        looked = self.look()
        self.assertIn(f"/retry on {REPO}#1 by a-founder: done", looked)
        self.assertIn(f"started product owner on {REPO}#1", looked)
        self.assertEqual(self.acts[2:], [("POST", "issues/comments/52/reactions", [("content", "+1")])])
        self.assertEqual(len(self.wait_for_end()), 3)

    def company(self):
        brief = dict(item(1, "agent-brief", "agent-task", "agent-task-approved"), sub_issues=1, work=f"{REPO}#1")
        task = dict(item(4, "agent-plan-ready", "agent-plan-changes-requested"), work=f"{REPO}#1")
        pull = dict(item(5, "agent-pr-ready", "agent-pr-signed-off", "agent-pr-eval-passed", pull_request=True), work=f"{REPO}#1")
        queued = dict(item(2, "agent-brief", "agent-task", "agent-task-up-next"), work=f"{REPO}#2")
        other = dict(item(9, "bug"), work=f"{REPO}#9")
        return [brief, task, pull, queued, other]

    def test_the_panel_s_file_describes_what_waits_each_brief_and_what_needs_attention(self):
        items = self.company()
        lead.save_session("planner--your-org-product-web-1", {"role": "planner", "work": f"{REPO}#1", "terminal": "planner-1-aaaa"})
        lead.save_session("plan-reviewer--your-org-product-web-1", {"role": "plan-reviewer", "work": f"{REPO}#1", "terminal": None})
        runs = [dict(ended(f"{REPO}#4", "plan-reviewer", "Plan review", ["agent-plan-ready"]), id="r1", work=f"{REPO}#1", exit=0),
                dict(ended(f"{REPO}#4", "planner", "Revise the plan", [], lead.LIVE), id="r2", work=f"{REPO}#1", state="blocked"),
                dict(ended(f"{REPO}#5", "build-reviewer", "Code review", [], lead.LIVE), id="r3", work=f"{REPO}#1", state="working"),
                dict(ended(f"{REPO}#9", "builder", "Build", [], lead.DIED), id="r4", work=f"{REPO}#9")]
        state = lead.company_state(items, lead.decide(items, runs, self.config), runs, self.config)
        self.assertEqual([(w["title"], w["what"], w.get("terminal")) for w in state["waiting"]],
                         [("Title 1", "The planner is asking you something. Answer in its tab.", "planner-1-aaaa"),
                          ("Title 5", "Approve the merge: comment /approve. Its final eval passed · product-web#5", None),
                          ("Title 2", "Approve the task: comment /approve · product-web#2", None)])
        first, second = state["briefs"]
        self.assertEqual((first["short"], first["stage"], first["space"]), ("product-web#1", "In progress", "hq-your-org-product-web-1"))
        self.assertEqual([(p["short"], p["kind"], p["stage"]) for p in first["parts"]],
                         [("product-web#4", "task", "Plan sent back"), ("product-web#5", "pull request", "Final eval passed. Waits for your approval")])
        self.assertEqual([(r["role"], r["state"], r["live"], r["routine"], r["terminal"]) for r in first["roles"]],
                         [("Planner", "blocked", True, "Revise the plan", "planner-1-aaaa"), ("Plan reviewer", "asleep", False, "Plan review", None),
                          ("Build reviewer (Claude)", "working", True, "Code review", None)])
        self.assertEqual((second["short"], second["stage"], second["roles"], second["parts"]), ("product-web#2", "Waits for your approval", [], []))
        self.assertEqual((first["waits"], second["waits"]), (2, 1))
        approvals = [(w["repo"], w["number"], w["command"], w["work"]) for w in state["waiting"] if w.get("command")]
        self.assertEqual(approvals, [(REPO, 5, "approve", f"{REPO}#1"), (REPO, 2, "approve", f"{REPO}#2")])
        self.assertNotIn("command", state["waiting"][0])
        self.assertEqual([(a["role"], a["short"], a["what"]) for a in state["attention"]], [("Builder", "product-web#9", "the run died without finishing")])
        self.assertEqual(json.loads(json.dumps(state)), state)

    def test_the_panel_s_file_is_rewritten_only_when_something_changed(self):
        lead.WROTE.update(body=None, at=0.0)
        lead.write_state(self.config)
        self.assertFalse((lead.STATE / "state.json").exists())
        self.look("--no-lead")
        path = lead.STATE / "state.json"
        first = json.loads(path.read_text())
        self.assertEqual(([b["short"] for b in first["briefs"]], first["attention"]), (["product-web#1"], []))
        self.assertRegex(first["written_at"], r"^20\d\d-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        path.write_text("untouched")
        lead.write_state(self.config)
        self.assertEqual(path.read_text(), "untouched")
        lead.SEEN["items"][0]["labels"] = {"agent-brief", "agent-task"}
        lead.write_state(self.config)
        self.assertEqual(json.loads(path.read_text())["briefs"][0]["stage"], "Queued")
        path.write_text("untouched")
        lead.WROTE["at"] -= 40
        lead.write_state(self.config)
        self.assertIn("written_at", json.loads(path.read_text()))

    def test_the_page_is_drawn_from_the_last_look_without_reading_github_again(self):
        self.look("--no-lead")
        reads = []
        lead.read_items = lambda repos: reads.append(repos) or []
        page = lead.render_page(lead.SEEN["items"], lead.decide(lead.SEEN["items"], lead.load_runs(), self.config), lead.load_runs(), self.config)
        self.assertIn("starting now", page)
        self.assertEqual(reads, [])

    def test_waiting_for_a_change_ends_early_when_a_run_finishes_or_github_changes(self):
        saved = (lead.changed_since, lead.repos_in_scope)
        lead.repos_in_scope = lambda: [REPO]
        quick = dict(self.config, lead_check_minutes=1, look_every_seconds=0)
        try:
            lead.changed_since = lambda repo, since: False
            lead.STATE.mkdir(parents=True, exist_ok=True)
            (lead.STATE / "check-now").touch()
            began = time.time()
            lead.wait_for_change(quick, lead.stamp())
            self.assertLess(time.time() - began, 3)
            self.assertFalse((lead.STATE / "check-now").exists())
            asked = []
            lead.changed_since = lambda repo, since: asked.append((repo, since)) or True
            began = time.time()
            lead.wait_for_change(quick, "2026-12-22T00:00:00Z")
            self.assertLess(time.time() - began, 4)
            self.assertEqual(asked, [(REPO, "2026-12-22T00:00:00Z")])
            lead.changed_since = lambda repo, since: False
            lead.CHECKS_WAIT[f"{REPO}#5"] = (REPO, "a54c672ebb25")
            self.checks = {"failed": ["CI"], "running": ["Lint"], "passed": 0}
            now_checks = dict(quick, sign_off=dict(quick["sign_off"], checks=dict(quick["sign_off"]["checks"], look_every_seconds=0)))
            began = time.time()
            lead.wait_for_change(now_checks, lead.stamp())
            self.assertLess(time.time() - began, 4)
            for self.checks in ({"failed": [], "running": [], "passed": 1}, {"unreadable": "refused"}):
                began = time.time()
                lead.wait_for_change(now_checks, lead.stamp())
                self.assertLess(time.time() - began, 4)
            self.checks = {"failed": [], "running": ["Lint"], "passed": 0}
            began = time.time()
            lead.wait_for_change(dict(now_checks, lead_check_minutes=0.05), lead.stamp())
            self.assertGreaterEqual(time.time() - began, 2.5)
        finally:
            lead.changed_since, lead.repos_in_scope = saved

    def test_start_refuses_what_the_table_does_not_name(self):
        code, said = self.call(lead.cmd_start, f"{REPO}#2")
        self.assertEqual(code, 1)
        self.assertIn("starts nobody", said)
        self.assertEqual(lead.load_runs(), [])

    def test_a_failing_program_is_tried_twice_and_then_stuck(self):
        self.config["commands"]["claude"] = ["sh", "-c", "exit 7"]
        for _ in range(2):
            self.assertEqual(self.call(lead.cmd_start, f"{REPO}#1")[0], 0)
            self.assertEqual(self.wait_for_end()[-1]["exit"], 7)
        code, said = self.call(lead.cmd_start, f"{REPO}#1")
        self.assertEqual(code, 1)
        self.assertIn("stuck", said)

    def test_a_program_that_is_not_installed_is_recorded_not_lost(self):
        self.config["commands"]["claude"] = ["no-such-program-here"]
        self.call(lead.cmd_start, f"{REPO}#1")
        run = self.wait_for_end()[0]
        self.assertEqual(run["exit"], 1)
        self.assertIn("could not go on", (pathlib.Path(run["folder"]) / "log.txt").read_text())

    def test_the_page_shows_each_section_and_escapes_titles(self):
        self.items[1]["title"] = "<script>alert(1)</script>"
        self.call(lead.cmd_start, f"{REPO}#1")
        self.wait_for_end()
        items, decisions = lead.waiting(self.config)
        page = lead.render_page(items, decisions, lead.load_runs(), self.config)
        for text in ("Running now", "Waiting on you", "Approve the task", "Needs attention", "Recent runs", "finished", "has not checked yet"):
            self.assertIn(text, page)
        self.assertNotIn("<script>alert", page)

    def test_output_is_shown_as_steps_a_person_can_follow(self):
        events = [
            {"type": "system", "subtype": "init", "session_id": "abc"},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "I'll read my job file."},
                                                          {"type": "tool_use", "name": "Read", "input": {"file_path": "agent-hq/AGENTS.md"}}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "content": [{"type": "text", "text": "# AGENTS\n" + "x" * 500}]}]}},
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": "gh issue view 1"}}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "is_error": True, "content": "not found"}]}},
            {"type": "result", "is_error": False, "duration_ms": 90000, "result": "Sent back."},
        ]
        shown = lead.readable("\n".join(json.dumps(e) for e in events) + "\nplain line from another program\n[1, 2]")
        self.assertIn("I'll read my job file.", shown)
        self.assertIn('  > Read: {"file_path": "agent-hq/AGENTS.md"}', shown)
        self.assertIn("  > Bash: ", shown)
        self.assertIn("failed: not found", shown)
        self.assertIn("--- finished after 1.5 min ---", shown)
        self.assertIn("plain line from another program", shown)
        self.assertNotIn("x" * 200, shown)
        self.assertNotIn("session_id", shown)
        self.assertEqual(lead.readable(""), "no output yet")

    def test_antigravity_output_is_shown_as_steps_too(self):
        events = [
            {"event": "init", "conversation_id": "c1", "init": {"cwd": "/x", "tools": ["run_command"]}},
            {"event": "step_update", "step_update": {"step_index": 1, "state": "ACTIVE", "step_type": "agent_response", "text_delta": "Reading "}},
            {"event": "step_update", "step_update": {"step_index": 1, "state": "DONE", "step_type": "agent_response", "text_delta": "the brief."}},
            {"event": "step_update", "step_update": {"step_index": 2, "state": "DONE", "step_type": "tool", "tool_name": "run_command",
                                                     "tool_info": {"command": "gh issue view 1120"}}},
            {"event": "result", "result": {"status": "SUCCESS", "response": "Plan posted.", "duration_seconds": 120}},
        ]
        shown = lead.readable("Cloning into 'product-app'...\n" + "\n".join(json.dumps(e) for e in events))
        self.assertIn("Cloning into 'product-app'...", shown)
        self.assertIn("Reading the brief.", shown)
        self.assertIn('  > run_command: {"command": "gh issue view 1120"}', shown)
        self.assertIn("--- finished after 2.0 min ---", shown)

    def test_a_run_that_was_denied_permission_is_not_shown_as_a_clean_finish(self):
        denied = 'jetski: no output produced — a tool required the "command" permission that headless mode cannot prompt for, so it was auto-denied.'
        self.config["commands"]["claude"] = ["sh", "-c", f"echo '{denied}' >&2; exit 0"]
        self.call(lead.cmd_start, f"{REPO}#1")
        run = self.wait_for_end()[0]
        self.assertEqual(run["exit"], 0)
        self.assertIn("denied permission", run["trouble"])
        items, decisions = lead.waiting(self.config)
        self.assertIn("a tool was denied permission", lead.render_page(items, decisions, lead.load_runs(), self.config))
        self.assertEqual(lead.trouble_in(json.dumps({"event": "result", "result": {"status": "ERROR", "error": "x"}})), "the agent ended as ERROR")
        self.assertIsNone(lead.trouble_in(json.dumps({"event": "result", "result": {"status": "SUCCESS"}})))

    def test_a_repo_with_a_working_branch_is_fetched_on_it_and_the_run_is_told(self):
        self.config["work_from"] = {REPO: "feat/working"}
        self.config["fetch_repo"] = ["sh", "-c", 'printf "%s " "$@" > fetched', "fetch", "{repo}", "--"]
        self.config["commands"]["claude"] = ["sh", "-c", 'printf "%s" "$1" > got', "run", "{prompt}"]
        self.call(lead.cmd_start, f"{REPO}#1")
        folder = pathlib.Path(self.wait_for_end()[0]["folder"])
        self.assertEqual((folder / "fetched").read_text().split(), [REPO, "--", "--branch", "feat/working"])
        self.assertIn("Branch: feat/working.", (folder / "got").read_text())

    def test_waiting_never_prints_a_title(self):
        code, said = self.call(lead.cmd_waiting)
        self.assertIn(f"start    {REPO}#1", said)
        self.assertNotIn("Title", said)


FAKE_HC = r'''#!/bin/sh
# A stand-in for hc. It records each call and answers from files a test prepares.
# Two calls at once never take the same prepared answer.
printf '%s\n' "$*" >> "$FAKE_HC/calls"
next() {
  until mkdir "$FAKE_HC/$1.taking" 2>/dev/null; do sleep 0.01; done
  line=$(head -n 1 "$FAKE_HC/$1" 2>/dev/null)
  if [ -n "$line" ]; then tail -n +2 "$FAKE_HC/$1" > "$FAKE_HC/$1.rest"; mv "$FAKE_HC/$1.rest" "$FAKE_HC/$1"; else line=$2; fi
  rmdir "$FAKE_HC/$1.taking"
  case "$line" in FAIL*) echo "${line#FAIL }" >&2; exit 1;; esac
  printf '%s\n' "$line"
}
case "$1" in
  server) echo '{"version":"1.0.0","live":1}';;
  run) next runs '{"address":"t7","name":"x","state":"live","status":null,"reported":false}';;
  get) next gets '{"address":"t7","state":"live","status":{"state":"idle","app":"claude"},"reported":true}';;
  send) for last; do :; done; printf '%s' "$last" > "$FAKE_HC/prompt"
        next sends '{"started":true,"status":"idle","turn":1,"wait":{"ended":true,"reason":"status","status":"done","terminal":"t7","turn":1}}';;
  wait) next waits '{"ended":true,"reason":"status","status":"done","terminal":"t7","turn":1}';;
  read) next reads '{"complete":true,"how":"screen","text":"Plan posted on the task."}';;
  *) echo '{}';;
esac
'''
GET_BLOCKED = '{"address":"t7","state":"live","status":{"state":"blocked","kind":"permission"},"reported":true}'
GET_WORKING = '{"address":"t7","state":"live","status":{"state":"working"},"reported":true}'
SEND_BLOCKED = '{"started":true,"status":"idle","turn":1,"wait":{"ended":true,"reason":"status","status":"blocked","terminal":"t7","turn":1}}'


class Herdr(unittest.TestCase):
    def setUp(self):
        import os
        self.folder = tempfile.TemporaryDirectory()
        root = pathlib.Path(self.folder.name)
        (root / "bin").mkdir()
        (root / "fake").mkdir()
        self.fake = root / "fake"
        program = root / "bin" / "hc"
        program.write_text(FAKE_HC)
        program.chmod(0o755)
        self.before = (lead.STATE, lead.read_items, dict(os.environ), lead.PAUSE, lead.read_comments, lead.read_reviews, lead.pull_state,
                       lead.issue_state)
        self.closed = set()
        lead.issue_state = lambda repo, number: "closed" if int(number) in self.closed else None
        lead.pull_state = lambda repo, number: None
        lead.read_comments = lambda repos, config: {}
        lead.read_reviews = lambda items, config: {}
        lead.STATE, lead.PAUSE = root / "state", 0.05
        os.environ.update(PATH=f"{root / 'bin'}:{os.environ['PATH']}", FAKE_HC=str(self.fake), AGENT_HQ_PAUSE="0.05")
        os.environ.pop("GH_TOKEN", None)
        self.items = [item(1, "agent-brief"), item(3, "agent-task", "agent-task-approved")]
        lead.read_items = lambda repos: [dict(i) for i in self.items]
        stand_in_for_sub_issues(self)
        self.agy_settings = root / "agy" / "settings.json"
        trusted = {"file": str(self.agy_settings), "list": "trustedWorkspaces"}
        self.config = dict(CONFIG, fetch_repo=["true"],
                           herdr=dict(CONFIG["herdr"], antigravity=dict(CONFIG["herdr"]["antigravity"], trusted_folders=trusted)))

    def tearDown(self):
        import os
        lead.STATE, lead.read_items, lead.PAUSE, lead.read_comments = self.before[0], self.before[1], self.before[3], self.before[4]
        lead.read_reviews, lead.pull_state, lead.issue_state = self.before[5], self.before[6], self.before[7]
        os.environ.clear()
        os.environ.update(self.before[2])
        let_runs_finish()
        self.folder.cleanup()

    def start(self, ref):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = lead.cmd_start(ref, self.config)
        self.assertEqual(code, 0, out.getvalue())
        for _ in range(200):
            runs = lead.load_runs()
            if runs and all(run["status"] != lead.LIVE for run in runs):
                return runs[-1], pathlib.Path(runs[-1]["folder"])
            time.sleep(0.05)
        self.fail("the run did not end")

    def place(self, role, number):
        return lead.STATE / "sessions" / f"{role}--your-org-product-web-{number}"

    def session(self, role, number):
        return lead.load_session(f"{role}--your-org-product-web-{number}")

    def calls(self, command=None):
        calls = (self.fake / "calls").read_text().splitlines()
        return [call for call in calls if command is None or call.split()[:1] == [command]]

    def test_a_run_opens_a_terminal_starts_the_agent_and_gives_it_the_task(self):
        accounts = lead.STATE / "accounts"
        accounts.mkdir(parents=True)
        (accounts / "hq-agent.env").write_text("GH_TOKEN=agent-token-123456\n")
        run, folder = self.start(f"{REPO}#1")
        self.assertEqual((run["status"], run["exit"], run["state"]), (lead.DONE, 0, "done"))
        started = self.calls("run")[0]
        self.assertRegex(started, rf"^run --json --bg --keep --name (product-owner-1-[0-9a-f]{{4}}) --cwd {self.place('product-owner', 1)} --no-parent "
                                  r"--label hq=run --label role=product-owner --label task=product-web#1 "
                                  r"--label herdr.space=hq-your-org-product-web-1 --label herdr.tab=\1 -- ")
        spec = json.loads((folder / "run.json").read_text())
        self.assertEqual((spec["space"], spec["tab_name"]), ({"id": "hq-your-org-product-web-1", "name": "Title 1 - product-web#1"}, "Product owner"))
        kept = self.session("product-owner", 1)
        self.assertRegex(kept["id"], r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
        self.assertTrue(started.endswith(f"_as {lead.STATE} hq-agent GH_TOKEN,LINEAR_API_KEY -- claude --permission-mode auto --session-id {kept['id']}"))
        self.assertEqual((kept["role"], kept["work"], kept["terminal"], kept["begun"]),
                         ("product-owner", f"{REPO}#1", spec["name"], True))
        self.assertTrue((self.place("product-owner", 1) / "agent-hq" / "AGENTS.md").exists())
        self.assertNotIn("agent-token-123456", (self.fake / "calls").read_text())
        prompt = (self.fake / "prompt").read_text()
        self.assertIn("You are the product owner at the company.", prompt)
        self.assertIn("Run this routine: Review a brief.", prompt)
        self.assertIn(f"Task: https://github.com/{REPO}/issues/1", prompt)
        self.assertIn("Plan posted on the task.", (folder / "log.txt").read_text())
        for path in folder.iterdir():
            if path.is_file():
                self.assertNotIn("agent-token-123456", path.read_text(), path.name)
        self.assertFalse((folder / "herdr.json").exists())

    def test_the_next_step_on_the_same_work_goes_to_the_terminal_the_session_left_open(self):
        self.start(f"{REPO}#1")
        run, folder = self.start(f"{REPO}#1")
        self.assertEqual((run["exit"], len(self.calls("run")), len(self.calls("send"))), (0, 1, 2))
        prompt = (self.fake / "prompt").read_text()
        self.assertEqual(prompt, "Continue on this piece of work. Routine: Review a brief.\n"
                                 "Read what is new on the task, and fetch the repo, before you act. "
                                 "Read your job file again only if you no longer have it.\n"
                                 f"Task: https://github.com/{REPO}/issues/1\n")
        self.assertIn("the session's terminal is still open", (folder / "log.txt").read_text())
        self.assertEqual(self.calls("send")[1].split()[5], self.session("product-owner", 1)["terminal"])

    def test_a_later_step_is_not_told_its_branch_again_and_still_gets_the_comments_to_answer(self):
        self.config["work_from"] = {REPO: "feat/next"}
        first = lead.prompt_for("planner", "Plan", "https://x/1", self.config, "feat/next")
        again = lead.prompt_for("planner", "Plan", "https://x/1", self.config, "feat/next", "Comments to answer: https://x/1#c2", again=True)
        self.assertIn("Branch: feat/next.", first)
        self.assertEqual(again.splitlines()[2:], ["Task: https://x/1", "Comments to answer: https://x/1#c2"])

    def test_a_card_from_linear_is_shaped_in_a_session_of_its_own_with_no_repo_fetched(self):
        self.items[:] = [capture("AGT", 31, "agent-shape")]
        self.config["fetch_repo"] = ["false"]
        run, folder = self.start("linear/AGT#31")
        self.assertEqual((run["role"], run["routine"], run["exit"], run["work"]), ("feature-owner", "Shape a brief", 0, "linear/AGT#31"))
        spec = json.loads((folder / "run.json").read_text())
        self.assertEqual((spec["fetch"], spec["gets"]), (None, ["GH_TOKEN", "LINEAR_API_KEY"]))
        self.assertEqual((spec["space"], spec["tab_name"]), ({"id": "hq-linear-agt-31", "name": "Capture 31 - AGT#31"}, "Feature owner"))
        prompt = (self.fake / "prompt").read_text()
        self.assertIn("Run this routine: Shape a brief.", prompt)
        self.assertIn("Task: https://linear.app/x/issue/AGT-31\n", prompt)
        place = lead.STATE / "sessions" / "feature-owner--linear-AGT-31"
        self.assertTrue(place.exists())
        lead.SEEN["intake"] = None
        lead.tidy_sessions([], self.config)
        self.assertTrue(place.exists())
        lead.SEEN["intake"] = []
        lead.tidy_sessions([], self.config)
        self.assertFalse(place.exists())

    def test_a_session_is_told_to_read_its_job_again_when_the_job_has_changed(self):
        self.start(f"{REPO}#1")
        mark = self.session("product-owner", 1)["rules"]
        self.assertEqual(mark, lead.rules_mark("product-owner", self.config))
        self.start(f"{REPO}#1")
        self.assertNotIn("have changed since your last turn", (self.fake / "prompt").read_text())
        slug = "product-owner--your-org-product-web-1"
        lead.save_session(slug, dict(lead.load_session(slug), rules="an-older-mark"))
        self.items[0]["labels"] = {"agent-brief", "bug"}
        run, folder = self.start(f"{REPO}#1")
        self.assertEqual((self.fake / "prompt").read_text().splitlines()[:2],
                         ["Continue on this piece of work. Routine: Review a brief.",
                          "Your rules or your job have changed since your last turn. Read agent-hq/AGENTS.md, your job file and its workflow again first."])
        self.assertIn("it is told to read them again", (folder / "log.txt").read_text())
        self.assertEqual(self.session("product-owner", 1)["rules"], mark)
        self.assertNotEqual(lead.rules_mark("product-owner", self.config), lead.rules_mark("planner", self.config))

    def test_a_session_whose_terminal_is_gone_is_resumed_in_a_new_one(self):
        self.start(f"{REPO}#1")
        before = self.session("product-owner", 1)
        (self.fake / "gets").write_text("FAIL no terminal by that name\n")
        run, folder = self.start(f"{REPO}#1")
        self.assertEqual((run["exit"], len(self.calls("run"))), (0, 2))
        self.assertTrue(self.calls("run")[1].endswith(f"-- claude --permission-mode auto --resume {before['id']}"))
        self.assertIn(f"--cwd {self.place('product-owner', 1)} ", self.calls("run")[1])
        after = self.session("product-owner", 1)
        self.assertEqual(after["id"], before["id"])
        self.assertNotEqual(after["terminal"], before["terminal"])
        self.assertTrue((self.fake / "prompt").read_text().startswith("Continue on this piece of work. Routine: Review a brief.\n"))
        self.assertIn("resumed the session in a new terminal", (folder / "log.txt").read_text())

    def test_a_session_that_cannot_be_resumed_starts_again_with_the_full_prompt(self):
        self.start(f"{REPO}#1")
        before = self.session("product-owner", 1)
        (self.fake / "gets").write_text('FAIL no terminal by that name\n{"address":"t8","state":"finished","status":null}\n')
        run, folder = self.start(f"{REPO}#1")
        self.assertEqual((run["exit"], len(self.calls("run"))), (0, 3))
        after = self.session("product-owner", 1)
        self.assertNotEqual(after["id"], before["id"])
        self.assertTrue(self.calls("run")[2].endswith(f"-- claude --permission-mode auto --session-id {after['id']}"))
        self.assertTrue(after["terminal"].endswith("-2"))
        self.assertTrue((self.fake / "prompt").read_text().startswith("You are the product owner at the company."))
        self.assertIn("the session could not be resumed: starting a new one", (folder / "log.txt").read_text())

    def test_google_s_agent_keeps_its_terminal_and_starts_afresh_only_when_it_is_gone(self):
        self.start(f"{REPO}#3")
        self.start(f"{REPO}#3")
        self.assertEqual(len(self.calls("run")), 1)
        self.assertTrue((self.fake / "prompt").read_text().startswith("Continue on this piece of work. Routine: Plan.\n"))
        (self.fake / "gets").write_text("FAIL no terminal by that name\n")
        self.items[1]["labels"] = {"agent-task", "agent-task-approved", "bug"}
        self.start(f"{REPO}#3")
        self.assertEqual(len(self.calls("run")), 2)
        self.assertTrue(self.calls("run")[1].endswith("-- agy --dangerously-skip-permissions"))
        self.assertTrue((self.fake / "prompt").read_text().startswith("You are the planner at the company."))

    def test_a_pull_request_joins_the_session_of_the_issue_it_closes(self):
        self.items[:] = [item(3, "agent-task", "agent-task-approved", "agent-plan-ready", "agent-build-ready")]
        run, _ = self.start(f"{REPO}#3")
        self.assertEqual((run["role"], run["work"]), ("builder", f"{REPO}#3"))
        self.items[:] = [dict(item(3, "agent-task", "agent-task-approved", "agent-plan-ready", "agent-build-ready", has_open_pull_request=True)),
                         dict(item(5, "agent-pr-changes-requested", pull_request=True), work=f"{REPO}#3")]
        run, _ = self.start(f"{REPO}#5")
        self.assertEqual((run["routine"], run["work"], len(self.calls("run"))), ("Fix", f"{REPO}#3", 1))
        spec = json.loads((pathlib.Path(run["folder"]) / "run.json").read_text())
        self.assertEqual((spec["space"], spec["tab_name"]), ({"id": "hq-your-org-product-web-3", "name": "Title 3 - product-web#3"}, "Builder"))
        self.assertIn(f"--cwd {self.place('builder', 3)} ", self.calls("run")[0])
        self.assertTrue((self.fake / "prompt").read_text().startswith("Continue on this piece of work. Routine: Fix.\n"))
        self.assertIn(f"Task: https://github.com/{REPO}/issues/5\n", (self.fake / "prompt").read_text())

    def idle_for(self, role, number, minutes):
        slug = f"{role}--your-org-product-web-{number}"
        lead.save_session(slug, dict(lead.load_session(slug), used_at=lead.stamp(lead.now() - __import__("datetime").timedelta(minutes=minutes))))

    def test_a_role_keeps_its_terminal_while_it_is_in_the_loop_and_leaves_once_it_is_out(self):
        self.start(f"{REPO}#1")
        self.start(f"{REPO}#3")
        claude, google = self.session("product-owner", 1)["terminal"], self.session("planner", 3)["terminal"]
        self.idle_for("product-owner", 1, 600)
        self.idle_for("planner", 3, 600)
        lead.tidy_sessions(self.items, self.config)
        self.assertEqual(self.calls("kill"), [])
        self.items[0]["labels"] = {"agent-brief", "agent-task", "agent-task-approved"}
        self.items[1]["labels"] = {"agent-plan-ready", "agent-build-ready"}
        self.idle_for("product-owner", 1, 5)
        lead.tidy_sessions(self.items, self.config)
        self.assertEqual(self.calls("kill"), [])
        self.idle_for("product-owner", 1, 11)
        lead.tidy_sessions(self.items, self.config)
        self.assertEqual((self.calls("kill"), self.calls("rm")), ([f"kill --json {claude}"], [f"rm --json {claude}"]))
        self.assertEqual((self.session("product-owner", 1)["terminal"], self.session("planner", 3)["terminal"]), (None, google))
        self.assertTrue(self.place("product-owner", 1).exists())
        self.items[0]["labels"] = {"agent-brief"}
        self.start(f"{REPO}#1")
        self.assertRegex(self.calls("run")[-1], r"-- claude --permission-mode auto --resume [0-9a-f-]{36}$")

    def test_each_role_is_in_the_loop_for_its_own_phase_of_the_work(self):
        def loop(*items):
            work = f"{REPO}#1"
            listed = [dict(i, work=work) for i in items]
            return [role for role in ("product-owner", "feature-owner", "planner", "plan-reviewer", "builder", "build-reviewer", "build-reviewer-gemini")
                    if lead.in_the_loop(role, work, listed, CONFIG)]
        product, plan, build = ["product-owner", "feature-owner"], ["planner", "plan-reviewer"], ["builder", "build-reviewer", "build-reviewer-gemini"]
        approved = item(1, "agent-brief", "agent-task", "agent-task-approved")
        self.assertEqual(loop(item(1, "agent-brief")), product)
        self.assertEqual(loop(item(1, "agent-brief", "agent-task", "agent-task-up-next")), product)
        self.assertEqual(loop(approved), plan)
        self.assertEqual(loop(dict(approved, sub_issues=1), item(2, "agent-plan-ready")), plan)
        self.assertEqual(loop(dict(approved, sub_issues=1), item(2, "agent-plan-ready", "agent-build-ready")), build)
        self.assertEqual(loop(dict(approved, sub_issues=1), item(5, "agent-pr-ready", pull_request=True)), build)
        self.assertEqual(loop(dict(approved, sub_issues=1)), [])
        self.assertEqual(lead.in_the_loop("feature-owner", "linear/AGT#31", [capture("AGT", 31, "agent-shape")], CONFIG), True)
        self.assertEqual(lead.in_the_loop("feature-owner", f"{REPO}#9", [dict(item(1, "agent-brief"), work=f"{REPO}#1")], CONFIG), False)

    def test_a_brief_shaped_from_a_card_goes_on_in_the_card_s_session_and_space(self):
        self.items[:] = [capture("AGT", 31, "agent-shape")]
        self.start("linear/AGT#31")
        slug = "feature-owner--linear-AGT-31"
        terminal = lead.load_session(slug)["terminal"]
        (lead.STATE / "accounts").mkdir(parents=True, exist_ok=True)
        (lead.STATE / "accounts" / "hq-agent.env").write_text("GH_TOKEN=t\nLINEAR_API_KEY=lin-agent\n")
        notes, saved = [], lead.linear.ask
        lead.linear.ask = lambda query, variables=None, key=None: {"issue": {"comments": {"nodes": notes}}, "issues": {"nodes": []}}
        self.addCleanup(lambda: setattr(lead.linear, "ask", saved))
        self.items[:] = [item(7, "agent-brief")]
        lead.SEEN["intake"] = None
        self.assertEqual(lead.follow_cards(self.items, self.config), [])
        lead.SEEN["intake"] = []
        self.assertEqual(lead.follow_cards(self.items, self.config), [])
        notes[:] = [{"body": "A question", "createdAt": "2026-12-22T10:00:00Z"},
                    {"body": f"The brief is written: https://github.com/{REPO}/issues/7", "createdAt": "2026-12-22T10:05:00Z"}]
        self.assertEqual(lead.follow_cards(self.items, self.config), [f"the feature owner's session on AGT-31 goes on with {REPO}#7"])
        self.assertEqual((lead.load_session(slug)["work"], lead.origin_of(f"{REPO}#7"), lead.origin_of(f"{REPO}#8")), (f"{REPO}#7", "linear/AGT#31", f"{REPO}#8"))
        self.assertEqual(lead.follow_cards(self.items, self.config), [])
        lead.save_session(slug, dict(lead.load_session(slug), used_at=lead.stamp(lead.now() - __import__("datetime").timedelta(minutes=600))))
        lead.tidy_sessions(self.items, self.config)
        self.assertEqual((self.calls("kill"), lead.load_session(slug)["terminal"]), ([], terminal))
        run, folder = self.start(f"{REPO}#7")
        spec = json.loads((folder / "run.json").read_text())
        self.assertEqual((run["role"], spec["space"], spec["session"]["slug"]),
                         ("product-owner", {"id": "hq-linear-agt-31", "name": "Title 7 - product-web#7"}, "product-owner--linear-AGT-31"))
        self.items[0]["labels"] = {"agent-brief", "agent-brief-changes-requested"}
        run, folder = self.start(f"{REPO}#7")
        self.assertEqual((run["role"], run["routine"], len(self.calls("run"))), ("feature-owner", "Revise a brief", 2))
        self.assertIn("the session's terminal is still open", (folder / "log.txt").read_text())
        self.assertEqual(lead.load_session(slug)["work"], f"{REPO}#7")
        self.closed = {7}
        lead.tidy_sessions([], self.config)
        self.assertEqual((sorted(path.name for path in (lead.STATE / "sessions").iterdir()), lead.load_marks("moved.json")), ([], {}))

    def test_a_session_ends_with_its_folder_as_soon_as_its_work_is_confirmed_closed(self):
        self.agy_settings.parent.mkdir()
        self.agy_settings.write_text(json.dumps({"trustedWorkspaces": ["/somewhere/else"]}))
        self.start(f"{REPO}#3")
        name = self.session("planner", 3)["terminal"]
        self.assertEqual(json.loads(self.agy_settings.read_text())["trustedWorkspaces"], ["/somewhere/else", str(self.place("planner", 3))])
        lead.tidy_sessions([], self.config)
        self.assertTrue(self.place("planner", 3).exists())
        self.closed = {3}
        runs = lead.load_runs()
        lead.save_runs([dict(runs[0], status=lead.LIVE, pid=__import__("os").getpid())])
        (pathlib.Path(runs[0]["folder"]) / "exit").unlink()
        lead.tidy_sessions([], self.config)
        self.assertTrue(self.place("planner", 3).exists())
        lead.save_runs(runs)
        lead.tidy_sessions([], self.config)
        self.assertFalse(self.place("planner", 3).exists())
        self.assertEqual(self.session("planner", 3), {})
        self.assertEqual((self.calls("kill"), json.loads(self.agy_settings.read_text())["trustedWorkspaces"]),
                         ([f"kill --json {name}"], ["/somewhere/else"]))

    def test_a_merge_closes_the_task_then_the_brief_and_the_sessions_of_that_work_end_with_their_space(self):
        acts, before = [], (lead.act, lead.issue_facts, lead.sub_issues_of, lead.history_of, lead.LEAD["process"], lead.SEEN["items"])
        brief_labels = ("agent-brief", "agent-task", "agent-task-approved", "agent-brief-accepted")

        def act(doing, path, method="POST", fields=()):
            acts.append((method, path.replace(f"repos/{REPO}/", ""), dict(fields)))
            if dict(fields).get("state") == "closed":
                self.closed.add(int(path.rsplit("/", 1)[1]))
            return True, ""

        def look():
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                lead.look_once([], self.config)
            return out.getvalue()

        task = {"repo": REPO, "number": 4, "state": "closed", "state_reason": "completed", "labels": {"agent-plan-ready", "agent-build-ready"},
                "is_pull_request": False}
        lead.act, lead.LEAD["process"] = act, None
        lead.issue_facts = lambda repo, number: ({"repo": repo, "number": 3, "state": "open", "labels": set(brief_labels), "sub_issues": 1}, "")
        lead.sub_issues_of = lambda repo, number: ([dict(task, state="closed" if 4 in self.closed else "open")], "")
        lead.history_of = lambda repo, number: ({"reopened": False, "pulls": [] if int(number) == 3 else [
            {"ref": f"{REPO}#5", "open": False, "merged": True, "closes": [f"{REPO}#4"]}]}, "")
        lead.pull_state = lambda repo, number: {"open": False, "merged": True, "closes": [(REPO, 4)]} if self.merged else None
        self.merged = False
        try:
            self.start(f"{REPO}#3")
            planner, place = self.session("planner", 3)["terminal"], self.place("planner", 3)
            open_brief = dict(item(3, *brief_labels), sub_issues=1, sub_issues_done=0, work=f"{REPO}#3")
            self.items[:] = [open_brief, dict(item(4, "agent-plan-ready", "agent-build-ready", has_open_pull_request=True), work=f"{REPO}#3"),
                             dict(item(5, "agent-pr-ready", "agent-pr-signed-off", "agent-pr-approved", pull_request=True), work=f"{REPO}#3", closes=f"{REPO}#4")]
            self.assertEqual((look(), acts), ("", []))
            self.merged = True
            self.items[:] = [open_brief, dict(item(4, "agent-plan-ready", "agent-build-ready"), work=f"{REPO}#3")]
            self.assertIn(f"{REPO}#5 was merged, so its task {REPO}#4 is closed", look())
            self.assertEqual(([path for method, path, fields in acts], place.exists(), self.calls("kill")), (["issues/4"], True, []))
            self.items[:] = [dict(open_brief, sub_issues_done=1)]
            self.assertIn(f"every task under {REPO}#3 has shipped, so it is closed: {REPO}#4", look())
            self.assertEqual([(method, path) for method, path, fields in acts], [("PATCH", "issues/4"), ("POST", "issues/3/comments"), ("PATCH", "issues/3")])
            self.assertEqual((self.closed, place.exists(), self.session("planner", 3)), ({3, 4}, False, {}))
            self.assertEqual((self.calls("kill"), self.calls("rm")), ([f"kill --json {planner}"], [f"rm --json {planner}"]))
            self.assertEqual(json.loads(self.agy_settings.read_text())["trustedWorkspaces"], [])
        finally:
            lead.act, lead.issue_facts, lead.sub_issues_of, lead.history_of, lead.LEAD["process"], lead.SEEN["items"] = before

    def test_each_piece_of_work_has_its_own_space_and_a_long_issue_name_is_cut_short(self):
        self.items[1]["title"] = "Export job takes 20 minutes to write 96 MB of rows when a report stores each one twice over"
        run, folder = self.start(f"{REPO}#3")
        spec = json.loads((folder / "run.json").read_text())
        self.assertEqual(spec["space"]["id"], "hq-your-org-product-web-3")
        self.assertEqual(spec["space"]["name"], "Export job takes 20 minutes to write 96 MB of ro … - product-web#3")
        self.assertEqual(lead.space_for(f"{REPO}#3", f"{REPO}#3", " ")["name"], "product-web#3")
        self.assertEqual(spec["tab_name"], "Planner")
        self.assertIn("--label herdr.space=hq-your-org-product-web-3 ", self.calls("run")[0])

    def test_google_s_agent_is_started_as_its_own_program_and_account(self):
        self.start(f"{REPO}#3")
        self.assertTrue(self.calls("run")[0].endswith(f"_as {lead.STATE} hq-dev-agent GH_TOKEN -- agy --dangerously-skip-permissions"))

    def test_a_session_on_google_s_agent_has_its_folder_trusted(self):
        self.agy_settings.parent.mkdir()
        self.agy_settings.write_text(json.dumps({"showThinking": True, "trustedWorkspaces": ["/somewhere/else"]}))
        self.agy_settings.chmod(0o600)
        run, folder = self.start(f"{REPO}#3")
        settings = json.loads(self.agy_settings.read_text())
        self.assertEqual(settings, {"showThinking": True, "trustedWorkspaces": ["/somewhere/else", str(self.place("planner", 3))]})
        self.assertEqual(self.agy_settings.stat().st_mode & 0o777, 0o600)
        self.assertIn("added this run's folder to agy's trusted folders", (folder / "log.txt").read_text())
        runs = lead.load_runs()
        runs[-1]["ended_at"] = lead.stamp(lead.now() - __import__("datetime").timedelta(minutes=45))
        lead.save_runs(runs)
        lead.close_finished_terminals(self.config)
        self.assertEqual(json.loads(self.agy_settings.read_text()), settings)
        self.assertEqual(self.calls("kill"), [])

    def test_a_claude_run_leaves_google_s_settings_alone(self):
        self.start(f"{REPO}#1")
        self.assertFalse(self.agy_settings.exists())

    def test_settings_that_cannot_be_read_are_left_exactly_as_they_are(self):
        self.agy_settings.parent.mkdir()
        self.agy_settings.write_text('{"trustedWorkspaces": [  // a comment the reader cannot parse\n')
        run, folder = self.start(f"{REPO}#3")
        self.assertEqual(self.agy_settings.read_text(), '{"trustedWorkspaces": [  // a comment the reader cannot parse\n')
        self.assertIn("was not added to agy's trusted folders", (folder / "log.txt").read_text())
        self.assertEqual(run["exit"], 0)

    def test_the_self_check_trusts_its_test_folder_only_while_it_runs(self):
        code, said = self.self_check("agy")
        self.assertIn("added the test folder to agy's trusted folders, as a real run would", said)
        self.assertEqual(json.loads(self.agy_settings.read_text()), {"trustedWorkspaces": []})

    def test_the_task_is_not_sent_until_the_agent_says_it_is_ready(self):
        (self.fake / "gets").write_text(GET_WORKING + "\n" + GET_WORKING + "\n")
        self.start(f"{REPO}#1")
        calls = self.calls()
        first_send = next(i for i, call in enumerate(calls) if call.startswith("send"))
        self.assertEqual(sum(call.startswith("get") for call in calls[:first_send]), 3)

    def test_an_agent_that_asks_at_startup_is_waited_for_before_it_gets_the_task(self):
        (self.fake / "gets").write_text(GET_BLOCKED + "\n" + GET_BLOCKED + "\n")
        run, folder = self.start(f"{REPO}#1")
        self.assertEqual(run["exit"], 0)
        self.assertIn("answered; the agent is idle", (folder / "log.txt").read_text())

    def test_a_blocked_agent_is_waited_for_and_the_run_goes_on_once_it_is_answered(self):
        (self.fake / "sends").write_text(SEND_BLOCKED + "\n")
        idle = '{"address":"t7","state":"live","status":{"state":"idle"},"reported":true}'
        (self.fake / "gets").write_text(idle + "\n" + GET_BLOCKED + "\n" + GET_WORKING + "\n")
        run, folder = self.start(f"{REPO}#1")
        self.assertEqual((run["exit"], run["state"]), (0, "done"))
        self.assertIn("answered; the agent is working", (folder / "log.txt").read_text())
        self.assertEqual(len(self.calls("wait")), 1)

    def test_a_long_turn_is_waited_on_again_after_each_check_in(self):
        (self.fake / "sends").write_text('{"started":true,"status":"idle","turn":1,"wait":{"ended":false,"reason":"timeout","status":"working","terminal":"t7","turn":1}}\n')
        (self.fake / "waits").write_text('{"ended":false,"reason":"timeout","status":"working","terminal":"t7","turn":1}\n')
        run, folder = self.start(f"{REPO}#1")
        self.assertEqual(run["exit"], 0)
        self.assertEqual(len(self.calls("wait")), 2)

    def test_an_agent_whose_program_exits_or_reports_an_error_ends_the_run_as_failed(self):
        (self.fake / "sends").write_text('{"started":true,"status":"idle","turn":1,"wait":{"ended":true,"reason":"exit","exit_code":1,"status":null,"terminal":"t7","turn":1}}\n')
        run, folder = self.start(f"{REPO}#1")
        self.assertEqual(run["exit"], 1)
        self.assertIn("without saying it was done", (folder / "log.txt").read_text())
        self.items[0]["labels"] = {"agent-brief", "bug"}
        (self.fake / "sends").write_text('{"started":true,"status":"idle","turn":1,"wait":{"ended":true,"reason":"status","status":"error","terminal":"t7","turn":1}}\n')
        run, folder = self.start(f"{REPO}#1")
        self.assertEqual(run["exit"], 1)
        self.assertIn("the agent reported an error", (folder / "log.txt").read_text())

    def test_a_task_that_never_starts_is_reported(self):
        (self.fake / "sends").write_text('{"started":false,"status":"idle","turn":1,"wait":{"ended":true,"reason":"not_started","status":"idle","terminal":"t7","turn":1}}\n')
        run, folder = self.start(f"{REPO}#1")
        self.assertEqual(run["exit"], 1)
        self.assertIn("did not start working", (folder / "log.txt").read_text())

    def test_a_core_that_is_not_running_is_reported_and_nothing_is_started(self):
        (self.fake / "runs").write_text("FAIL cannot reach the core\n")
        run, folder = self.start(f"{REPO}#1")
        self.assertEqual(run["exit"], 1)
        self.assertIn("Is it running?", (folder / "log.txt").read_text())
        self.assertEqual(self.calls("send"), [])

    def test_a_role_s_routines_with_no_task_share_one_session_in_the_queue_space(self):
        self.items.append(item(4, "agent-brief", "agent-task"))
        run, folder = self.start("@clear-the-next")
        spec = json.loads((folder / "run.json").read_text())
        self.assertEqual((spec["space"], spec["tab_name"], spec["fetch"]), ({"id": "hq-queue", "name": "Queue"}, "Product owner", None))
        self.assertEqual((spec["session"]["slug"], run["work"]), ("product-owner--queue", "@queue"))
        self.assertRegex(spec["name"], r"^product-owner-cleart-[0-9a-f]{4}$")
        self.assertIn(f"--cwd {lead.STATE / 'sessions' / 'product-owner--queue'} ", self.calls("run")[0])
        self.assertTrue((lead.STATE / "check-now").exists())
        self.items.append(capture("CAP", 12))
        run, folder = self.start("@triage-captures")
        self.assertEqual((run["routine"], run["exit"], len(self.calls("run")), len(self.calls("send"))), ("Triage captures", 0, 1, 2))
        self.assertEqual((self.fake / "prompt").read_text(),
                         "Run this routine again: Triage captures.\n"
                         "Things have changed since your last turn. Read the queue as it stands now before you act. "
                         "Read your job file again only if you no longer have it.\n"
                         "Started by the lead's timer, because it has not run yet.\n")
        self.assertEqual(self.calls("send")[1].split()[5], lead.load_session("product-owner--queue")["terminal"])

    def test_one_routine_at_a_time_in_a_role_s_queue_session(self):
        items = [item(4, "agent-brief", "agent-task"), capture("CAP", 12)]
        live = [dict(ended("@clear-the-next", "product-owner", "Clear the next", [], lead.LIVE), work="@queue")]
        steps = {d["ref"]: (d["action"], d["why"]) for d in lead.decide(items, live, CONFIG)}
        self.assertEqual(steps["@triage-captures"], ("running", "this role's session for the queue is busy"))
        self.assertEqual(steps["@clear-the-next"][0], "running")

    def test_a_blocked_run_is_listed_as_waiting_on_a_founder(self):
        runs = [{"id": "r1", "role": "builder", "routine": "Build", "ref": f"{REPO}#1", "labels": [], "status": lead.LIVE,
                 "started_at": lead.stamp(), "state": "blocked", "pid": 1, "folder": "/nowhere"}]
        page = lead.render_page(self.items, [], runs, self.config)
        self.assertIn("The builder is asking you something. Answer it in Herdr", page)
        self.assertIn("· blocked", page)

    def test_the_queue_session_keeps_its_terminal_while_a_routine_has_something_to_look_at(self):
        self.items.append(item(4, "agent-brief", "agent-task"))
        self.start("@clear-the-next")
        slug = "product-owner--queue"
        name = lead.load_session(slug)["terminal"]
        old = lead.stamp(lead.now() - __import__("datetime").timedelta(minutes=600))
        lead.save_session(slug, dict(lead.load_session(slug), used_at=old))
        lead.tidy_sessions(self.items, self.config)
        lead.close_finished_terminals(self.config)
        self.assertEqual(self.calls("kill"), [])
        self.items[-1]["labels"].add("agent-task-up-next")
        lead.tidy_sessions(self.items, self.config)
        self.assertEqual((self.calls("kill"), self.calls("rm")), ([f"kill --json {name}"], [f"rm --json {name}"]))
        self.assertEqual(lead.load_session(slug)["terminal"], None)
        self.items.append(capture("CAP", 12))
        self.start("@triage-captures")
        self.assertRegex(self.calls("run")[-1], r"-- claude --permission-mode auto --resume [0-9a-f-]{36}$")

    def test_a_role_s_terminal_finds_its_programs_where_the_lead_does(self):
        self.start(f"{REPO}#1")
        kept = (lead.STATE / "path").read_text()
        self.assertEqual(kept, __import__("os").environ["PATH"])
        (lead.STATE / "path").write_text("/opt/homebrew/bin:/usr/bin")
        self.assertEqual(lead.with_the_lead_s_path(lead.STATE, "/usr/bin:/bin::/core/bin"), "/opt/homebrew/bin:/usr/bin:/bin:/core/bin")
        (lead.STATE / "path").unlink()
        self.assertEqual(lead.with_the_lead_s_path(lead.STATE, "/usr/bin:/bin"), "/usr/bin:/bin")

    def self_check(self, kind):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = lead.cmd_try_herdr(kind, self.config)
        return code, out.getvalue()

    def test_the_self_check_sends_no_task_and_says_the_agent_is_ready(self):
        code, said = self.self_check("claude")
        self.assertEqual(code, 0)
        self.assertRegex(self.calls("run")[0], rf"--cwd {lead.STATE}/runs/(hq-test-[0-9a-f]{{4}}) --no-parent --label hq=test "
                                               r"--label herdr.space=hq-test --label herdr.tab=\1 -- ")
        self.assertIn('a space named "Test" should hold a tab for this test', said)
        self.assertTrue(self.calls("run")[0].endswith("-- claude"))
        self.assertEqual(self.calls("send"), [])
        self.assertEqual((len(self.calls("kill")), len(self.calls("rm"))), (1, 1))
        self.assertIn("Result: claude starts ready in a new run folder.", said)
        self.assertEqual(list((lead.STATE / "runs").iterdir()), [])

    def test_the_self_check_says_when_the_agent_asks_something_first(self):
        (self.fake / "gets").write_text(GET_BLOCKED + "\n")
        code, said = self.self_check("agy")
        self.assertIn("Result: agy asks a question before it starts", said)
        self.assertIn(f"run `agy` once inside {lead.STATE}", said)
        self.assertIn('"kind": "permission"', said)

    def test_the_keys_that_say_yes_depend_on_which_line_is_chosen(self):
        claude = " Quick safety check\n ❯ No, exit\n   Yes, I trust this folder\n Enter to confirm"
        agy = "Do you trust the contents of this project?\n> Yes, I trust this folder\n  No, exit\n"
        self.assertEqual(lead.keys_for_yes(claude), ["down", "enter"])
        self.assertEqual(lead.keys_for_yes(agy), ["enter"])
        self.assertEqual(lead.keys_for_yes("   Yes, I trust this folder\n ❯ No, exit"), ["up", "enter"])
        self.assertIsNone(lead.keys_for_yes("❯ Try \"write a test\""))
        self.assertIsNone(lead.keys_for_yes(" ❯ No, exit\n   Yes, I trust this folder\n   Yes, I trust the parent too"))

    TRUST_SCREEN = '{"complete":true,"how":"screen","text":" Is this a project you trust?\\n \u276f No, exit\\n   Yes, I trust this folder"}'

    def test_claude_s_trust_question_is_answered_once_for_the_folder_above_the_runs(self):
        (self.fake / "gets").write_text(GET_BLOCKED + "\n" + GET_BLOCKED + "\n")
        (self.fake / "reads").write_text(self.TRUST_SCREEN + "\n" + self.TRUST_SCREEN + "\n")
        ready, said = lead.settle_claude_trust(lambda: True)
        self.assertTrue(ready, said)
        self.assertIn("answered Claude's trust question", said)
        runs = self.calls("run")
        self.assertEqual(len(runs), 3)
        self.assertIn(f"--cwd {lead.STATE} --no-parent", runs[1])
        self.assertRegex(self.calls("keys")[0], r"^keys --json hq-test-[0-9a-f]{4} down enter$")
        self.assertEqual(len(self.calls("kill")), 3)
        self.assertEqual(self.calls("send"), [])
        self.assertEqual(list((lead.STATE / "runs").iterdir()), [])

    def test_claude_already_trusted_needs_no_answer(self):
        ready, said = lead.settle_claude_trust(lambda: self.fail("asked when nothing needed answering"))
        self.assertEqual((ready, said), (True, "Claude starts ready in a new run folder"))
        self.assertEqual(self.calls("keys"), [])

    def test_without_leave_the_trust_question_is_not_answered(self):
        (self.fake / "gets").write_text(GET_BLOCKED + "\n")
        (self.fake / "reads").write_text(self.TRUST_SCREEN + "\n")
        ready, said = lead.settle_claude_trust(lambda: False)
        self.assertFalse(ready)
        self.assertIn("run `claude` once inside", said)
        self.assertEqual(self.calls("keys"), [])

    def test_a_question_that_is_not_the_trust_question_is_never_answered(self):
        (self.fake / "gets").write_text(GET_BLOCKED + "\n")
        ready, said = lead.settle_claude_trust(lambda: True)
        self.assertFalse(ready)
        self.assertIn("did not start ready", said)
        self.assertEqual(self.calls("keys"), [])

    def test_an_answer_that_does_not_take_falls_back_to_doing_it_by_hand(self):
        (self.fake / "gets").write_text("\n".join([GET_BLOCKED] * 30) + "\n")
        (self.fake / "reads").write_text("\n".join([self.TRUST_SCREEN] * 3) + "\n")
        ready, said = lead.settle_claude_trust(lambda: True)
        self.assertFalse(ready)
        self.assertIn("could not be answered for you. By hand:", said)

    def test_a_terminal_signs_in_as_its_account_with_only_the_keys_it_is_given(self):
        import os
        import subprocess
        accounts = lead.STATE / "accounts"
        accounts.mkdir(parents=True)
        (accounts / "hq-dev-agent.env").write_text("# dev\nGH_TOKEN=dev-token\nLINEAR_API_KEY=linear-key\n")
        show = ["sh", "-c", 'printf "%s|%s" "${GH_TOKEN:-none}" "${LINEAR_API_KEY:-none}"']
        clean = {key: value for key, value in os.environ.items() if key not in ("GH_TOKEN", "LINEAR_API_KEY")}

        def as_account(account, keys):
            return subprocess.run([sys.executable, str(HERE / "lead.py"), "_as", str(lead.STATE), account, keys, "--", *show],
                                  capture_output=True, text=True, env=clean).stdout

        self.assertEqual(as_account("hq-dev-agent", "GH_TOKEN"), "dev-token|none")
        self.assertEqual(as_account("hq-agent", "GH_TOKEN"), "none|none")

    def test_a_terminal_never_gets_an_api_key_for_claude(self):
        import os
        import subprocess
        show = ["sh", "-c", 'printf "%s|%s" "${ANTHROPIC_API_KEY:-none}" "${ANTHROPIC_AUTH_TOKEN:-none}"']
        env = dict(os.environ, ANTHROPIC_API_KEY="sk-key", ANTHROPIC_AUTH_TOKEN="tok")
        got = subprocess.run([sys.executable, str(HERE / "lead.py"), "_as", str(lead.STATE), "hq-agent", "GH_TOKEN", "--", *show],
                             capture_output=True, text=True, env=env).stdout
        self.assertEqual(got, "none|none")

    def test_the_self_check_explains_a_header_that_says_claude_api(self):
        program = pathlib.Path(self.folder.name) / "bin" / "hc"
        program.write_text(FAKE_HC.replace("Plan posted on the task.", "Opus 5.5 · Claude API"))
        code, said = self.self_check("claude")
        self.assertIn("Note: Claude's header says", said)
        self.assertIn("An OAuth token or a claude.ai account is your plan", said)
        program.write_text(FAKE_HC.replace("Plan posted on the task.", "Opus 5.5 · Claude Max"))
        code, said = self.self_check("claude")
        self.assertNotIn("Note: Claude's header", said)


if __name__ == "__main__":
    unittest.main()
