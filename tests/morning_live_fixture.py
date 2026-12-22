import importlib
import importlib.util
import json
import sys
import tempfile
from http.server import ThreadingHTTPServer
from pathlib import Path

root = Path(__file__).resolve().parents[1] / "dot_codex/skills/task-dispatch/references"
sys.path.insert(0, str(root))
spec = importlib.util.spec_from_file_location(
    "morning_report", root / "morning-report.py"
)
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)
store = importlib.import_module("morning_store")

first = "https://github.com/example/first/pull/1"
second = "https://github.com/example/second/pull/1"
third = "https://github.com/example/third/pull/2"
with tempfile.TemporaryDirectory() as temp:
    path = Path(temp) / "report.json"
    path.write_text(
        json.dumps(
            {
                "reportThread": "fixture",
                "items": [
                    {
                        "key": "gh:example/first#1",
                        "group": "案件A",
                        "title": "架空の案件A",
                        "summary": "架空の報告",
                    },
                    {
                        "key": "gh:example/second#1",
                        "group": "案件B",
                        "title": "架空の案件B",
                        "summary": "架空の報告B",
                    },
                    {
                        "key": "manual:no-pr",
                        "group": "案件C",
                        "title": "PRなしの案件",
                        "summary": "架空の報告C",
                    },
                ],
            }
        )
    )
    app = report.App(temp, path, "fixture", recover=False)
    app.start_poll = lambda *_: None
    original_action = app.action

    def safe_action(name, data):
        if name not in {
            "draft",
            "exclude",
            "team-selection",
            "team",
            "team-mark",
            "mark",
            "question-draft",
            "question-answer",
            "send",
        }:
            raise ValueError("fixture blocks external actions")
        return original_action(name, data)

    def fake_send(data, question=None, hold=False):
        with app.db() as db:
            store.reserve(
                db,
                data["id"],
                data["item"],
                "fixture-worker",
                "a" * 40,
                data["body"],
                "相談",
                pr=first,
                base="b" * 40,
                question=question,
                hold=hold,
            )
            store.delivery(db, data["id"], "sent", "fixture-next")
            store.answer(db, data["id"], "fixture-next", "架空の回答")
        return {}

    app.send = fake_send
    report.observe.ledger = lambda *_: ({}, Path(temp))
    report.observe.owner = lambda *_: {
        "thread": "fixture-worker",
        "turnId": "fixture-turn",
        "sendable": True,
    }
    app.action = safe_action
    with app.db() as db:
        for key, pr in [
            ("gh:example/first#1", first),
            ("gh:example/second#1", second),
            ("manual:no-pr", None),
        ]:
            observation = {
                "worker": {"status": "active", "sendable": False},
                "question": None,
            }
            if pr:
                observation["pr"] = {"url": pr, "state": "OPEN"}
            if key == "gh:example/second#1":
                observation["worker"] = {"status": "done", "sendable": False}
                observation["completion"] = "verified"
            if key == "manual:no-pr":
                observation["worker"] = {
                    "thread": "uncertain-worker",
                    "status": "idle",
                    "sendable": False,
                }
            if key == "gh:example/first#1":
                observation["worker"] = {
                    "thread": "fixture-worker",
                    "turnId": "fixture-turn",
                    "status": "active",
                    "sendable": True,
                    "report": "実行した検証の証拠",
                }
                observation["testEvidence"] = "テスト成功"
                observation["pr"] = {
                    "url": pr,
                    "state": "OPEN",
                    "head": "a" * 40,
                    "base": "b" * 40,
                    "merge": "DIRTY",
                    "ci": "CI失敗",
                    "ciStale": True,
                }
            store.snapshot(db, key, observation, "2026-01-01T00:00:00Z")
        for question in [
            {
                "id": "decision",
                "kind": "decision",
                "text": "実施方法を選ぶ",
                "recipient": "person",
                "notify": True,
                "options": [{"text": "実施する", "recommended": True}],
            },
            {
                "id": "action",
                "kind": "action",
                "text": "架空の操作をする",
                "recipient": "person",
                "notify": False,
                "options": [],
            },
        ]:
            db.execute(
                "INSERT INTO questions(item, worker, turn, id, data) VALUES (?, ?, ?, ?, ?)",
                (
                    "gh:example/first#1",
                    "fixture-worker",
                    "fixture-turn",
                    question["id"],
                    json.dumps(question),
                ),
            )
        store.reserve(
            db,
            "uncertain",
            "manual:no-pr",
            "uncertain-worker",
            None,
            "架空の相談",
            "相談",
            "same-turn",
            wire_format="raw",
        )
        store.delivery(db, "uncertain", "unknown", "same-turn")
        store.setting(
            db,
            "prGraph",
            [
                {
                    "url": first,
                    "title": "親PR",
                    "dependsOn": [third],
                    "snapshot": {"state": "OPEN", "head": "a"},
                    "branches": {
                        "baseRepository": "example/first",
                        "headRepository": "example/first",
                        "baseName": "main",
                        "headName": "first",
                    },
                },
                {
                    "url": third,
                    "title": "案件なしPR",
                    "dependsOn": [first],
                    "snapshot": {"state": "OPEN", "head": "c", "base": "b"},
                    "branches": {
                        "baseRepository": "example/second",
                        "headRepository": "example/third",
                        "baseName": "second",
                        "headName": "third",
                    },
                },
                {
                    "url": second,
                    "title": "依存PR",
                    "dependsOn": [first],
                    "snapshot": {"state": "OPEN", "head": "b", "base": "a"},
                    "branches": {
                        "baseRepository": "example/first",
                        "headRepository": "example/second",
                        "baseName": "first",
                        "headName": "second",
                    },
                },
            ],
        )
    with ThreadingHTTPServer(
        ("127.0.0.1", 0), report.handler(app, "/fixture/")
    ) as server:
        server.expected_host = "127.0.0.1:" + str(server.server_port)
        print("http://" + server.expected_host + "/fixture/", flush=True)
        server.serve_forever()
