import http.client
import contextlib
import importlib
import importlib.util
import io
import json
import concurrent.futures
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "dot_codex/skills/task-dispatch/references"
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location(
    "morning_report", ROOT / "morning-report.py"
)
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)
observe = importlib.import_module("morning_observe")
store = importlib.import_module("morning_store")

HEAD = "a" * 40
BASE = "c" * 40
PR = "https://github.com/example/repo/pull/5"
KEY = "gh:example/repo#1"
DISPLAY = {"worker": "worker", "pr": PR, "head": HEAD, "base": BASE}


class MorningReportTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.desk = Path(self.temp.name)
        self.path = self.desk / "report.json"
        self.path.write_text(
            json.dumps(
                {
                    "reportThread": "thread",
                    "items": [
                        {
                            "key": KEY,
                            "group": "project",
                            "title": "title",
                            "summary": "summary",
                        }
                    ],
                }
            )
        )
        self.app = report.App(self.desk, self.path, "thread")
        self.reconcile_patch = patch.object(report.App, "reconcile", autospec=True)
        self.reconcile_patch.start()
        self.addCleanup(self.reconcile_patch.stop)
        observation = {
            "worker": {"thread": "worker", "sendable": True},
            "pr": {"url": PR, "head": HEAD, "base": BASE},
            "checked": "2026-01-01T00:00:00Z",
        }
        with self.app.db() as db:
            store.snapshot(db, KEY, observation, observation["checked"])

    def test_restore_question_requires_same_worker_turn_and_question(self):
        observation = {
            "worker": {"thread": "worker", "turnId": "turn"},
            "question": "予約も対象にする？",
        }
        with self.app.db() as db:
            store.snapshot(db, KEY, observation, "now")
        action = {
            "item": KEY,
            "question": observation["question"],
            "worker": "worker",
            "turn": "turn",
        }
        self.app.action("dismiss-question", action)
        self.app.action("dismiss-question", {**action, "resolved": False})
        self.assertNotIn(KEY, self.app.state()["dismissedQuestions"])
        self.app.action("dismiss-question", action)
        observation["worker"]["turnId"] = "new-turn"
        with self.app.db() as db:
            store.snapshot(db, KEY, observation, "later")
        with self.assertRaises(ValueError):
            self.app.action("dismiss-question", {**action, "resolved": False})
        self.assertEqual(self.app.state()["dismissedQuestions"][KEY]["turn"], "turn")

    def test_question_delivery_keeps_other_question_and_blocks_uncertain_retry(self):
        questions = [
            {
                "id": "source",
                "kind": "decision",
                "text": "収集方法を変える？",
                "reason": "不足",
                "recipient": "person",
                "notify": True,
                "options": [{"text": "変更する", "recommended": True}],
            },
            {
                "id": "login",
                "kind": "action",
                "text": "再ログインする",
                "reason": "",
                "recipient": "person",
                "notify": True,
                "options": [],
            },
        ]
        observation = {
            "worker": {"thread": "worker", "turnId": "original", "sendable": True},
            "pr": {"url": PR, "head": HEAD, "base": BASE},
            "questions": questions,
        }
        with self.app.db() as db:
            store.snapshot(db, KEY, observation, "now")
        action = {
            "item": KEY,
            "worker": "worker",
            "turn": "original",
            "questionId": "source",
            "currentTurn": "original",
            "displayed": DISPLAY,
            "id": str(uuid.uuid4()),
            "choice": "変更する",
            "other": "",
        }
        owner = {"thread": "worker", "turnId": "original", "sendable": True}
        with (
            patch.object(observe, "ledger", return_value=({"pr": PR}, Path("item"))),
            patch.object(observe, "owner", return_value=owner),
            patch.object(observe, "pr_snapshot", return_value=observation["pr"]),
            patch.object(report.delivery, "position", return_value="original"),
            patch.object(threading.Thread, "start"),
            patch.object(self.app, "start_poll"),
        ):
            self.app.action(
                "question-draft",
                {**action, "draft": {"choice": "変更する", "other": ""}},
            )
            self.app.action("question-answer", action)
            with self.app.db() as db:
                store.delivery(db, action["id"], "unknown")
            with self.assertRaises(ValueError):
                self.app.action("question-answer", {**action, "id": str(uuid.uuid4())})
            rows = self.app.state()["questions"]
            self.assertEqual(rows[0]["pending"], action["id"])
            self.assertEqual(rows[0]["draft"]["choice"], "変更する")
            self.assertEqual(rows[1]["state"], "open")
            with self.app.db() as db:
                store.reconciled(db, action["id"], "new-turn")
                store.answer(db, action["id"], "new-turn", "確認しました")
                observation["worker"]["turnId"] = "new-turn"
                store.snapshot(db, KEY, observation | {"questions": []}, "later")
            rows = self.app.state()["questions"]
            self.assertEqual(rows[0]["state"], "completed")
            self.assertEqual(rows[1]["state"], "open")
            self.assertEqual(rows[1]["turn"], "original")
            owner["turnId"] = "new-turn"
            action.update(
                questionId="login", currentTurn="new-turn", id=str(uuid.uuid4())
            )
            with patch.object(report.delivery, "position", return_value="new-turn"):
                self.app.action("question-answer", action)
            with self.app.db() as db:
                sent = db.execute(
                    "SELECT body FROM consultations WHERE id=?", (action["id"],)
                ).fetchone()
            self.assertEqual(sent["body"], "対象の問い: 再ログインする\n回答: 対応した")

    def test_question_not_sent_and_hold_preserve_the_question(self):
        question = {
            "id": "q",
            "kind": "decision",
            "text": "変更する？",
            "reason": "",
            "options": [],
            "notify": True,
            "recipient": "person",
        }
        observation = {
            "worker": {"thread": "worker", "turnId": "turn", "sendable": True},
            "pr": {"url": PR, "head": HEAD, "base": BASE},
            "questions": [question],
        }
        with self.app.db() as db:
            store.snapshot(db, KEY, observation, "now")
        action = {
            "item": KEY,
            "worker": "worker",
            "turn": "turn",
            "questionId": "q",
            "currentTurn": "turn",
            "displayed": DISPLAY,
            "id": str(uuid.uuid4()),
            "choice": "__hold__",
            "other": "",
        }
        with (
            patch.object(observe, "ledger", return_value=({"pr": PR}, Path("item"))),
            patch.object(observe, "owner", return_value=observation["worker"]),
            patch.object(observe, "pr_snapshot", return_value=observation["pr"]),
            patch.object(report.delivery, "position", return_value="turn"),
            patch.object(threading.Thread, "start"),
            patch.object(self.app, "start_poll"),
        ):
            self.app.action(
                "question-draft",
                {**action, "draft": {"choice": "__hold__", "other": ""}},
            )
            self.app.action("question-answer", action)
            with self.app.db() as db:
                store.delivery(db, action["id"], "not_sent")
            row = self.app.state()["questions"][0]
            self.assertEqual(row["state"], "open")
            self.assertEqual(row["draft"]["choice"], "__hold__")
            action["id"] = str(uuid.uuid4())
            self.app.action("question-answer", action)
            with self.app.db() as db:
                sent = db.execute(
                    "SELECT body FROM consultations WHERE id=?", (action["id"],)
                ).fetchone()
                store.delivery(db, action["id"], "sent", "reply-turn")
            self.assertEqual(sent["body"], "対象の問い: 変更する？\n回答: 保留する")
            row = self.app.state()["questions"][0]
            self.assertEqual(row["state"], "open")
            self.assertTrue(row["answer"]["hold"])

    def test_question_dedup_and_cli_do_not_disturb_inflight_delivery(self):
        question = {
            "id": "q",
            "kind": "decision",
            "text": "変更する？",
            "notify": True,
            "recipient": "person",
            "options": [],
        }
        worker = {"thread": "worker", "turnId": "first"}
        with self.app.db() as db:
            store.snapshot(db, KEY, {"worker": worker, "questions": [question]}, "now")
            db.execute(
                "UPDATE questions SET draft=? WHERE id='q'",
                (json.dumps({"other": "保存した下書き"}, ensure_ascii=False),),
            )
            store.snapshot(
                db,
                KEY,
                {
                    "worker": {**worker, "turnId": "second"},
                    "questions": [dict(reversed(list(question.items())))],
                },
                "later",
            )
            self.assertEqual(
                db.execute("SELECT count(*) FROM questions").fetchone()[0], 1
            )
            self.assertEqual(
                json.loads(db.execute("SELECT draft FROM questions").fetchone()[0])[
                    "other"
                ],
                "保存した下書き",
            )
            store.reserve(db, "in-flight", KEY, "worker", None, "本文")
        report.App(self.desk, self.path, "thread", recover=False)
        with self.app.db() as db:
            self.assertTrue(store.delivery(db, "in-flight", "not_sent"))
            self.assertEqual(
                db.execute(
                    "SELECT state FROM consultations WHERE id='in-flight'"
                ).fetchone()[0],
                "not_sent",
            )

    def test_question_options_reject_hidden_values_and_reserved_choices(self):
        q = {
            "id": "q",
            "kind": "decision",
            "text": "変更する？",
            "notify": True,
            "recipient": "person",
            "options": [{"text": "保留する", "kind": "hold", "value": "変更する"}],
        }
        self.assertFalse(observe.valid_questions([q]))
        q["options"] = [{"text": "__other__"}]
        self.assertFalse(observe.valid_questions([q]))
        q["options"] = [{"text": " __other__ ", "kind": "hold"}]
        self.assertFalse(observe.valid_questions([q]))
        q["options"] = [{"text": "変更する"}, {"text": " 変更する "}]
        self.assertFalse(observe.valid_questions([q]))

    def test_space_padded_choice_matches_displayed_option(self):
        question = {
            "id": "q",
            "kind": "decision",
            "text": "変更する？",
            "notify": True,
            "recipient": "person",
            "options": [{"text": " 保留する ", "kind": "hold"}],
        }
        worker = {"thread": "worker", "turnId": "turn", "sendable": True}
        self.assertTrue(observe.valid_questions([question]))
        with self.app.db() as db:
            store.snapshot(db, KEY, {"worker": worker, "questions": [question]}, "now")
        data = {
            "item": KEY,
            "worker": "worker",
            "turn": "turn",
            "questionId": "q",
            "currentTurn": "turn",
            "displayed": {"worker": "worker"},
            "id": str(uuid.uuid4()),
            "choice": " 保留する ",
            "other": "変更する",
        }
        with patch.object(self.app, "send") as send:
            self.app.action("question-answer", data)
        self.assertTrue(send.call_args.kwargs["hold"])
        self.assertIn("回答: 保留する", send.call_args.args[0]["body"])

    def test_action_without_notification_can_finish_for_unsendable_worker(self):
        question = {
            "id": "login",
            "kind": "action",
            "text": "再ログインする",
            "notify": False,
            "recipient": "person",
            "options": [],
        }
        worker = {"thread": "worker", "turnId": "turn", "sendable": False}
        with self.app.db() as db:
            store.snapshot(db, KEY, {"worker": worker, "questions": [question]}, "now")
        data = {
            "item": KEY,
            "worker": "worker",
            "turn": "turn",
            "questionId": "login",
            "currentTurn": "turn",
            "displayed": {"worker": "worker"},
        }
        with (
            patch.object(observe, "ledger", return_value=({}, Path("item"))),
            patch.object(observe, "owner", return_value=worker),
            patch.object(report.delivery, "send") as sender,
        ):
            self.app.action("question-answer", data)
        self.assertEqual(self.app.state()["questions"][0]["state"], "completed")
        sender.assert_not_called()

    def test_coordinator_claim_reply_and_escalate(self):
        questions = [
            {
                "id": "review",
                "kind": "decision",
                "text": "基点をどう選ぶ？",
                "reason": "",
                "options": [],
                "notify": True,
                "recipient": "coordinator",
            },
            {
                "id": "scope",
                "kind": "decision",
                "text": "範囲を確認",
                "reason": "",
                "options": [],
                "notify": True,
                "recipient": "unknown",
            },
        ]
        observation = {
            "worker": {"thread": "worker", "turnId": "turn", "sendable": True},
            "pr": {"url": PR, "head": HEAD, "base": BASE},
            "questions": questions,
        }
        with self.app.db() as db:
            store.snapshot(db, KEY, observation, "now")

        def run(operation, ident, source=""):
            args = [
                "morning-report.py",
                "--desk",
                str(self.desk),
                "--report",
                str(self.path),
                operation,
                KEY,
                "worker",
                "turn",
                ident,
            ]
            with (
                patch.object(sys, "argv", args),
                patch.object(sys, "stdin", io.StringIO(source)),
                contextlib.redirect_stdout(io.StringIO()) as output,
            ):
                report.main()
            return json.loads(output.getvalue())

        with (
            patch.dict(os.environ, {"CODEX_THREAD_ID": "thread"}),
            patch.object(observe, "ledger", return_value=({"pr": PR}, Path("item"))),
            patch.object(observe, "owner", return_value=observation["worker"]),
            patch.object(observe, "pr_snapshot", return_value=observation["pr"]),
            patch.object(report.delivery, "position", return_value="turn"),
            patch.object(
                report.delivery, "send", return_value=("sent", "reply-turn")
            ) as sender,
            patch.object(report.App, "start_poll"),
        ):
            self.assertEqual(run("question-claim", "review")["state"], "claimed")
            self.assertEqual(
                run("question-reply", "review", "origin/main を使う")["state"], "sent"
            )
            self.assertIn("本人の許可ではありません", sender.call_args.args[1])
            self.assertEqual(run("question-claim", "scope")["state"], "claimed")
            proposal = {
                "kind": "decision",
                "text": "収集範囲を広げる？",
                "reason": "対象が不足",
                "options": [],
                "notify": True,
            }
            self.assertEqual(
                run("question-escalate", "scope", json.dumps(proposal))["state"], "open"
            )
        rows = self.app.state()["questions"]
        self.assertEqual(rows[0]["state"], "completed")
        self.assertEqual(rows[1]["data"]["recipient"], "person")
        self.assertEqual(rows[1]["data"]["text"], "収集範囲を広げる？")

    def test_refresh_observes_six_completed_and_stopped_workers(self):
        items = [
            {
                "key": f"gh:example/repo#{n}",
                "group": "project",
                "title": str(n),
                "summary": "朝報時点で進行中",
                "workerTurn": "initial",
            }
            for n in range(1, 7)
        ]
        self.path.write_text(json.dumps({"reportThread": "thread", "items": items}))
        phase = [False]

        def ledger(_desk, key):
            return (
                {
                    "status": "running",
                    "worker_thread": key,
                    "completion_target": "implementation",
                },
                Path("item"),
            )

        def owner(_desk, key, _entry, _path):
            number = int(key.split("#")[1])
            if not phase[0]:
                return {
                    "thread": key,
                    "turnId": "same-turn",
                    "turn": "inProgress",
                    "status": "active",
                }
            record = {
                "outcome": "completed" if number <= 4 else "stopped",
                "question": "設定を変更するか" if number == 1 else None,
            }
            record.update(
                {
                    "commit": HEAD,
                    "tests": {"status": "passed", "evidence": "対象テスト成功"},
                }
                if number <= 4
                else {"reason": "環境を準備できない"}
            )
            return {
                "thread": key,
                "turnId": "same-turn",
                "turn": "completed",
                "status": "idle",
                "completionTarget": "implementation",
                "report": "朝報結果: " + json.dumps(record, ensure_ascii=False),
            }

        with (
            patch.object(observe, "ledger", side_effect=ledger),
            patch.object(observe, "owner", side_effect=owner),
            patch.object(observe, "crew_states", return_value={}),
            patch.object(
                observe,
                "completion_evidence",
                return_value={"commit": HEAD, "base": BASE, "checkout": "/tmp/fake"},
            ),
        ):
            self.app.refresh_lock.acquire()
            self.app._refresh()
            before = self.app.state()
            self.assertTrue(
                all(
                    i["observation"]["worker"]["status"] == "active"
                    for i in before["items"]
                )
            )
            phase[0] = True
            self.app.refresh_lock.acquire()
            self.app._refresh()
            after = self.app.state()
        self.assertEqual(
            [i["observation"].get("completion") for i in after["items"]],
            ["verified"] * 4 + ["stopped"] * 2,
        )
        self.assertEqual(
            [i["observation"].get("question") for i in after["items"]],
            ["設定を変更するか"] + [None] * 5,
        )
        self.assertEqual(len(after["recentChanges"]), 6)
        first_labels = next(
            c["labels"] for c in after["recentChanges"] if c["key"].endswith("#1")
        )
        self.assertIn("新しい回答", first_labels)
        self.assertIn("到達を確認", first_labels)
        self.assertNotIn("完了", first_labels)
        self.assertTrue(all(i["summary"] == "朝報時点で進行中" for i in after["items"]))

    def test_legacy_seventeen_survive_refresh_and_restart(self):
        items = [
            {
                "key": f"gh:example/repo#{n}",
                "group": "project",
                "title": str(n),
                "summary": "朝の記録",
            }
            for n in range(1, 18)
        ]
        self.path.write_text(json.dumps({"reportThread": "thread", "items": items}))
        with self.app.db() as db:
            for item in items:
                n = int(item["key"].split("#")[1])
                store.snapshot(
                    db,
                    item["key"],
                    {
                        "worker": {
                            "thread": item["key"],
                            "turn": "completed",
                            "report": f"旧回答 {n}",
                        },
                        "checked": "2026-01-01T00:00:00Z",
                    },
                    "2026-01-01T00:00:00Z",
                )

        def ledger(_desk, key):
            return {"worker_thread": key, "completion_target": "implementation"}, Path(
                "item"
            )

        def owner(_desk, key, _entry, _path):
            n = int(key.split("#")[1])
            return {
                "thread": key,
                "turnId": f"turn-{n}",
                "turn": "completed",
                "status": "idle",
                "report": f"旧回答 {n}",
            }

        with (
            patch.object(observe, "ledger", side_effect=ledger),
            patch.object(observe, "owner", side_effect=owner),
            patch.object(observe, "crew_states", return_value={}),
            patch.object(observe, "completion_evidence", return_value={"commit": HEAD}),
        ):
            self.app.refresh_lock.acquire()
            self.app._refresh(initial=True)
            self.assertEqual(self.app.state()["recentChanges"], [])
            with self.app.db() as db:
                for n, item in enumerate(items, 1):
                    record = (
                        {"question": "方針を選ぶ"}
                        if n <= 6
                        else {
                            "outcome": "stopped",
                            "reason": "環境待ち",
                            "question": None,
                        }
                        if n <= 10
                        else {
                            "outcome": "completed",
                            "commit": HEAD,
                            "tests": {"status": "passed", "evidence": "対象テスト成功"},
                            "question": None,
                        }
                    )
                    db.execute(
                        "INSERT INTO assessments VALUES (?, ?, ?, ?)",
                        (
                            item["key"],
                            item["key"],
                            f"turn-{n}",
                            json.dumps(record, ensure_ascii=False),
                        ),
                    )
            for app in (self.app, report.App(self.desk, self.path, "thread")):
                app.refresh_lock.acquire()
                app._refresh(initial=True)
                observations = [item["observation"] for item in app.state()["items"]]
                self.assertEqual(sum(bool(o.get("question")) for o in observations), 6)
                self.assertEqual(
                    sum(o.get("completion") == "stopped" for o in observations), 4
                )
                self.assertEqual(
                    sum(o.get("completion") == "verified" for o in observations), 7
                )

    def test_reconciliation_reserves_once_and_survives_uncertain_delivery(self):
        self.reconcile_patch.stop()
        observation = {
            "worker": {
                "thread": "worker",
                "turnId": "turn",
                "turn": "completed",
                "status": "idle",
            },
            "completion": "unknown",
            "checked": "2026-01-01T00:00:00Z",
        }
        with self.app.db() as db:
            store.snapshot(db, KEY, observation, observation["checked"])
        with patch.object(
            report.delivery, "send", return_value=("unknown", None)
        ) as send:
            self.app.reconcile(self.app.report()["items"], notify=False)
            self.assertEqual(send.call_count, 0)
            self.app.reconcile(self.app.report()["items"])
            self.app.reconcile(self.app.report()["items"])
            self.assertEqual(send.call_count, 1)
        restarted = report.App(self.desk, self.path, "thread")
        self.assertEqual(
            restarted.state()["items"][0]["observation"]["handoff"]["state"],
            "delivery_unknown",
        )

    def test_question_assessment_and_reconciliation_follow_current_snapshot(self):
        self.reconcile_patch.stop()
        entry = {"worker_thread": "worker", "completion_target": "implementation"}
        worker = {
            "thread": "worker",
            "turnId": "turn",
            "turn": "completed",
            "status": "idle",
            "report": '朝報結果: {"outcome":"completed","commit":"'
            + HEAD
            + '","tests":{"status":"passed","evidence":"対象テスト成功"}}',
        }
        args = [
            "morning-report.py",
            "--desk",
            str(self.desk),
            "--report",
            str(self.path),
        ]
        with (
            patch.object(observe, "ledger", return_value=(entry, Path("item"))),
            patch.object(observe, "owner", return_value=worker),
            patch.object(observe, "crew_states", return_value={}),
            patch.object(
                observe, "completion_evidence", return_value={"commit": HEAD}
            ) as proof,
            patch.object(
                report.delivery, "send", return_value=("sent", "notice")
            ) as send,
            patch.dict(os.environ, {"CODEX_THREAD_ID": "thread"}),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.app.refresh_lock.acquire()
            self.app._refresh(initial=True)
            with self.app.db() as db:
                self.assertEqual(
                    db.execute("SELECT state FROM reconciliation").fetchone()[0],
                    "pending",
                )
            with patch.object(
                sys, "argv", args + ["reconcile-claim", KEY, "worker", "turn"]
            ):
                report.main()
            with (
                patch.object(sys, "argv", args + ["assess", KEY, "worker", "turn"]),
                patch.object(sys, "stdin", io.StringIO('{"question":null}')),
            ):
                report.main()
            self.app.refresh_lock.acquire()
            self.app._refresh()
            self.assertEqual(send.call_count, 0)
            self.assertEqual(
                self.app.state()["items"][0]["observation"]["completion"], "verified"
            )
            proof.return_value = None
            self.app.refresh_lock.acquire()
            self.app._refresh(initial=True)
            with self.app.db() as db:
                self.assertEqual(
                    db.execute("SELECT state FROM reconciliation").fetchone()[0],
                    "pending",
                )
            worker["turnId"] = "next-turn"
            worker["report"] = worker["report"][:-1] + ',"question":null}'
            proof.return_value = {"commit": HEAD}
            self.app.refresh_lock.acquire()
            self.app._refresh()
            self.assertEqual(send.call_count, 0)
            with self.app.db() as db:
                self.assertEqual(
                    db.execute(
                        "SELECT count(*) FROM reconciliation WHERE state != 'resolved'"
                    ).fetchone()[0],
                    0,
                )

            entry.pop("completion_target")
            entry["pr"] = PR
            worker.update(turnId="legacy", report="確認しました")
            with patch.object(
                observe,
                "pr_snapshot",
                return_value={
                    "url": PR,
                    "head": HEAD,
                    "base": BASE,
                    "state": "OPEN",
                    "draft": False,
                },
            ):
                self.app.refresh_lock.acquire()
                self.app._refresh(initial=True)
                with patch.object(
                    sys, "argv", args + ["reconcile-claim", KEY, "worker", "legacy"]
                ):
                    report.main()
                with (
                    patch.object(
                        sys, "argv", args + ["assess", KEY, "worker", "legacy"]
                    ),
                    patch.object(sys, "stdin", io.StringIO('{"question":null}')),
                ):
                    report.main()
                for refresh in (False, True):
                    if refresh:
                        self.app.refresh_lock.acquire()
                        self.app._refresh()
                    obs = self.app.state()["items"][0]["observation"]
                    self.assertTrue(obs["prRequired"])
                    self.assertIsNone(obs["question"])
                    self.assertNotIn("completion", obs)
                    self.assertNotIn("handoff", obs)
                send.assert_not_called()

    def test_completion_evidence_uses_worktree_creation_not_current_remote_head(self):
        home = self.desk / "home"
        repo = home / "repository"
        checkout = home / ".codex/worktrees/abcd/repo"
        repo.mkdir(parents=True)
        checkout.parent.mkdir(parents=True)

        def git(cwd, *args):
            return subprocess.run(
                ["git", "-C", str(cwd), *args],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()

        git(repo, "init", "-b", "main")
        git(repo, "config", "user.name", "Example")
        git(repo, "config", "user.email", "example@example.test")
        git(repo, "remote", "add", "origin", "https://github.com/example/repo.git")
        (repo / "file").write_text("base")
        git(repo, "add", "file")
        git(repo, "commit", "-m", "base")
        base = git(repo, "rev-parse", "HEAD")
        git(repo, "worktree", "add", "--detach", str(checkout), base)
        created = time.time()
        git(checkout, "switch", "-c", "task-branch")
        (checkout / "file").write_text("task")
        git(checkout, "commit", "-am", "task")
        head = git(checkout, "rev-parse", "HEAD")
        (repo / "file").write_text("unrelated main change")
        git(repo, "commit", "-am", "advance main")
        git(
            repo,
            "update-ref",
            "refs/remotes/origin/main",
            git(repo, "rev-parse", "HEAD"),
        )
        git(
            repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main"
        )
        worker = {
            "cwd": str(checkout),
            "createdAt": created,
            "turnStartedAt": created,
            "reportAt": time.time(),
            "completionTarget": "implementation",
            "thread": "worker",
            "turnId": "work-turn",
            "turn": "completed",
            "status": "idle",
        }
        with patch.object(Path, "home", return_value=home):
            proof = observe.completion_evidence({}, KEY, worker, head)
            self.assertEqual((proof["base"], proof["commit"]), (base, head))
            git(
                repo,
                "remote",
                "set-url",
                "origin",
                "ssh://git@github.com/example/repo.git",
            )
            self.assertIsNotNone(observe.completion_evidence({}, KEY, worker, head))
            resumed = {
                **worker,
                "turnId": "continuation",
                "turnStartedAt": time.time() + 10,
                "reportAt": time.time() + 20,
                "previousTurn": {
                    "id": "work-turn",
                    "startedAt": created,
                    "completedAt": time.time(),
                    "report": "コミット " + head,
                },
            }
            record = {
                "outcome": "completed",
                "commit": head,
                "question": None,
                "tests": {"status": "passed", "evidence": "対象テスト成功"},
            }
            self.assertEqual(
                observe.assess({}, KEY, resumed, record)["completion"], "verified"
            )
            self.assertEqual(
                observe.assess(
                    {},
                    KEY,
                    {
                        **resumed,
                        "previousTurn": {
                            **resumed["previousTurn"],
                            "report": "別の作業",
                        },
                    },
                    record,
                )["completion"],
                "unknown",
            )
            self.assertEqual(
                observe.assess(
                    {},
                    KEY,
                    resumed,
                    {**record, "tests": {"status": "not_run", "evidence": "未実施"}},
                )["completion"],
                "unknown",
            )
            self.assertIsNone(
                observe.completion_evidence(
                    {}, KEY, {**worker, "createdAt": created + 1000}, head
                )
            )
            self.assertIsNone(
                observe.completion_evidence(
                    {},
                    KEY,
                    {
                        **worker,
                        "turnStartedAt": time.time() + 10,
                        "reportAt": time.time() + 20,
                    },
                    head,
                )
            )
            self.assertIsNone(observe.completion_evidence({}, KEY, worker, base))
            self.assertIsNone(
                observe.completion_evidence({}, "gh:other/repo#1", worker, head)
            )
            first_worker = {
                **worker,
                "report": "朝報結果: "
                + json.dumps(
                    {
                        "outcome": "completed",
                        "commit": head,
                        "question": None,
                        "tests": {"status": "passed", "evidence": "対象テスト成功"},
                    }
                ),
            }
            next_worker = {
                **worker,
                "turnId": "consultation",
                "turnStartedAt": time.time() + 10,
                "reportAt": time.time() + 20,
                "report": "回答です\n朝報の確認事項（なし）",
            }
            with (
                patch.object(
                    observe,
                    "ledger",
                    return_value=(
                        {"status": "running", "completion_target": "implementation"},
                        Path("item"),
                    ),
                ),
                patch.object(observe, "owner", side_effect=[first_worker, next_worker]),
            ):
                first = observe.observe(self.desk, {"key": KEY}, reviews={})
                second = observe.observe(
                    self.desk, {"key": KEY}, previous=first, reviews={}
                )
            self.assertEqual(second["completion"], "verified")
            self.assertIsNone(second["question"])
            self.assertEqual(second["evidence"]["turn"], "work-turn")
            (checkout / "file").write_text("uncommitted")
            self.assertIsNone(observe.completion_evidence({}, KEY, worker, head))

    def test_completion_scope_tracks_current_request_and_continuation(self):
        implementation = {
            "kind": "implementation",
            "completion_target": "implementation",
        }
        draft = {"kind": "implementation", "completion_target": "draft_pr"}
        launched_implementation = {
            "launchKind": "implementation",
            "launchTarget": "implementation",
        }
        launched_draft = {
            "launchKind": "implementation",
            "launchTarget": "draft_pr",
            "hasContinuation": True,
        }
        self.assertIsNone(observe.completion_scope(draft, launched_implementation))
        self.assertIsNone(observe.completion_scope(implementation, launched_draft))
        continued = {
            **launched_draft,
            "turnScope": {"kind": "implementation", "target": "implementation"},
        }
        self.assertEqual(
            observe.completion_scope(implementation, continued), "implementation"
        )
        self.assertIsNone(observe.completion_scope(draft, continued))
        turn = {
            "id": "t",
            "items": [
                {
                    "type": "userMessage",
                    "content": [
                        {
                            "type": "text",
                            "text": "進めてよい範囲: implementation\n朝報の作業種別: implementation",
                        }
                    ],
                }
            ],
        }
        self.assertEqual(
            observe.continuation_scope("worker", turn),
            {"kind": "implementation", "target": "implementation"},
        )
        self.assertIsNone(
            observe.completion_scope(
                implementation,
                {"launchKind": "research", "launchTarget": "implementation"},
            )
        )
        manual = {
            "scope": {
                "kind": "implementation",
                "target": "implementation",
                "evidence": "担当への続行依頼を確認",
            }
        }
        self.assertEqual(
            observe.completion_scope(implementation, launched_draft, manual),
            "implementation",
        )
        self.assertIsNone(
            observe.completion_scope(draft, launched_implementation, manual)
        )

    def test_unassigned_launch_failure_action_disappears_when_owner_is_known(self):
        dispatch_spec = importlib.util.spec_from_file_location(
            "dispatch_state_for_morning", ROOT / "dispatch-state.py"
        )
        dispatch = importlib.util.module_from_spec(dispatch_spec)
        dispatch_spec.loader.exec_module(dispatch)
        entry = {
            "key": KEY,
            "status": "running",
            "worker_thread": "",
            "attempts": [
                {"result": "launch_requested", "date": "2026-01-01T00:00:00Z"}
            ],
        }
        dispatch.reconcile(
            entry,
            {
                "issue": "open",
                "discovered_pr": "",
                "pr": "none",
                "launch_state": "pending",
            },
            "2026-01-01T00:01:00Z",
        )
        self.assertEqual(entry["status"], "needs_decision")
        with (
            patch.object(observe, "ledger", return_value=(entry, Path("item"))),
            patch.object(observe, "owner", return_value={"sendable": False}),
        ):
            result = observe.observe(self.desk, {"key": KEY}, reviews={})
        self.assertEqual(result["unassignedAction"], "Appで起動結果を確認する")
        with self.app.db() as db:
            store.snapshot(db, KEY, result, result["checked"])
        self.app.action(
            "dismiss-question",
            {
                "item": KEY,
                "question": "Appで起動結果を確認する",
                "worker": None,
                "turn": None,
            },
        )
        self.assertEqual(
            self.app.state()["dismissedQuestions"][KEY]["question"],
            "Appで起動結果を確認する",
        )
        entry["next_action"] = "PR作成の判断待ち"
        with (
            patch.object(observe, "ledger", return_value=(entry, Path("item"))),
            patch.object(observe, "owner", return_value={"sendable": False}),
        ):
            result = observe.observe(self.desk, {"key": KEY}, reviews={})
        self.assertIsNone(result["unassignedAction"])
        entry["question"] = "実行環境の設定を変更する"
        with (
            patch.object(observe, "ledger", return_value=(entry, Path("item"))),
            patch.object(observe, "owner", return_value={"sendable": False}),
        ):
            result = observe.observe(
                self.desk,
                {"key": KEY, "question": entry["question"], "questionKind": "action"},
                reviews={},
            )
        self.assertEqual(result["unassignedAction"], entry["question"])
        entry["worker_thread"] = "worker"
        with (
            patch.object(observe, "ledger", return_value=(entry, Path("item"))),
            patch.object(observe, "owner", return_value={"thread": "worker"}),
        ):
            result = observe.observe(self.desk, {"key": KEY}, reviews={})
        self.assertIsNone(result["unassignedAction"])

    def test_question_and_completion_evidence_are_independent(self):
        worker = {"turn": "completed", "turnId": "t", "status": "idle"}
        question_only = observe.result_record(
            '朝報結果: {"question":"設定を変える", "questionKind":"action"}'
        )
        assessed = observe.assess({}, KEY, worker, question_only)
        self.assertEqual(assessed["completion"], "unknown")
        self.assertEqual(
            (assessed["question"], assessed["questionKind"]), ("設定を変える", "action")
        )
        completion_only = observe.result_record(
            '朝報結果: {"outcome":"completed", "commit":"' + HEAD + '"}'
        )
        with patch.object(
            observe, "completion_evidence", return_value={"commit": HEAD}
        ):
            assessed = observe.assess({}, KEY, worker, completion_only)
            self.assertEqual(assessed["completion"], "unknown")
            completion_only["tests"] = {
                "status": "passed",
                "evidence": "対象テスト成功",
            }
            assessed = observe.assess({}, KEY, worker, completion_only)
        self.assertEqual(assessed["completion"], "verified")
        self.assertNotIn("question", assessed)
        self.assertIsNone(
            observe.assess({}, KEY, {**worker, "status": "active"}, question_only)
        )

    def test_stopped_with_pr_preserves_reason_and_ci_evidence(self):
        worker = {
            "thread": "worker",
            "turnId": "t",
            "turn": "completed",
            "status": "idle",
            "report": '朝報結果: {"outcome":"stopped","reason":"環境を準備できない","question":null}',
        }
        pull = {
            "url": PR,
            "head": HEAD,
            "base": BASE,
            "state": "OPEN",
            "ci": "CI失敗",
            "merge": "DIRTY",
        }
        with (
            patch.object(observe, "ledger", return_value=({"pr": PR}, Path("item"))),
            patch.object(observe, "owner", return_value=worker),
            patch.object(observe, "pr_snapshot", return_value=pull),
        ):
            value = observe.observe(self.desk, {"key": KEY}, reviews={})
        self.assertEqual(value["completion"], "stopped")
        self.assertEqual(value["completionReason"], "環境を準備できない")
        self.assertEqual((value["pr"]["ci"], value["pr"]["merge"]), ("CI失敗", "DIRTY"))

    def test_send_resolves_target_and_rejects_stale_head(self):
        sent = threading.Event()
        calls = []

        def fake_send(worker, prompt):
            calls.append((worker, prompt))
            sent.set()
            return "unknown", None

        with (
            patch.object(
                observe, "ledger", return_value=({"pr": PR}, Path("item.yaml"))
            ),
            patch.object(
                observe, "owner", return_value={"thread": "worker", "sendable": True}
            ),
            patch.object(
                observe, "pr_snapshot", return_value={"head": "b" * 40, "base": BASE}
            ),
        ):
            with self.assertRaisesRegex(ValueError, "対象版が変わりました"):
                self.app.send(
                    {
                        "item": KEY,
                        "id": str(uuid.uuid4()),
                        "body": "question",
                        "mode": "質問",
                        "displayed": DISPLAY,
                    }
                )
        self.assertFalse(calls)

        ident = str(uuid.uuid4())
        data = {
            "item": KEY,
            "id": ident,
            "body": "question",
            "mode": "質問",
            "worker": "attacker",
            "displayed": DISPLAY,
        }
        with (
            patch.object(
                observe, "ledger", return_value=({"pr": PR}, Path("item.yaml"))
            ),
            patch.object(
                observe, "owner", return_value={"thread": "worker", "sendable": True}
            ),
            patch.object(
                observe, "pr_snapshot", return_value={"head": HEAD, "base": BASE}
            ),
            patch.object(report.delivery, "position", return_value="previous-turn"),
            patch.object(self.app, "start_poll") as poll,
            patch.object(report.delivery, "send", side_effect=fake_send),
        ):
            self.app.send(data)
            self.assertTrue(sent.wait(2))
            self.app.send(data)
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                with self.app.db() as db:
                    state = db.execute(
                        "SELECT state FROM consultations WHERE id=?", (ident,)
                    ).fetchone()["state"]
                if state == "unknown":
                    break
                time.sleep(0.01)
            self.assertEqual(state, "unknown")
            poll.assert_not_called()
            with self.app.db() as db:
                db.execute(
                    "UPDATE consultations SET state='unread' WHERE id=?", (ident,)
                )
            repeated = self.app.send({**data, "id": str(uuid.uuid4()), "mode": "相談"})
            self.assertEqual(repeated, {"id": ident, "reused": True})
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], "worker")
        self.assertEqual(calls[0][1], "question")
        with self.app.db() as db:
            row = db.execute(
                "SELECT * FROM consultations WHERE id=?", (ident,)
            ).fetchone()
        self.assertEqual(row["state"], "unread")
        self.assertEqual(row["wire_format"], "raw")

    def test_raw_same_turn_remains_unknown_without_request_marker(self):
        ident = str(uuid.uuid4())
        with self.app.db() as db:
            store.reserve(
                db,
                ident,
                KEY,
                "worker",
                HEAD,
                "question",
                "相談",
                "same-turn",
                PR,
                BASE,
                wire_format="raw",
            )
            store.delivery(db, ident, "unknown", "same-turn")
        with (
            patch.object(report.delivery, "observe_turn") as observe_turn,
        ):
            self.app._poll(ident)
        observe_turn.assert_not_called()
        with self.app.db() as db:
            row = db.execute(
                "SELECT * FROM consultations WHERE id=?", (ident,)
            ).fetchone()
        self.assertEqual(
            (row["state"], row["turn"], row["answer"]), ("unknown", "same-turn", None)
        )

    def test_raw_unknown_does_not_match_a_similar_or_identical_message(self):
        ident = str(uuid.uuid4())
        with self.app.db() as db:
            store.reserve(
                db,
                ident,
                KEY,
                "worker",
                HEAD,
                "same body",
                "相談",
                "before",
                PR,
                BASE,
                wire_format="raw",
            )
            store.delivery(db, ident, "unknown")
        with (
            patch.object(report.delivery, "find_delivery") as find_delivery,
            patch.object(report.delivery, "find_receipt") as find_receipt,
        ):
            self.app._poll(ident)
        find_delivery.assert_not_called()
        find_receipt.assert_not_called()
        with self.app.db() as db:
            row = db.execute(
                "SELECT * FROM consultations WHERE id=?", (ident,)
            ).fetchone()
        self.assertEqual((row["state"], row["answer"]), ("unknown", None))

    def test_only_recoverable_deliveries_are_polled(self):
        rows = [
            (str(uuid.uuid4()), state, fmt)
            for state, fmt in (
                ("unknown", "raw"),
                ("unknown", "legacy"),
                ("sent", "raw"),
            )
        ]
        with self.app.db() as db:
            for ident, state, fmt in rows:
                store.reserve(db, ident, KEY, ident, HEAD, "body", wire_format=fmt)
                store.delivery(db, ident, state, "after")
        expected = {rows[1][0], rows[2][0]}
        with patch.object(self.app, "start_poll") as poll:
            self.app.state()
            self.assertEqual({call.args[0] for call in poll.call_args_list}, expected)
        with patch.object(report.App, "start_poll") as poll:
            report.App(self.desk, self.path, "thread")
            self.assertEqual({call.args[0] for call in poll.call_args_list}, expected)
        with (
            patch.object(report.delivery, "send", return_value=("unknown", None)),
            patch.object(self.app, "start_poll") as poll,
        ):
            self.app._send(
                rows[0][0],
                {"key": KEY},
                "worker",
                HEAD,
                "body",
                "相談",
                PR,
                BASE,
                "before",
                "raw",
            )
            poll.assert_not_called()

    def test_raw_distinct_turn_accepts_plain_final_answer(self):
        ident = str(uuid.uuid4())
        with self.app.db() as db:
            store.reserve(
                db,
                ident,
                KEY,
                "worker",
                HEAD,
                "question",
                "相談",
                "before",
                PR,
                BASE,
                wire_format="raw",
            )
            store.delivery(db, ident, "sent", "after")
        with patch.object(
            report.delivery, "observe_turn", return_value=("answered", "本文だけの回答")
        ):
            self.app._poll(ident)
        with self.app.db() as db:
            row = db.execute(
                "SELECT * FROM consultations WHERE id=?", (ident,)
            ).fetchone()
        self.assertEqual(
            (row["state"], row["turn"], row["answer"]),
            ("unread", "after", "本文だけの回答"),
        )

    def test_send_rejects_older_display_even_if_refresh_succeeded(self):
        changed = {
            "worker": {"thread": "new-worker", "sendable": True},
            "pr": {"url": PR, "head": "b" * 40, "base": BASE},
            "checked": "now",
        }
        with self.app.db() as db:
            store.snapshot(db, KEY, changed, "now")
        with patch.object(observe, "ledger") as ledger:
            with self.assertRaisesRegex(ValueError, "表示後に"):
                self.app.send(
                    {
                        "item": KEY,
                        "id": str(uuid.uuid4()),
                        "body": "question",
                        "mode": "質問",
                        "displayed": DISPLAY,
                    }
                )
            ledger.assert_not_called()

    def test_same_turn_waits_for_explicit_receipt_before_attributing_answer(self):
        ident = str(uuid.uuid4())
        with self.app.db() as db:
            store.save_draft(db, KEY, "question")
            store.reserve(
                db,
                ident,
                KEY,
                "worker",
                HEAD,
                "question",
                "質問",
                "same-turn",
                PR,
                BASE,
            )
        with (
            patch.object(report.delivery, "send", return_value=("sent", "same-turn")),
            patch.object(self.app, "start_poll"),
        ):
            self.app._send(
                ident,
                {"key": KEY},
                "worker",
                HEAD,
                "question",
                "質問",
                PR,
                BASE,
                "same-turn",
            )
        with self.app.db() as db:
            row = db.execute(
                "SELECT * FROM consultations WHERE id=?", (ident,)
            ).fetchone()
            self.assertEqual((row["state"], row["turn"]), ("unknown", "same-turn"))
            self.assertEqual(
                db.execute("SELECT body FROM drafts WHERE item=?", (KEY,)).fetchone()[
                    0
                ],
                "question",
            )
        with (
            patch.object(
                report.delivery,
                "observe_turn",
                side_effect=[
                    ("answered", "unrelated response"),
                    ("answered", "answer\n朝報の依頼番号: " + ident),
                ],
            ),
            patch.object(report.time, "sleep"),
        ):
            self.app._poll(ident)
        with self.app.db() as db:
            row = db.execute(
                "SELECT * FROM consultations WHERE id=?", (ident,)
            ).fetchone()
            self.assertEqual((row["state"], row["answer"]), ("unread", "answer"))
            self.assertIsNone(
                db.execute("SELECT body FROM drafts WHERE item=?", (KEY,)).fetchone()
            )

    def test_distinct_turn_rejects_conflicting_receipt_but_accepts_missing_or_matching(
        self,
    ):
        for suffix, marker, expected_state in (
            ("missing", "", "unread"),
            ("matching", "matching", "unread"),
            ("different", "different", "unknown"),
        ):
            ident = str(uuid.uuid4())
            item = KEY + suffix
            with self.app.db() as db:
                store.save_draft(db, item, "question")
                store.reserve(
                    db,
                    ident,
                    item,
                    "worker-" + suffix,
                    HEAD,
                    "question",
                    "質問",
                    "before",
                    PR,
                    BASE,
                )
                store.delivery(db, ident, "sent", "turn-" + suffix)
            answer = "answer"
            if marker:
                answer += "\n朝報の依頼番号: " + (
                    ident if marker == "matching" else str(uuid.uuid4())
                )
            with patch.object(
                report.delivery, "observe_turn", return_value=("answered", answer)
            ):
                self.app._poll(ident)
            with self.app.db() as db:
                row = db.execute(
                    "SELECT * FROM consultations WHERE id=?", (ident,)
                ).fetchone()
                self.assertEqual(row["state"], expected_state)
                if expected_state == "unread":
                    self.assertEqual(row["answer"], "answer")
                else:
                    self.assertNotEqual(row["answer"], answer)
                    self.assertIn("一致しない", row["answer"])
                    self.assertEqual(
                        db.execute(
                            "SELECT body FROM drafts WHERE item=?", (item,)
                        ).fetchone()[0],
                        "question",
                    )

    def test_team_selection_is_fixed_and_unique_pending_can_be_read(self):
        ident = str(uuid.uuid4())
        with self.app.db() as db:
            store.save_draft(db, "__team__", "question")
        result = self.app.action(
            "team", {"id": ident, "items": [KEY], "body": "question"}
        )
        self.assertEqual(result["waiting"], 1)
        with self.app.db() as db:
            row = db.execute(
                "SELECT * FROM team_requests WHERE id=?", (ident,)
            ).fetchone()
        self.assertEqual(json.loads(row["targets"])[0]["key"], KEY)
        command = [
            sys.executable,
            str(ROOT / "morning-report.py"),
            "--desk",
            str(self.desk),
            "--report",
            str(self.path),
            "team-read",
        ]
        read = subprocess.run(
            command,
            env=dict(os.environ, CODEX_THREAD_ID="thread"),
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(
            (json.loads(read.stdout)["id"], json.loads(read.stdout)["body"]),
            (ident, "question"),
        )
        with self.assertRaises(ValueError):
            self.app.action(
                "team",
                {"id": str(uuid.uuid4()), "items": ["manual:other"], "body": "x"},
            )

    def test_team_exclusion_and_retried_submission(self):
        other = "gh:example/repo#2"
        manifest = json.loads(self.path.read_text())
        manifest["items"].append(
            {"key": other, "group": "other", "title": "other", "summary": "summary"}
        )
        self.path.write_text(json.dumps(manifest))
        self.app.action("exclude", {"groups": ["project"], "hideDone": False})
        with self.assertRaisesRegex(ValueError, "除外中"):
            self.app.action("team-selection", {"items": [KEY, other]})
        with self.assertRaisesRegex(ValueError, "除外中"):
            self.app.action(
                "team", {"id": str(uuid.uuid4()), "items": [KEY, other], "body": "same"}
            )

        def save(_):
            return self.app.action(
                "team", {"id": str(uuid.uuid4()), "items": [other], "body": "same"}
            )

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(save, range(2)))
        self.assertEqual(results[0]["id"], results[1]["id"])
        with self.app.db() as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM team_requests").fetchone()[0], 1
            )

    def test_two_workers_answer_out_of_order_and_survive_reopen(self):
        other = "gh:example/repo#2"
        manifest = json.loads(self.path.read_text())
        manifest["items"].append(
            {
                "key": other,
                "group": "project",
                "title": "other",
                "summary": "other summary",
            }
        )
        self.path.write_text(json.dumps(manifest))
        with self.app.db() as db:
            store.snapshot(
                db,
                other,
                {
                    "worker": {"thread": "worker-b", "sendable": True},
                    "pr": {"url": PR, "head": HEAD, "base": BASE},
                    "checked": "2026-01-01T00:00:00Z",
                },
                "2026-01-01T00:00:00Z",
            )
        release_a = threading.Event()

        def owner(_desk, key, _entry, _path):
            return {"thread": "worker" if key == KEY else "worker-b", "sendable": True}

        def read_turn(worker, turn):
            if worker == "worker":
                release_a.wait(3)
            return "answered", "answer " + worker

        ids = [str(uuid.uuid4()), str(uuid.uuid4())]
        with (
            patch.object(
                observe, "ledger", return_value=({"pr": PR}, Path("item.yaml"))
            ),
            patch.object(observe, "owner", side_effect=owner),
            patch.object(
                observe, "pr_snapshot", return_value={"head": HEAD, "base": BASE}
            ),
            patch.object(report.delivery, "position", return_value="previous-turn"),
            patch.object(
                report.delivery,
                "send",
                side_effect=lambda worker, prompt: ("sent", "turn-" + worker),
            ),
            patch.object(report.delivery, "observe_turn", side_effect=read_turn),
        ):
            self.app.send(
                {
                    "item": KEY,
                    "id": ids[0],
                    "body": "question A",
                    "mode": "質問",
                    "displayed": DISPLAY,
                }
            )
            self.app.send(
                {
                    "item": other,
                    "id": ids[1],
                    "body": "question B",
                    "mode": "質問",
                    "displayed": {**DISPLAY, "worker": "worker-b"},
                }
            )
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                with self.app.db() as db:
                    rows = {
                        row["id"]: dict(row)
                        for row in db.execute("SELECT * FROM consultations")
                    }
                if (
                    rows.get(ids[1], {}).get("state") == "unread"
                    and rows.get(ids[0], {}).get("state") == "sent"
                ):
                    break
                time.sleep(0.01)
            self.assertEqual(rows[ids[1]]["answer"], "answer worker-b")
            self.assertEqual(rows[ids[0]]["state"], "sent")
            release_a.set()
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                with self.app.db() as db:
                    rows = {
                        row["id"]: dict(row)
                        for row in db.execute("SELECT * FROM consultations")
                    }
                if rows[ids[0]]["state"] == "unread":
                    break
                time.sleep(0.01)
            self.assertEqual(rows[ids[0]]["answer"], "answer worker")
        reopened = report.App(self.desk, self.path, "thread")
        self.assertEqual(
            [row["state"] for row in reopened.state()["consultations"]],
            ["unread", "unread"],
        )

    def test_http_rejects_cross_origin_and_arbitrary_paths(self):
        token = "/secret/"
        try:
            server = ThreadingHTTPServer(
                ("127.0.0.1", 0), report.handler(self.app, token)
            )
        except PermissionError:
            self.skipTest("loopback binding is unavailable in this sandbox")
        server.expected_host = "127.0.0.1:" + str(server.server_port)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def request(method, path, headers, body=None):
            conn = http.client.HTTPConnection(
                "127.0.0.1", server.server_port, timeout=2
            )
            conn.request(method, path, body=body, headers=headers)
            result = conn.getresponse()
            status, content = result.status, result.read()
            conn.close()
            return status, content

        host = server.expected_host
        self.assertEqual(
            request("GET", token + "state", {"Host": "attacker.test"})[0], 403
        )
        self.assertEqual(request("GET", "/wrong/state", {"Host": host})[0], 404)
        headers = {
            "Host": host,
            "Origin": "https://attacker.test",
            "Content-Type": "application/json",
        }
        self.assertEqual(request("POST", token + "refresh", headers, "{}")[0], 403)
        headers["Origin"] = "http://" + host
        headers["Content-Type"] = "text/plain"
        self.assertEqual(request("POST", token + "refresh", headers, "{}")[0], 403)
        self.assertEqual(request("GET", token + "state", {"Host": host})[0], 200)

    def test_pr_graph_reuses_item_snapshot_and_keeps_merged_history(self):
        second = "https://github.com/example/repo/pull/6"
        item_snapshot = {"url": PR, "head": HEAD, "base": BASE, "state": "MERGED"}
        with self.app.db() as db:
            store.snapshot(db, KEY, {"prUrl": PR, "pr": item_snapshot}, "now")
        source = {"items": [{"key": KEY}], "prGraph": [{"url": PR}, {"url": second}]}
        with (
            patch.object(observe, "pr_snapshot", return_value={"url": second}) as fetch,
            patch.object(
                observe, "graph_branches", return_value={"title": "実際のタイトル"}
            ) as branches,
        ):
            self.app.refresh_pr_graph(source)
        fetch.assert_called_once_with(second)
        self.assertEqual(branches.call_count, 2)
        with (
            patch.object(observe, "graph_branches", side_effect=ValueError),
            patch.object(observe, "pr_snapshot", return_value={"url": second}),
        ):
            self.app.refresh_pr_graph(source)
        entry = self.app.state()["prGraph"][0]
        self.assertEqual(entry["title"], "実際のタイトル")
        self.assertTrue(entry["titleStale"])
        with self.app.db() as db:
            store.snapshot_error(db, KEY, "offline")
        with (
            patch.object(observe, "pr_snapshot", side_effect=OSError),
            patch.object(observe, "graph_branches"),
        ):
            self.app.refresh_pr_graph(source)
        entries = self.app.state()["prGraph"]
        self.assertTrue(entries[0]["stale"])
        self.assertEqual(entries[0]["snapshot"]["state"], "MERGED")
        self.assertEqual(entries[0]["title"], "実際のタイトル")
        self.assertNotIn("branches", entries[0])
        self.assertIn("error", entries[1])

    def test_single_pr_graph_never_fetches(self):
        source = {"items": [], "prGraph": [{"url": PR}]}
        with (
            patch.object(observe, "pr_snapshot") as fetch,
            patch.object(observe, "graph_branches") as branches,
        ):
            self.app.refresh_pr_graph(source)
        fetch.assert_not_called()
        branches.assert_not_called()

    def test_pr_graph_combines_dependencies_for_duplicate_pr(self):
        other = "https://github.com/example/repo/pull/6"
        third = "gh:example/repo#3"
        second = "gh:example/repo#2"
        with self.app.db() as db:
            for key, url in [(KEY, PR), (second, other), (third, PR)]:
                store.snapshot(db, key, {"prUrl": url, "pr": {"url": url}}, "now")
        source = {
            "items": [
                {"key": KEY},
                {"key": second},
                {"key": third, "dependencies": [second]},
            ]
        }
        with patch.object(observe, "graph_branches", return_value={}):
            self.app.refresh_pr_graph(source)
        self.assertEqual(self.app.state()["prGraph"][0]["dependsOn"], [other])

    def test_pr_graph_does_not_use_snapshots_from_report_input(self):
        source = {
            "items": [],
            "prGraph": [
                {"url": PR, "snapshot": {"state": "MERGED"}, "stale": True},
                {"url": "https://github.com/example/repo/pull/6"},
            ],
        }
        with patch.object(observe, "pr_snapshot", side_effect=OSError):
            self.app.refresh_pr_graph(source)
        entry = self.app.state()["prGraph"][0]
        self.assertIn("error", entry)
        self.assertNotIn("snapshot", entry)
        self.assertNotIn("stale", entry)

    def test_pr_graph_hides_snapshot_when_branch_version_cannot_be_verified(self):
        source = {
            "items": [],
            "prGraph": [
                {"url": PR},
                {"url": "https://github.com/example/repo/pull/6"},
            ],
        }
        with (
            patch.object(observe, "pr_snapshot", return_value={"state": "OPEN"}),
            patch.object(observe, "graph_branches", side_effect=ValueError),
        ):
            self.app.refresh_pr_graph(source)
        for entry in self.app.state()["prGraph"]:
            self.assertIn("error", entry)
            self.assertNotIn("snapshot", entry)

    def test_start_reuses_live_report_server(self):
        try:
            probe = socket.socket()
            probe.bind(("127.0.0.1", 0))
        except PermissionError:
            self.skipTest("loopback binding is unavailable in this sandbox")
        finally:
            probe.close()
        self.path.write_text(
            json.dumps({"reportThread": "fixture-thread", "items": []})
        )
        env = dict(os.environ, CODEX_THREAD_ID="fixture-thread")
        command = [
            sys.executable,
            str(ROOT / "morning-report.py"),
            "--desk",
            str(self.desk),
            "--report",
            str(self.path),
            "start",
        ]
        pid = None
        try:
            first = subprocess.run(
                command, env=env, text=True, capture_output=True, check=True, timeout=10
            ).stdout.strip()
            metadata = json.loads(
                (self.desk / "runs/morning/fixture-thread.json").read_text()
            )
            pid = metadata["pid"]
            second = subprocess.run(
                command, env=env, text=True, capture_output=True, check=True, timeout=10
            ).stdout.strip()
            self.assertEqual(first, second)
            self.assertEqual(first, metadata["url"])
        finally:
            if pid:
                os.kill(pid, signal.SIGTERM)


class MorningObservationTest(unittest.TestCase):
    def test_graph_branches_requires_same_snapshot_and_repository(self):
        snapshot = {
            "head": HEAD,
            "base": BASE,
            "state": "OPEN",
            "draft": False,
            "merge": "CLEAN",
            "reviewDecision": "APPROVED",
        }
        data = {
            "url": PR,
            "title": "実際のタイトル",
            "headRefOid": HEAD,
            "baseRefOid": BASE,
            "state": "OPEN",
            "isDraft": False,
            "mergeStateStatus": "CLEAN",
            "reviewDecision": "APPROVED",
            "baseRefName": "main",
            "headRefName": "work",
            "headRepository": {"nameWithOwner": "Fork/Repo"},
        }
        with patch.object(observe, "command", return_value=data):
            self.assertEqual(
                observe.graph_branches(PR, snapshot)["headRepository"], "fork/repo"
            )
            self.assertEqual(
                observe.graph_branches(PR, snapshot)["title"], "実際のタイトル"
            )
            with self.assertRaises(ValueError):
                observe.graph_branches(PR, {**snapshot, "head": "b" * 40})

    def test_graph_rejects_duplicate_and_external_dependencies(self):
        base = {"reportThread": "thread", "items": []}
        with self.assertRaises(ValueError):
            observe.validate_report(
                {
                    **base,
                    "prGraph": [{"url": PR}, {"url": PR.replace("example", "EXAMPLE")}],
                }
            )
        with self.assertRaises(ValueError):
            observe.validate_report(
                {
                    **base,
                    "prGraph": [
                        {
                            "url": PR,
                            "dependsOn": ["https://github.com/example/repo/pull/6"],
                        }
                    ],
                }
            )

    def overview(self, head=HEAD):
        return {
            "observedAt": "2026-01-01T00:00:00Z",
            "data": {
                "pullRequest": {
                    "url": PR,
                    "headRefOid": head,
                    "baseRefOid": BASE,
                    "state": "MERGED",
                    "isDraft": False,
                    "mergeStateStatus": "DIRTY",
                },
                "checks": {"required": 1, "pending": 0, "failed": 0},
            },
        }

    def test_ci_detail_failure_keeps_pr_state(self):
        with patch.object(
            observe,
            "command",
            side_effect=[
                self.overview(),
                OSError("offline"),
                {"data": {"reviewThreads": []}},
                self.overview(),
            ],
        ):
            result = observe.pr_snapshot(PR)
        self.assertEqual(
            (result["state"], result["merge"], result["ci"]),
            ("MERGED", "DIRTY", "CI未取得"),
        )

    def test_required_ci_is_independent_of_optional_checks(self):
        required = [{"state": "SUCCESS", "bucket": "pass"}]
        optional = [{"state": "IN_PROGRESS", "bucket": "pending"}]

        def command(args):
            if args[2] == "overview":
                return self.overview()
            if args[2] == "review-threads":
                return {"data": {"reviewThreads": []}}
            return {
                "data": {
                    "checks": required if "--required" in args else required + optional
                }
            }

        with patch.object(observe, "command", side_effect=command):
            result = observe.pr_snapshot(PR)
            self.assertEqual(result["ciState"], "success")
            self.assertIn("CI実行中", result["ci"])
            optional[0] = {"state": "FAILURE", "bucket": "fail"}
            self.assertEqual(observe.pr_snapshot(PR)["ciState"], "success")
            required[0] = {"state": "FAILURE", "bucket": "fail"}
            self.assertEqual(observe.pr_snapshot(PR)["ciState"], "failure")
            required[0] = {"state": "IN_PROGRESS", "bucket": "pending"}
            self.assertEqual(observe.pr_snapshot(PR)["ciState"], "pending")

    def test_retries_if_head_changes(self):
        rows = {"data": {"checks": [{"state": "SUCCESS", "bucket": "pass"}]}}
        changed = self.overview("b" * 40)
        with patch.object(
            observe,
            "command",
            side_effect=[
                self.overview(),
                rows,
                rows,
                {"data": {"reviewThreads": []}},
                changed,
                changed,
                rows,
                rows,
                {"data": {"reviewThreads": []}},
                changed,
            ],
        ):
            result = observe.pr_snapshot(PR)
        self.assertEqual(result["head"], "b" * 40)

    def test_latest_worker_report_and_failed_read_preserve_previous_time(self):
        with tempfile.TemporaryDirectory() as directory:
            desk = Path(directory)
            (desk / "requests").mkdir()
            (desk / "requests/item.json").write_text(
                json.dumps(
                    {
                        "taskId": "example/repo#1",
                        "documentRefs": ["https://github.com/example/repo/issues/1"],
                    }
                )
            )
            entry = {"worker_thread": "worker", "pr": PR, "status": "running"}
            path = desk / "items/item.yaml"
            launch = {
                "kind": "launch",
                "taskId": "example/repo#1",
                "workerThreadId": "worker",
            }
            thread = {
                "thread": {"id": "worker", "status": {"type": "idle"}, "title": "担当"},
                "turns": [
                    {
                        "id": "turn",
                        "status": "completed",
                        "startedAt": 100,
                        "items": [
                            {
                                "type": "agentMessage",
                                "phase": "final_answer",
                                "text": "修正済み、push前に確認待ち",
                            }
                        ],
                    }
                ],
            }
            wrapped = {
                "outcome": "done",
                "result": {"content": [{"type": "text", "text": json.dumps(thread)}]},
            }
            pr = {"url": PR, "head": HEAD, "base": BASE}
            with (
                patch.object(observe, "ledger", return_value=(entry, path)),
                patch.object(observe, "command", return_value=launch),
                patch.object(observe, "pr_snapshot", return_value=pr),
                patch.object(observe.morning_delivery, "call", return_value=wrapped),
            ):
                first = observe.observe(desk, {"key": KEY}, reviews={})
            self.assertIn("push前", first["worker"]["report"])
            self.assertEqual(first["review"]["stage"], "レビュー未確認")
            with (
                patch.object(observe, "ledger", return_value=(entry, path)),
                patch.object(observe, "command", return_value=launch),
                patch.object(observe, "pr_snapshot", return_value=pr),
                patch.object(
                    observe.morning_delivery,
                    "call",
                    return_value={"outcome": "not_sent"},
                ),
            ):
                second = observe.observe(desk, {"key": KEY}, previous=first, reviews={})
            self.assertEqual(second["workerChecked"], first["workerChecked"])
            self.assertFalse(second["worker"]["sendable"])
            self.assertEqual(second["workerError"], "担当を取得できません")
            self.assertIn("push前", second["worker"]["report"])

    def test_review_stage_requires_matching_worker_pr_and_head(self):
        prompt = "review for worker " + BASE + " " + HEAD
        record = {
            "candidate": {
                "taskId": "example/repo#1",
                "workerChatId": "worker",
                "head": HEAD,
                "base": BASE,
                "prUrl": PR,
            },
            "reviewer": "reviewer",
            "sent": {
                "tool": "create_thread",
                "prompt": prompt,
                "answer": {
                    "outcome": "done",
                    "threadId": "reviewer",
                    "result": {"content": []},
                },
            },
        }
        records = {"/review/one/state.json": record}
        turn = {"id": "review-turn", "status": "inProgress", "items": []}
        turns = [turn]

        def stage(worker="worker", head=HEAD):
            thread = {
                "thread": {"id": "reviewer", "preview": prompt},
                "turns": turns,
                "page": {"order": "newest_first", "hasMore": False},
            }
            response = {
                "outcome": "done",
                "result": {"content": [{"type": "text", "text": json.dumps(thread)}]},
            }
            with patch.object(observe.morning_delivery, "call", return_value=response):
                return observe.review_evidence(
                    records, KEY, worker, {"url": PR, "head": head}
                )["stage"]

        self.assertEqual(stage(), "独立レビュー中 · 次はレビュー担当")
        with (
            patch.object(
                observe.morning_delivery, "created_turn", return_value="review-turn"
            ),
            patch.object(
                observe.morning_delivery, "observe_turn", return_value=("pending", None)
            ),
        ):
            self.assertEqual(
                observe.review_evidence(
                    records, KEY, "worker", {"url": PR, "head": HEAD}
                )["status"],
                "waiting",
            )
        self.assertEqual(stage(worker="other"), "レビュー未確認")
        self.assertEqual(stage(head="b" * 40), "レビュー未確認")
        saved_answer = record["sent"]["answer"]
        record["sent"]["answer"] = {"outcome": "not_sent"}
        self.assertEqual(stage(), "レビュー依頼に失敗しました")
        record["sent"]["answer"] = saved_answer
        turn["status"] = "completed"
        turns.insert(
            0,
            {
                "id": "unrelated",
                "status": "completed",
                "items": [
                    {
                        "type": "agentMessage",
                        "phase": "final_answer",
                        "text": "unrelated answer",
                    }
                ],
            },
        )
        self.assertEqual(stage(), "レビュー状態未確認")
        turn["items"].append(
            {
                "type": "agentMessage",
                "phase": "final_answer",
                "text": "review result " + BASE + " " + HEAD,
            }
        )
        record["requestedAt"] = 100000
        record["sent"]["tool"] = "send_message_to_thread"
        record["sent"]["answer"] = {
            "outcome": "done",
            "result": {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(
                            {"threadId": "reviewer", "turnId": "review-turn"}
                        ),
                    }
                ]
            },
        }
        self.assertEqual(stage(), "レビュー状態未確認")
        turn["items"].insert(
            0, {"type": "userMessage", "content": [{"type": "text", "text": prompt}]}
        )
        self.assertEqual(stage(), "レビュー回答あり · 受理未確認")
        turn["items"].pop(0)
        record["sent"]["answer"]["result"]["content"][0]["text"] = json.dumps(
            {"threadId": "reviewer"}
        )
        self.assertEqual(stage(), "レビュー依頼の受領未確認")

    def test_review_before_pr_uses_verified_local_head(self):
        entry = {"worker_thread": "worker", "status": "running"}
        worker = {
            "thread": "worker",
            "turnId": "turn",
            "turn": "completed",
            "status": "idle",
            "cwd": "/unused",
        }
        with (
            patch.object(observe, "ledger", return_value=(entry, Path("item"))),
            patch.object(observe, "owner", return_value=worker),
            patch.object(
                observe, "local_review_target", return_value={"url": None, "head": HEAD}
            ),
            patch.object(
                observe,
                "review_evidence",
                return_value={"status": "waiting", "stage": "独立レビュー中"},
            ) as evidence,
        ):
            observed = observe.observe("/tmp", {"key": KEY}, reviews={})
        self.assertEqual(observed["review"]["status"], "waiting")
        self.assertEqual(evidence.call_args.args[-1], {"url": None, "head": HEAD})

    def test_review_refusal_pending_matches_target_and_unknown_stays_unknown(self):
        candidate = {
            "taskId": "example/repo#1",
            "workerChatId": "worker",
            "head": HEAD,
            "base": BASE,
            "prUrl": PR,
        }
        pending = {
            "status": "refused",
            "candidate": candidate,
            "answer": {"outcome": "model_mismatch"},
        }
        states = {"/review/one/pending.json": pending}
        evidence = observe.review_evidence(
            states, KEY, "worker", {"url": PR, "head": HEAD}
        )
        self.assertEqual(evidence["status"], "failed")
        self.assertIn("モデル", evidence["stage"])
        self.assertEqual(
            observe.review_evidence(states, KEY, "other", {"url": PR, "head": HEAD})[
                "stage"
            ],
            "レビュー未確認",
        )
        pending["status"] = "unknown"
        self.assertEqual(
            observe.review_evidence(states, KEY, "worker", {"url": PR, "head": HEAD})[
                "stage"
            ],
            "レビュー依頼の送達を確認中",
        )

    def test_reported_unsent_review_is_stopped(self):
        worker = {
            "thread": "worker",
            "turnId": "t",
            "turn": "completed",
            "status": "idle",
            "report": '朝報結果: {"outcome":"stopped","reason":"レビュー依頼の送信に失敗","questions":[]}',
        }
        with (
            patch.object(observe, "ledger", return_value=({}, Path("item"))),
            patch.object(observe, "owner", return_value=worker),
        ):
            result = observe.observe("/tmp", {"key": KEY}, reviews={})
        self.assertEqual(result["review"]["status"], "failed")

    def test_draft_completion_rechecks_ci_and_head(self):
        worker = {
            "thread": "worker",
            "turn": "completed",
            "status": "idle",
            "completionTarget": "draft_pr",
        }
        record = {
            "outcome": "stopped",
            "reason": "CI待機の期限切れ",
            "commit": HEAD,
            "tests": {"status": "passed", "evidence": "所定テスト成功"},
        }
        pr = {
            "head": HEAD,
            "ciState": "pending",
            "ci": "CI実行中",
            "unresolvedThreads": 0,
        }
        review = {"verdict": "passed"}
        self.assertEqual(
            observe.assess_draft(worker, record, pr, review)["draftPhase"], "ci_pending"
        )
        pr.update(ciState="success", ci="必須CI完了（スキップあり）")
        self.assertEqual(
            observe.assess_draft(worker, record, pr, review)["completion"], "verified"
        )
        self.assertEqual(
            observe.assess_draft(worker, record, {**pr, "head": "b" * 40}, review)[
                "completion"
            ],
            "unknown",
        )
        self.assertIn(
            "指摘",
            observe.assess_draft(
                worker, record, {**pr, "unresolvedThreads": 1}, review
            )["completionReason"],
        )
        self.assertIn(
            "独立レビュー",
            observe.assess_draft(worker, record, pr, {"verdict": "unknown"})[
                "completionReason"
            ],
        )
        launch = {
            "launchTarget": "implementation",
            "launchKind": "implementation",
            "hasContinuation": True,
        }
        entry = {"kind": "implementation", "completion_target": "draft_pr"}
        self.assertIsNone(observe.completion_scope(entry, launch))
        launch["turnScope"] = {"kind": "implementation", "target": "draft_pr"}
        self.assertEqual(observe.completion_scope(entry, launch), "draft_pr")

    def test_review_verdict_requires_latest_matching_evidence_and_findings(self):
        path = "/review/example/state.json"
        candidate = {
            "taskId": "example/repo#1",
            "workerChatId": "worker",
            "head": HEAD,
            "base": BASE,
            "prUrl": PR,
            "documentRefs": ["/tmp/plan.md"],
        }
        states = {path: {"candidate": candidate, "reviewer": "reviewer"}}
        review = {"status": "answered", "reviewer": "reviewer", "base": BASE}
        evidence = {
            "repo": "example/repo",
            "manager": "/tmp/plan.md",
            "task": "example/repo#1",
            "reviewer": "reviewer",
            "head": HEAD,
            "base": BASE,
            "source": "final answer",
            "at": 1,
            "verdict": "lgtm",
        }
        with tempfile.TemporaryDirectory() as directory:
            metrics = Path(directory) / "reviews.jsonl"
            metrics.write_text(json.dumps(evidence) + "\n")

            def check():
                return observe.review_verdict(
                    states, KEY, "worker", {"url": PR, "head": HEAD}, review, metrics
                )

            self.assertEqual(check(), "passed")
            states["/review/example/findings.json"] = [
                {
                    "taskId": "example/repo#1",
                    "worker": "worker",
                    "reviewer": "reviewer",
                    "finding": "f1",
                    "at": "2026-12-21T08:45:21.652Z",
                    "decision": "accepted",
                    "resolution": "unresolved",
                }
            ]
            self.assertEqual(check(), "changes")
            states["/review/example/findings.json"][0]["resolution"] = "resolved"
            self.assertEqual(check(), "passed")
            metrics.write_text(
                json.dumps(evidence)
                + "\n"
                + json.dumps({**evidence, "head": "b" * 40, "at": 2})
                + "\n"
            )
            self.assertEqual(check(), "unknown")

    def test_numeric_task_id_requires_matching_issue_reference(self):
        issue = "https://github.com/example/repo/issues/1"
        self.assertTrue(observe.task_matches(KEY, "1", [issue]))
        self.assertFalse(
            observe.task_matches(KEY, "1", ["https://github.com/other/repo/issues/1"])
        )
        self.assertTrue(observe.task_matches(KEY, "example/repo#1", []))

    def test_ci_failure_retains_only_the_same_version(self):
        old_pr = {
            "url": PR,
            "head": HEAD,
            "base": BASE,
            "ci": "CI実行中",
            "ciChecked": "old-time",
        }
        current = {
            "url": PR,
            "head": HEAD,
            "base": BASE,
            "ci": "CI未取得",
            "ciError": "failed",
        }
        entry = {"worker_thread": "", "pr": PR, "status": "running"}
        with (
            patch.object(observe, "ledger", return_value=(entry, Path("item.yaml"))),
            patch.object(observe, "pr_snapshot", return_value=current.copy()),
        ):
            same = observe.observe(
                Path("/tmp"), {"key": KEY}, previous={"pr": old_pr}, reviews={}
            )
        self.assertEqual(
            (same["pr"]["ci"], same["pr"]["ciChecked"], same["pr"]["ciStale"]),
            ("CI実行中", "old-time", True),
        )
        with (
            patch.object(observe, "ledger", return_value=(entry, Path("item.yaml"))),
            patch.object(
                observe, "pr_snapshot", return_value={**current, "head": "b" * 40}
            ),
        ):
            changed = observe.observe(
                Path("/tmp"), {"key": KEY}, previous={"pr": old_pr}, reviews={}
            )
        self.assertEqual(changed["pr"]["ci"], "CI未取得")
        self.assertNotIn("ciChecked", changed["pr"])

    def test_failed_review_read_preserves_only_matching_previous_evidence(self):
        entry = {"worker_thread": "worker", "pr": PR, "status": "running"}
        pr = {"url": PR, "head": HEAD, "base": BASE}
        old = {
            "worker": {"thread": "worker", "sendable": True},
            "pr": pr,
            "review": {"stage": "独立レビュー中", "reviewer": "reviewer"},
            "reviewChecked": "earlier",
        }
        for worker, head, reviewer, retained in (
            ("worker", HEAD, "reviewer", True),
            ("worker", "b" * 40, "reviewer", False),
            ("worker", HEAD, "other-reviewer", False),
            ("new-worker", HEAD, "reviewer", False),
        ):
            with (
                self.subTest(worker=worker, head=head, reviewer=reviewer),
                patch.object(
                    observe,
                    "ledger",
                    return_value=(
                        {**entry, "worker_thread": worker},
                        Path("item.yaml"),
                    ),
                ),
                patch.object(
                    observe, "owner", return_value={"thread": worker, "sendable": True}
                ),
                patch.object(observe, "pr_snapshot", return_value={**pr, "head": head}),
                patch.object(
                    observe,
                    "review_evidence",
                    side_effect=observe.ReviewUnavailable(reviewer),
                ),
            ):
                result = observe.observe(
                    Path("/tmp"), {"key": KEY}, previous=old, reviews={}
                )
                if retained:
                    self.assertEqual(
                        (
                            result["review"]["stage"],
                            result["reviewChecked"],
                            result["reviewError"],
                        ),
                        ("独立レビュー中", "earlier", "レビュー工程を取得できません"),
                    )
                else:
                    self.assertNotIn("review", result)
                    self.assertNotIn("reviewChecked", result)

    def test_review_read_failure_is_not_the_same_as_no_match(self):
        prompt = "worker " + BASE + " " + HEAD
        record = {
            "candidate": {
                "taskId": "example/repo#1",
                "workerChatId": "worker",
                "head": HEAD,
                "base": BASE,
                "prUrl": PR,
            },
            "reviewer": "reviewer",
            "sent": {
                "tool": "create_thread",
                "prompt": prompt,
                "answer": {
                    "outcome": "done",
                    "threadId": "reviewer",
                    "result": {"content": []},
                },
            },
        }
        states = {"/review/one/state.json": record}
        with patch.object(
            observe.morning_delivery, "call", return_value={"outcome": "unknown"}
        ):
            with self.assertRaises(observe.ReviewUnavailable):
                observe.review_evidence(
                    states, KEY, "worker", {"url": PR, "head": HEAD}
                )
        unmatched = {
            "outcome": "done",
            "result": {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(
                            {
                                "thread": {
                                    "id": "reviewer",
                                    "preview": "different request",
                                },
                                "turns": [],
                                "page": {"order": "newest_first", "hasMore": False},
                            }
                        ),
                    }
                ]
            },
        }
        with patch.object(observe.morning_delivery, "call", return_value=unmatched):
            self.assertEqual(
                observe.review_evidence(
                    states, KEY, "worker", {"url": PR, "head": HEAD}
                )["stage"],
                "レビュー依頼の受領未確認",
            )
        with (
            patch.object(observe.morning_delivery, "created_turn", return_value="turn"),
            patch.object(
                observe.morning_delivery,
                "observe_turn",
                return_value=("unavailable", None),
            ),
        ):
            with self.assertRaises(observe.ReviewUnavailable):
                observe.review_evidence(
                    states, KEY, "worker", {"url": PR, "head": HEAD}
                )
        record["sent"]["tool"] = "send_message_to_thread"
        with patch.object(
            observe.morning_delivery, "call", return_value={"outcome": "unknown"}
        ):
            with self.assertRaises(observe.ReviewUnavailable):
                observe.review_evidence(
                    states, KEY, "worker", {"url": PR, "head": HEAD}
                )


if __name__ == "__main__":
    unittest.main()
