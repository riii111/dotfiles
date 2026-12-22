import importlib.util
import json
import sys
import tempfile
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

root = Path(__file__).resolve().parents[1] / "dot_codex/skills/task-dispatch/references"
sys.path.insert(0, str(root))
spec = importlib.util.spec_from_file_location(
    "morning_report", root / "morning-report.py"
)
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)

with tempfile.TemporaryDirectory() as temp:
    path = Path(temp) / "report.json"
    path.write_text(
        json.dumps(
            {
                "reportThread": "fixture",
                "items": [
                    {
                        "key": "manual:delay",
                        "group": "架空",
                        "title": "遅延回答の案件",
                        "summary": "架空の報告",
                    }
                ],
            }
        )
    )
    app = report.App(temp, path, "fixture", recover=False)
    worker = {
        "thread": "fixture-worker",
        "turnId": "before",
        "sendable": True,
        "status": "idle",
        "report": "検証の報告\n" * 50,
    }
    report.observe.ledger = lambda *_: ({}, path)
    report.observe.owner = lambda *_: worker
    report.delivery.position = lambda *_: "before"

    def bridge(tool, args):
        if tool == "send_to_ordinary_thread":
            assert args == {"threadId": "fixture-worker", "prompt": "相談テスト"}
            value = {"threadId": "fixture-worker", "turnId": "after"}
        elif tool == "read_thread":
            time.sleep(2)
            value = {
                "thread": {"id": "fixture-worker"},
                "turns": [
                    {
                        "id": "after",
                        "status": "completed",
                        "items": [
                            {
                                "type": "agentMessage",
                                "phase": "final_answer",
                                "text": "遅れて届いた回答",
                            }
                        ],
                    }
                ],
                "page": {"hasMore": False},
            }
        else:
            raise AssertionError("unexpected bridge call")
        return {
            "outcome": "done",
            "result": {"content": [{"type": "text", "text": json.dumps(value)}]},
        }

    report.delivery.call = bridge
    with app.db() as db:
        report.store.snapshot(
            db,
            "manual:delay",
            {"worker": worker, "question": None},
            "2026-01-01T00:00:00Z",
        )
    with ThreadingHTTPServer(
        ("127.0.0.1", 0), report.handler(app, "/fixture/")
    ) as server:
        server.expected_host = "127.0.0.1:" + str(server.server_port)
        print("http://" + server.expected_host + "/fixture/", flush=True)
        server.serve_forever()
