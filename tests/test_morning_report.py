import http.client
import importlib
import importlib.util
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
        observation = {
            "worker": {"thread": "worker", "sendable": True},
            "pr": {"url": PR, "head": HEAD, "base": BASE},
            "checked": "2026-01-01T00:00:00Z",
        }
        with self.app.db() as db:
            store.snapshot(db, KEY, observation, observation["checked"])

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
            while not poll.called and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertTrue(poll.called)
            with self.app.db() as db:
                db.execute(
                    "UPDATE consultations SET state='unread' WHERE id=?", (ident,)
                )
            repeated = self.app.send({**data, "id": str(uuid.uuid4())})
            self.assertEqual(repeated, {"id": ident, "reused": True})
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], "worker")
        self.assertIn(ident, calls[0][1])
        with self.app.db() as db:
            row = db.execute(
                "SELECT * FROM consultations WHERE id=?", (ident,)
            ).fetchone()
        self.assertEqual(row["state"], "unread")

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
            side_effect=[self.overview(), OSError("offline"), self.overview()],
        ):
            result = observe.pr_snapshot(PR)
        self.assertEqual(
            (result["state"], result["merge"], result["ci"]),
            ("MERGED", "DIRTY", "CI未取得"),
        )

    def test_distinguishes_queued_in_progress_and_cancelled(self):
        rows = [
            {"state": "QUEUED", "bucket": "pending"},
            {"state": "IN_PROGRESS", "bucket": "pending"},
            {"state": "CANCELLED", "bucket": "cancel"},
        ]
        checks = {"observedAt": "2026-01-01T00:00:00Z", "data": {"checks": rows}}
        required = {"data": {"checks": rows[:1]}}
        with patch.object(
            observe,
            "command",
            side_effect=[self.overview(), checks, required, self.overview()],
        ):
            result = observe.pr_snapshot(PR)
        self.assertEqual(result["ci"], "CIキャンセル・CI実行中・CI実行待ち")

    def test_required_skipped_is_complete_not_pending(self):
        rows = {"data": {"checks": [{"state": "SKIPPED", "bucket": "skipping"}]}}
        with patch.object(
            observe,
            "command",
            side_effect=[self.overview(), rows, rows, self.overview()],
        ):
            self.assertEqual(
                observe.pr_snapshot(PR)["ci"], "必須CI完了（スキップあり）"
            )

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
                changed,
                changed,
                rows,
                rows,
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
        candidate = {
            "taskId": "example/repo#1",
            "workerChatId": "worker",
            "head": HEAD,
            "base": BASE,
            "prUrl": PR,
        }
        prompt = "review for worker " + BASE + " " + HEAD
        records = {
            "/review/one/state.json": {
                "candidate": candidate,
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
        }
        turns = [
            {
                "id": "review-turn",
                "status": "inProgress",
                "items": [],
            }
        ]
        info = {
            "outcome": "done",
            "result": {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(
                            {
                                "thread": {"id": "reviewer", "preview": prompt},
                                "turns": turns,
                                "page": {"order": "newest_first", "hasMore": False},
                            }
                        ),
                    }
                ]
            },
        }
        with patch.object(observe.morning_delivery, "call", return_value=info):
            result = observe.review_evidence(
                records, KEY, "worker", {"url": PR, "head": HEAD}
            )
            self.assertEqual(result["stage"], "独立レビュー中 · 次はレビュー担当")
            self.assertEqual(
                observe.review_evidence(
                    records, KEY, "other", {"url": PR, "head": HEAD}
                )["stage"],
                "レビュー未確認",
            )
            self.assertEqual(
                observe.review_evidence(
                    records, KEY, "worker", {"url": PR, "head": "b" * 40}
                )["stage"],
                "レビュー未確認",
            )
            turns[0]["status"] = "completed"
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
            changed = {
                "thread": {"id": "reviewer", "preview": prompt},
                "turns": turns,
                "page": {"order": "newest_first", "hasMore": False},
            }
            info["result"]["content"][0]["text"] = json.dumps(changed)
            self.assertEqual(
                observe.review_evidence(
                    records, KEY, "worker", {"url": PR, "head": HEAD}
                )["stage"],
                "レビュー状態未確認",
            )
            turns[1]["items"].append(
                {
                    "type": "agentMessage",
                    "phase": "final_answer",
                    "text": "review result " + BASE + " " + HEAD,
                }
            )
            info["result"]["content"][0]["text"] = json.dumps(changed)
            records["/review/one/state.json"]["requestedAt"] = 100000
            records["/review/one/state.json"]["sent"]["tool"] = "send_message_to_thread"
            records["/review/one/state.json"]["sent"]["answer"] = {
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
            self.assertEqual(
                observe.review_evidence(
                    records, KEY, "worker", {"url": PR, "head": HEAD}
                )["stage"],
                "レビュー状態未確認",
            )
            turns[1]["items"].insert(
                0,
                {"type": "userMessage", "content": [{"type": "text", "text": prompt}]},
            )
            info["result"]["content"][0]["text"] = json.dumps(changed)
            self.assertEqual(
                observe.review_evidence(
                    records, KEY, "worker", {"url": PR, "head": HEAD}
                )["stage"],
                "レビュー回答あり · 受理未確認",
            )
            turns[1]["items"].pop(0)
            info["result"]["content"][0]["text"] = json.dumps(changed)
            records["/review/one/state.json"]["sent"]["answer"]["result"]["content"][0][
                "text"
            ] = json.dumps({"threadId": "reviewer"})
            self.assertEqual(
                observe.review_evidence(
                    records, KEY, "worker", {"url": PR, "head": HEAD}
                )["stage"],
                "レビュー依頼の受領未確認",
            )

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
        old = {
            "worker": {"thread": "worker", "sendable": True},
            "pr": {"url": PR, "head": HEAD, "base": BASE},
            "review": {"stage": "独立レビュー中", "reviewer": "reviewer"},
            "reviewChecked": "earlier",
        }
        with (
            patch.object(observe, "ledger", return_value=(entry, Path("item.yaml"))),
            patch.object(
                observe, "owner", return_value={"thread": "worker", "sendable": True}
            ),
            patch.object(
                observe,
                "pr_snapshot",
                return_value={"url": PR, "head": HEAD, "base": BASE},
            ),
            patch.object(
                observe,
                "review_evidence",
                side_effect=observe.ReviewUnavailable("reviewer"),
            ),
        ):
            same = observe.observe(Path("/tmp"), {"key": KEY}, previous=old, reviews={})
        self.assertEqual(
            (same["review"]["stage"], same["reviewChecked"], same["reviewError"]),
            ("独立レビュー中", "earlier", "レビュー工程を取得できません"),
        )
        with (
            patch.object(observe, "ledger", return_value=(entry, Path("item.yaml"))),
            patch.object(
                observe, "owner", return_value={"thread": "worker", "sendable": True}
            ),
            patch.object(
                observe,
                "pr_snapshot",
                return_value={"url": PR, "head": "b" * 40, "base": BASE},
            ),
            patch.object(
                observe,
                "review_evidence",
                side_effect=observe.ReviewUnavailable("reviewer"),
            ),
        ):
            new_head = observe.observe(
                Path("/tmp"), {"key": KEY}, previous=old, reviews={}
            )
        self.assertNotIn("review", new_head)
        self.assertNotIn("reviewChecked", new_head)
        with (
            patch.object(observe, "ledger", return_value=(entry, Path("item.yaml"))),
            patch.object(
                observe, "owner", return_value={"thread": "worker", "sendable": True}
            ),
            patch.object(
                observe,
                "pr_snapshot",
                return_value={"url": PR, "head": HEAD, "base": BASE},
            ),
            patch.object(
                observe,
                "review_evidence",
                side_effect=observe.ReviewUnavailable("other-reviewer"),
            ),
        ):
            new_reviewer = observe.observe(
                Path("/tmp"), {"key": KEY}, previous=old, reviews={}
            )
        self.assertNotIn("review", new_reviewer)
        with (
            patch.object(
                observe,
                "ledger",
                return_value=(
                    {**entry, "worker_thread": "new-worker"},
                    Path("item.yaml"),
                ),
            ),
            patch.object(
                observe,
                "owner",
                return_value={"thread": "new-worker", "sendable": True},
            ),
            patch.object(
                observe,
                "pr_snapshot",
                return_value={"url": PR, "head": HEAD, "base": BASE},
            ),
            patch.object(
                observe,
                "review_evidence",
                side_effect=observe.ReviewUnavailable("reviewer"),
            ),
        ):
            new_worker = observe.observe(
                Path("/tmp"), {"key": KEY}, previous=old, reviews={}
            )
        self.assertNotIn("review", new_worker)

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
