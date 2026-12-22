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
        if name not in {"draft", "settings"}:
            raise ValueError("fixture blocks external actions")
        return original_action(name, data)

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
            store.snapshot(db, key, observation, "2026-01-01T00:00:00Z")
        store.setting(
            db,
            "prGraph",
            [
                {
                    "url": first,
                    "title": "親PR",
                    "snapshot": {"state": "OPEN", "head": "a"},
                    "branches": {
                        "baseRepository": "example/first",
                        "headRepository": "example/first",
                        "baseName": "main",
                        "headName": "first",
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
