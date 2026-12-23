import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "dot_codex/skills"
NOW = "2026-12-18T08:00:00+09:00"
CREW = os.environ.get("DISPATCH_PARITY_CREW", shutil.which("harnexus-crew"))


@unittest.skipUnless(CREW and shutil.which("yq"), "harnexus-crew and yq required")
class DispatchParity(unittest.TestCase):
    def invoke(self, command, data):
        return subprocess.run(
            command, input=json.dumps(data), text=True, capture_output=True
        )

    def compare_filter(self, name, script, cases, invalid):
        for label, data in cases.items():
            with self.subTest(case=label):
                old = self.invoke(["python3", str(script)], data)
                new = self.invoke([CREW, name], data)
                self.assertEqual(old.returncode == 0, label not in invalid, old.stderr)
                self.assertEqual(
                    old.returncode == 0, new.returncode == 0, (old.stderr, new.stderr)
                )
                if old.returncode == 0:
                    self.assertEqual(json.loads(old.stdout), json.loads(new.stdout))
                else:
                    self.assertFalse(old.stdout or new.stdout)

    def test_purpose(self):
        candidates = [
            {"key": "a", "purpose": "auth", "rank": 0},
            {"key": "b", "purpose": "auth", "rank": 0},
            {"key": "c", "purpose": "pay", "rank": 1},
            {"key": "d", "purpose": "auth", "rank": 2},
        ]
        data = {"candidates": candidates, "limit": 3}
        self.compare_filter(
            "dispatch-purpose",
            SCRIPTS / "task-dispatch/references/dispatch-purpose.py",
            {
                "default": data,
                "empty": {"candidates": [], "limit": 3},
                "selection": {**data, "selection": {"keys": ["a", "c"], "count": 2}},
                "too many": {
                    **data,
                    "selection": {"purposes": ["auth", "pay"], "count": 4},
                },
                "duplicate": {**data, "selection": {"keys": ["a", "a"], "count": 2}},
            },
            {"too many", "duplicate"},
        )

    def test_autonomy_assignments(self):
        active = {
            "active": True,
            "threadId": "parent",
            "repositories": ["org/app"],
            "issues": ["#7", "manual:job"],
        }
        self.compare_filter(
            "dispatch-check",
            SCRIPTS / "task-orchestration/references/dispatch-check.py",
            {
                "active": [active],
                "stopped": [{**active, "active": False}],
                "ambiguous": [{**active, "repositories": ["org/app", "org/other"]}],
                "conflict": [active, {**active, "threadId": "other"}],
                "manual aliases": [
                    {**active, "issues": ["manual:job", "manual:job-alias"]},
                    {**active, "threadId": "other", "issues": ["manual:job-alias"]},
                ],
                "unrecognized manual alias": [
                    {**active, "issues": ["manual:job", "job alias"]}
                ],
                "unavailable": {"outcome": "tool_error"},
            },
            {"unavailable"},
        )

    def test_legacy_assignment_key_forms(self):
        """Compare legacy assignment lookup, not reservation admission.

        H4 2b3a48fd and C6 ccb49b04 reject surrounding spaces and
        gh:manual:work at reservation admission; this legacy lookup accepts
        both. Their reservation code is not executed by this test.
        """
        script = SCRIPTS / "task-orchestration/references/dispatch-check.py"
        cases = {
            "https://github.com/Org/App/issues/7/": "gh:org/app#7",
            "GH:Org/App#7": "gh:org/app#7",
            "org/app#007": None,
            "  org/app#7  ": "gh:org/app#7",
            "gh:manual:work": "manual:work",
        }
        for issue, key in cases.items():
            with self.subTest(issue=issue):
                rows = [
                    {
                        "active": True,
                        "threadId": "fixture",
                        "repositories": ["org/app"],
                        "issues": [issue],
                    }
                ]
                expected = {
                    "owners": {key: ["fixture"]} if key else {},
                    "unresolved": []
                    if key
                    else [{"threadId": "fixture", "issue": issue}],
                }
                for command in (["python3", str(script)], [CREW, "dispatch-check"]):
                    result = self.invoke(command, rows)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads(result.stdout), expected)

    def state(self, executable, item, operation, facts, previous_request=None):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "items").mkdir()
            (root / "requests").mkdir()
            path = root / "items/job.yaml"
            original = json.dumps(item, ensure_ascii=False)
            path.write_text(original)
            request_path = root / "requests/job.json"
            if previous_request is not None:
                request_path.write_text(json.dumps(previous_request))
            request = {"operation": operation, "facts": facts, "now": NOW}
            result = self.invoke([*executable, str(path)], request)
            after = json.loads(
                subprocess.check_output(["yq", "-o=json", ".", str(path)])
            )
            response = json.loads(result.stdout) if result.returncode == 0 else None
            launch = (
                json.loads(request_path.read_text()) if request_path.exists() else None
            )
            if response and "request" in response:
                self.assertEqual(response["request"], str(request_path))
                response["request"] = "<request>"
            if launch:
                launch["documentRefs"] = [
                    "<morning-result>" if ref.endswith("/morning-result.md") else ref
                    for ref in launch["documentRefs"]
                ]
            return result.returncode == 0, response, after, launch

    def test_state(self):
        base = {"key": "gh:org/app#7", "status": "ready", "attempts": []}
        planned = {**base, "attempts": [{"result": "planned"}, {"result": "approved"}]}
        launch = {
            "checks_passed": True,
            "autonomy_clear": True,
            "project_id": "project",
            "display_name": "Sample",
            "umbrella": "",
        }
        running = {**base, "status": "running", "worker_thread": "worker"}
        cases = {
            "planned and approved": (planned, "approval", {}),
            "cancelled": (
                {
                    **base,
                    "attempts": [
                        {"result": "planned"},
                        {"result": "approved"},
                        {"result": "plan_cancelled"},
                        {"result": "approval_revoked"},
                    ],
                },
                "approval",
                {},
            ),
            "cancel after approval": (
                {
                    **base,
                    "attempts": [
                        {"result": "planned"},
                        {"result": "approved"},
                        {"result": "plan_cancelled"},
                    ],
                },
                "prepare_launch",
                launch,
            ),
            "revoked approval": (
                {
                    **base,
                    "attempts": [
                        {"result": "planned"},
                        {"result": "approved"},
                        {"result": "approval_revoked"},
                    ],
                },
                "prepare_launch",
                launch,
            ),
            "replanned after cancellation": (
                {
                    **base,
                    "attempts": [
                        {"result": "planned"},
                        {"result": "approved"},
                        {"result": "plan_cancelled"},
                        {"result": "approval_revoked"},
                        {"result": "planned"},
                        {"result": "approved"},
                    ],
                },
                "prepare_launch",
                launch,
            ),
            "previous unresolved request": (
                running,
                "handoff",
                {
                    "request": "explicit",
                    "current": "blocked",
                    "included_today": False,
                    "actor": "本人",
                    "action": "確認する",
                },
            ),
            "previous request cancelled": (
                running,
                "handoff",
                {"request": "cancelled", "current": "blocked", "included_today": False},
            ),
            "previous request unknown": (
                running,
                "handoff",
                {
                    "request": "unknown",
                    "current": "unknown",
                    "included_today": False,
                    "actor": "本人",
                    "action": "確認する",
                },
            ),
            "previous request already included": (
                running,
                "handoff",
                {"request": "explicit", "current": "blocked", "included_today": True},
            ),
            "launch": (planned, "prepare_launch", launch),
            "autonomy unavailable": (
                planned,
                "prepare_launch",
                {**launch, "autonomy_clear": False},
            ),
            "exclude delegated": (planned, "exclude", {"delegated": True}),
            "exclude unconfirmed": (planned, "exclude", {"delegated": False}),
            "closed issue": (
                running,
                "reconcile",
                {"issue": "closed", "discovered_pr": ""},
            ),
            "missing discovery": (running, "reconcile", {"issue": "closed"}),
            "open pr": (
                running,
                "reconcile",
                {
                    "issue": "open",
                    "discovered_pr": "https://github.com/org/app/pull/1",
                    "pr": "open",
                },
            ),
            "continuation denied": (
                running,
                "prepare_continue",
                {
                    "autonomy_clear": False,
                    "eligible": True,
                    "reasons": [
                        {
                            "reason": "stopped",
                            "ref": "",
                            "turn": "finished",
                            "max_continues": 2,
                        }
                    ],
                },
            ),
        }
        script = SCRIPTS / "task-dispatch/references/dispatch-state.py"
        for label, (item, operation, facts) in cases.items():
            with self.subTest(case=label):
                old = self.state(["python3", str(script)], item, operation, facts)
                new = self.state([CREW, "dispatch-state"], item, operation, facts)
                self.assertEqual(old, new)
                rejected = label in {
                    "autonomy unavailable",
                    "exclude unconfirmed",
                    "missing discovery",
                    "continuation denied",
                    "cancel after approval",
                    "revoked approval",
                }
                self.assertEqual(old[0], not rejected)
                if rejected:
                    self.assertEqual(old[2], item)
                    self.assertIsNone(old[3])

    def test_existing_request_and_history(self):
        item = {
            "key": "gh:org/app#7",
            "status": "running",
            "worker_thread": "worker",
            "kind": "research",
            "attempts": [
                {"result": "launched", "date": "2026-12-17T08:00:00+09:00"},
                {
                    "result": "continue_sent",
                    "date": "2026-12-17T09:00:00+09:00",
                    "note": "resume ref=old 種類=research",
                },
            ],
        }
        facts = {
            "reason": "resume",
            "ref": "old",
            "turn": "finished",
            "turn_ended_at": "2026-12-17T08:30:00+09:00",
            "max_continues": 2,
        }
        request = {"taskId": "org/app#7", "documentRefs": ["/example/task.md"]}
        script = SCRIPTS / "task-dispatch/references/dispatch-state.py"
        old = self.state(
            ["python3", str(script)], item, "preview_continue", facts, request
        )
        new = self.state(
            [CREW, "dispatch-state"], item, "preview_continue", facts, request
        )
        self.assertEqual(old, new)
        self.assertTrue(old[0])
        self.assertEqual(
            old[1], {"result": "confirm_delivery", "last_kind": "research"}
        )
        self.assertEqual(old[2], item)


if __name__ == "__main__":
    unittest.main()
