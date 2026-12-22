import json
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "dot_codex/skills/task-dispatch/references/dispatch-state.py"
)
NOW = "2026-12-18T08:00:00+09:00"
LAUNCH = {
    "checks_passed": True,
    "autonomy_clear": True,
    "project_id": "project",
    "display_name": "Sample",
    "umbrella": "",
}


class DispatchState(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.path = root / "items/item.yaml"
        self.path.parent.mkdir()
        self.request = root / "requests/item.json"
        self.request.parent.mkdir()
        self.memo = root / "decisions/item.md"
        self.memo.parent.mkdir()
        self.memo.write_text("sample")
        self.request.write_text(
            json.dumps({"taskId": "manual/sample", "documentRefs": [str(self.memo)]})
        )
        self.item = {
            "key": "manual:sample",
            "status": "running",
            "worker_thread": "t",
            "attempts": [],
        }
        self.save()

    def save(self):
        self.path.write_text(json.dumps(self.item), encoding="utf-8")

    def invoke(self, operation, facts):
        request = {"operation": operation, "facts": facts, "now": NOW}
        return subprocess.run(
            ["python3", str(SCRIPT), str(self.path)],
            input=json.dumps(request),
            text=True,
            capture_output=True,
        )

    def read(self):
        return json.loads(
            subprocess.check_output(["yq", "-o=json", ".", str(self.path)])
        )

    def test_transition_is_idempotent(self):
        facts = {"issue": "open", "discovered_pr": "example", "pr": "open"}
        self.assertEqual(
            json.loads(self.invoke("reconcile", facts).stdout)["result"], "changed"
        )
        first = self.read()
        first_bytes = self.path.read_bytes()
        self.assertEqual(first["status"], "review_ready")
        self.assertEqual(len(first["attempts"]), 1)
        self.assertEqual(
            json.loads(self.invoke("reconcile", facts).stdout)["result"], "unchanged"
        )
        self.assertEqual(self.read(), first)
        self.assertEqual(self.path.read_bytes(), first_bytes)

    def test_unavailable_leaves_item_unchanged(self):
        before = self.path.read_bytes()
        self.assertNotEqual(self.invoke("reconcile", {"issue": "open"}).returncode, 0)
        self.assertEqual(self.path.read_bytes(), before)

    def test_pending_launch_reconciliation_records_reason(self):
        self.item.pop("worker_thread")
        self.save()
        result = self.invoke(
            "reconcile",
            {
                "issue": "open",
                "discovered_pr": "",
                "pr": "none",
                "launch_state": "pending",
            },
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        item = self.read()
        self.assertEqual(item["status"], "needs_decision")
        self.assertEqual(
            item["attempts"][-1]["note"], "running→needs_decision: 起動結果不明"
        )

    def test_closed_issue_takes_precedence(self):
        self.assertEqual(
            self.invoke(
                "reconcile", {"issue": "closed", "discovered_pr": "example"}
            ).returncode,
            0,
        )
        self.assertEqual(self.read()["status"], "done")
        self.assertEqual(self.read()["pr"], "example")

    def test_closed_issue_requires_discovery_before_completing(self):
        before = self.path.read_bytes()
        self.assertNotEqual(self.invoke("reconcile", {"issue": "closed"}).returncode, 0)
        self.assertEqual(self.path.read_bytes(), before)

    def test_closed_record_resumes_only_after_worker_restarts(self):
        self.item.update(status="needs_decision", pr="example")
        self.save()
        facts = {"issue": "open", "pr": "closed", "resumed": "no"}
        self.assertEqual(
            json.loads(self.invoke("reconcile", facts).stdout)["result"], "unchanged"
        )
        facts["resumed"] = "yes"
        self.assertEqual(
            json.loads(self.invoke("reconcile", facts).stdout)["result"], "changed"
        )
        self.assertEqual(self.read()["status"], "running")

    def test_handoff_and_revoked_approval(self):
        self.item.update(
            status="review_ready",
            worker_thread="",
            pr="https://github.com/org/app/pull/4",
            attempts=[
                {"result": "planned", "note": "launch 指定 引き継ぎ"},
                {"result": "approved"},
            ],
        )
        self.save()
        facts = {**LAUNCH, "handoff": True, "starting_branch": "feature"}
        self.assertEqual(self.invoke("prepare_launch", facts).returncode, 0)
        data = json.loads(self.request.read_text())
        self.assertEqual(
            data["documentRefs"],
            [
                self.item["pr"],
                str(self.memo),
                str(SCRIPT.with_name("morning-result.md")),
            ],
        )
        self.assertEqual(data["startingBranch"], "feature")
        self.assertEqual(data["taskId"], "manual/sample")
        self.assertEqual(data["completionTarget"], "draft_pr")
        self.assertEqual(self.read()["attempts"][-1]["result"], "launch_requested")
        self.assertNotEqual(self.invoke("prepare_launch", facts).returncode, 0)
        self.item["attempts"].append(
            {"result": "status", "note": "ready→needs_decision: 判断"}
        )
        self.save()
        self.assertNotEqual(self.invoke("prepare_launch", facts).returncode, 0)

    def test_continue_records_before_send_and_prevents_resend(self):
        reason = {
            "reason": "stopped",
            "ref": "",
            "turn": "finished",
            "turn_ended_at": "2026-12-18T07:00:00+09:00",
            "max_continues": 2,
        }
        facts = {"autonomy_clear": True, "eligible": True, "reasons": [reason]}
        self.assertEqual(self.invoke("prepare_continue", facts).returncode, 0)
        self.assertEqual(self.read()["attempts"][-1]["result"], "continue_sent")
        second = self.invoke("prepare_continue", facts)
        self.assertEqual(json.loads(second.stdout)["result"], ["confirm_delivery"])
        self.assertEqual(len(self.read()["attempts"]), 1)

    def test_limit_and_running_turn(self):
        self.item["attempts"] = [
            {"result": "launched", "date": "2026-12-18T06:00:00+09:00"},
            {
                "result": "continue_sent",
                "date": "2026-12-18T06:30:00+09:00",
                "note": "resume ref=one",
            },
        ]
        self.save()
        facts = {
            "reason": "resume",
            "ref": "two",
            "turn": "finished",
            "turn_ended_at": "2026-12-18T07:00:00+09:00",
            "max_continues": 1,
            "detail": "繰り返し停止",
        }
        self.assertEqual(
            json.loads(self.invoke("continue", facts).stdout)["result"], "limit"
        )
        self.assertEqual(self.read()["status"], "needs_decision")
        facts["turn"] = "active"
        self.assertEqual(
            json.loads(self.invoke("continue", facts).stdout)["result"], "wait"
        )

    def test_unavailable_autonomy_does_not_prepare(self):
        self.item.update(
            status="ready",
            worker_thread="",
            attempts=[{"result": "planned"}, {"result": "approved"}],
        )
        self.save()
        before = self.path.read_bytes()
        self.assertNotEqual(
            self.invoke(
                "prepare_launch", {**LAUNCH, "autonomy_clear": False}
            ).returncode,
            0,
        )
        self.assertEqual(self.path.read_bytes(), before)

    def test_denied_launch_stays_on_hold_when_crew_has_no_record(self):
        self.item.update(
            status="ready",
            worker_thread="",
            attempts=[{"result": "planned"}, {"result": "approved"}],
        )
        self.save()
        self.assertEqual(self.invoke("prepare_launch", LAUNCH).returncode, 0)
        denial = {"requested_at": NOW}
        self.assertEqual(self.invoke("launch_denied", denial).returncode, 0)
        item = self.read()
        self.assertEqual(item["status"], "needs_decision")
        self.assertTrue(item["next_action"])
        self.assertFalse(item.get("question"))
        self.assertEqual(
            [row["result"] for row in item["attempts"][-3:]],
            ["launch_requested", "failed", "status"],
        )
        facts = {
            "issue": "none",
            "discovered_pr": "",
            "pr": "none",
            "launch_state": "absent",
        }
        self.assertEqual(self.invoke("reconcile", facts).returncode, 0)
        self.assertNotEqual(self.invoke("launch_denied", denial).returncode, 0)
        self.assertEqual(self.read(), item)

    def test_denied_auto_approval_leaves_a_question_for_the_next_plan(self):
        self.item.update(
            status="ready",
            worker_thread="",
            question="",
            attempts=[
                {"result": "approved"},
                {"result": "approval_revoked"},
                {"result": "planned"},
                {"result": "approved", "note": "返事なし"},
            ],
        )
        self.save()
        self.assertEqual(self.invoke("prepare_launch", LAUNCH).returncode, 0)
        denial = self.invoke("launch_denied", {"requested_at": NOW})
        self.assertEqual(denial.returncode, 0, denial.stderr)
        self.assertTrue(self.read()["question"])
        self.assertEqual(
            json.loads(self.invoke("approval", {}).stdout)["result"],
            {"unused_plan": False, "approved": False},
        )

    def test_old_denial_cannot_overwrite_a_new_launch_or_a_worker(self):
        old = "2026-12-18T06:00:00+09:00"
        self.item["attempts"] = [{"result": "launch_requested", "date": NOW}]
        for thread, when in (("", old), ("active", NOW)):
            with self.subTest(thread=thread, when=when):
                self.item["worker_thread"] = thread
                self.save()
                before = self.path.read_bytes()
                result = self.invoke("launch_denied", {"requested_at": when})
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.path.read_bytes(), before)

    def test_exclusion_closes_plan_and_approval_once(self):
        self.item["attempts"] = [{"result": "planned"}, {"result": "approved"}]
        self.save()
        self.assertEqual(self.invoke("exclude", {"delegated": True}).returncode, 0)
        first = self.read()
        self.assertEqual(
            [row["result"] for row in first["attempts"]],
            ["planned", "approved", "plan_cancelled", "approval_revoked"],
        )
        self.assertEqual(self.invoke("exclude", {"delegated": True}).returncode, 0)
        self.assertEqual(self.read(), first)

    def test_handoff_carries_prior_blocker_and_excludes_recovery(self):
        facts = {
            "request": "explicit",
            "current": "blocked",
            "included_today": False,
            "actor": "本人",
            "action": "Appで送信結果を確認する",
        }
        before = self.path.read_bytes()
        result = json.loads(self.invoke("handoff", facts).stdout)["result"]
        self.assertEqual(
            result,
            {
                "include": True,
                "uncertain": False,
                "actor": "本人",
                "action": "Appで送信結果を確認する",
            },
        )
        self.assertEqual(self.path.read_bytes(), before)
        for update in (
            {"current": "resolved"},
            {"current": "active"},
            {"request": "cancelled"},
            {"request": "automatic"},
            {"included_today": True},
        ):
            with self.subTest(update=update):
                result = json.loads(self.invoke("handoff", {**facts, **update}).stdout)[
                    "result"
                ]
                self.assertEqual(result, {"include": False})

    def test_handoff_preserves_unknown_and_requires_next_action(self):
        facts = {
            "request": "explicit",
            "current": "unknown",
            "included_today": False,
            "actor": "本人",
            "action": "workerの状態を確認する",
        }
        result = json.loads(self.invoke("handoff", facts).stdout)["result"]
        self.assertTrue(result["include"])
        self.assertTrue(result["uncertain"])
        for missing in ("action", "included_today"):
            with self.subTest(missing=missing):
                incomplete = {
                    key: value for key, value in facts.items() if key != missing
                }
                self.assertNotEqual(self.invoke("handoff", incomplete).returncode, 0)

    def test_research_stack_uses_implementation_repo_and_preserves_reference_order(
        self,
    ):
        self.item.update(
            key="gh:org/issues#3",
            status="ready",
            worker_thread="",
            kind="research",
            implementation_repo="org/app",
            attempts=[
                {"result": "planned", "note": "launch 積み先=#12"},
                {"result": "approved"},
            ],
        )
        self.save()
        facts = {**LAUNCH, "umbrella": "org/issues#1"}
        before = self.path.read_bytes(), self.request.read_bytes()
        self.assertNotEqual(self.invoke("prepare_launch", facts).returncode, 0)
        self.assertEqual((self.path.read_bytes(), self.request.read_bytes()), before)
        result = self.invoke("prepare_launch", {**facts, "starting_branch": "topic"})
        self.assertEqual(json.loads(result.stdout)["request"], str(self.request))
        data = json.loads(self.request.read_text())
        self.assertEqual(
            data,
            {
                "taskId": "org/issues#3",
                "projectId": "project",
                "displayName": "Sample",
                "completionTarget": "implementation",
                "startingBranch": "topic",
                "documentRefs": [
                    "https://github.com/org/issues/issues/3",
                    "https://github.com/org/issues/issues/1",
                    "https://github.com/org/app/pull/12",
                    str(self.memo),
                    str(SCRIPT.with_name("morning-result.md")),
                    str(SCRIPT.parents[2] / "task-worker/references/research.md"),
                ],
            },
        )
        self.item = self.read()
        self.item.update(kind="implementation", worker_thread="t")
        self.item["attempts"].append({"result": "launched", "date": NOW})
        self.save()
        result = self.invoke(
            "preview_continue",
            {
                "reason": "resume",
                "ref": "change",
                "turn": "finished",
                "max_continues": 2,
            },
        )
        self.assertEqual(
            json.loads(result.stdout), {"result": "send", "last_kind": "research"}
        )

    def test_external_worker_without_a_request_can_resume(self):
        self.path = self.path.with_name("external.yaml")
        self.save()
        reason = {
            "reason": "resume",
            "ref": "handoff",
            "turn": "finished",
            "max_continues": 2,
        }
        result = self.invoke(
            "prepare_continue",
            {"autonomy_clear": True, "eligible": True, "reasons": [reason]},
        )
        self.assertEqual(
            json.loads(result.stdout),
            {"result": ["send"], "last_kind": "implementation"},
        )

    def test_reconciliation_failure_does_not_undo_delivered_kind(self):
        self.item["attempts"] = [
            {
                "date": NOW,
                "result": "continue_sent",
                "note": "resume ref=a 種類=research",
            },
            {"date": NOW, "result": "failed", "note": "照合：PRを取得できない"},
        ]
        self.save()
        result = self.invoke(
            "preview_continue",
            {"reason": "resume", "ref": "b", "turn": "finished", "max_continues": 2},
        )
        self.assertEqual(
            json.loads(result.stdout), {"result": "send", "last_kind": "research"}
        )

    def test_unrelated_request_cannot_authorize_a_kind_change(self):
        self.request.write_text(
            json.dumps({"taskId": "manual/other", "documentRefs": ["/tmp/note.md"]})
        )
        reason = {
            "reason": "stopped",
            "ref": "",
            "turn": "finished",
            "max_continues": 2,
            "last_kind": "research",
        }
        result = self.invoke(
            "prepare_continue",
            {"autonomy_clear": True, "eligible": True, "reasons": [reason]},
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.read(), self.item)

    def test_multiple_reasons_after_kind_change_cannot_be_resent(self):
        self.item["kind"] = "research"
        self.save()
        common = {
            "turn": "finished",
            "turn_ended_at": "2026-12-18T07:00:00+09:00",
            "max_continues": 2,
        }
        reasons = [
            {**common, "reason": "resume", "ref": "one"},
            {**common, "reason": "stopped", "ref": ""},
        ]
        self.assertEqual(
            self.invoke(
                "prepare_continue",
                {"eligible": True, "autonomy_clear": True, "reasons": reasons},
            ).returncode,
            0,
        )
        repeated = self.invoke(
            "prepare_continue",
            {"eligible": True, "autonomy_clear": True, "reasons": reasons},
        )
        self.assertEqual(
            json.loads(repeated.stdout)["result"],
            ["confirm_delivery", "confirm_delivery"],
        )
        result = self.invoke("preview_continue", reasons[0])
        self.assertEqual(
            json.loads(result.stdout),
            {"result": "confirm_delivery", "last_kind": "research"},
        )
        self.item = self.read()
        self.item["attempts"].append({"result": "failed", "date": NOW})
        self.save()
        result = self.invoke("preview_continue", reasons[0])
        self.assertEqual(
            json.loads(result.stdout),
            {"result": "confirm_delivery", "last_kind": "implementation"},
        )


if __name__ == "__main__":
    unittest.main()
