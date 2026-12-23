import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "dot_codex/skills/task-dispatch/references/reservation-plan.py"
)


class ReservationPlanTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "isolated"
        self.root.mkdir(mode=0o700)
        (self.root / "bin").mkdir()
        (self.root / "agent-desk").mkdir()
        (self.root / "agent-desk/marker").write_text("isolated")
        caller = Path(self.temp.name) / "caller"
        (caller / "agent-desk").mkdir(parents=True)
        (caller / "agent-desk/marker").write_text("caller")
        executable = self.root / "bin/harnexus-crew"
        executable.write_text("""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
if (Path(os.environ["HOME"]) / "agent-desk/marker").read_text() != "isolated":
    sys.exit(1)
request = json.load(sys.stdin)
task = request["taskId"]
if task == "org/repo#8":
    sys.exit(1)
identity = "gh:" + task
candidate = {"taskId": task, "identities": [identity, "manual:example"], "repositories": ["org/repo"], "issues": [task], "operations": ["research"], "slotId": request["slotId"], "startsAt": "2030-01-01T06:00:00+09:00", "endsAt": "2030-01-01T07:00:00+09:00", "slotLimit": 2, "continuationLimit": 1}
print(json.dumps({"candidate": candidate}))
""")
        executable.chmod(0o755)
        self.env = {
            **os.environ,
            "HOME": str(caller),
        }
        self.output = self.root / "plan.json"
        self.input = {
            "planId": "plan",
            "planRevision": "version",
            "slot": {
                "id": "morning",
                "expiresAt": "2030-01-01T08:00:00+09:00",
                "running": 1,
                "usedNotRunning": 0,
            },
            "candidates": [
                {
                    "key": "gh:org/repo#7",
                    "taskId": "org/repo#7",
                    "task": "調査",
                    "targets": ["research"],
                    "purpose": "調査",
                    "scope": "調査のみ",
                }
            ],
        }

    def run_plan(self):
        return subprocess.run(
            ["python3", str(SCRIPT), str(self.root), str(self.output)],
            input=json.dumps(self.input),
            text=True,
            capture_output=True,
            env=self.env,
        )

    def test_fixed_snapshot_and_no_overwrite(self):
        self.assertEqual(self.run_plan().returncode, 0)
        original = self.output.read_bytes()
        snapshot = json.loads(original)
        self.assertEqual(snapshot["planId"], "plan")
        self.assertEqual(snapshot["planRevision"], "version")
        self.assertEqual(snapshot["slot"]["limit"], 2)
        self.assertEqual(
            snapshot["candidates"][0]["identities"], ["gh:org/repo#7", "manual:example"]
        )
        self.assertEqual(self.output.stat().st_mode & 0o777, 0o600)
        self.assertNotEqual(self.run_plan().returncode, 0)
        self.assertEqual(self.output.read_bytes(), original)

    def test_observation_failure_leaves_no_plan(self):
        self.input["candidates"].append(
            {
                **self.input["candidates"][0],
                "key": "gh:org/repo#8",
                "taskId": "org/repo#8",
            }
        )
        self.assertNotEqual(self.run_plan().returncode, 0)
        self.assertFalse(self.output.exists())

    def test_mismatched_key_and_task_are_rejected(self):
        self.input["candidates"][0]["key"] = "manual:example"
        self.assertNotEqual(self.run_plan().returncode, 0)
        self.assertFalse(self.output.exists())

    def test_missing_isolation_and_output_outside_it_are_rejected(self):
        command = ["python3", str(SCRIPT)]
        missing = subprocess.run(
            command + [str(self.output)],
            input=json.dumps(self.input),
            text=True,
            capture_output=True,
            env=self.env,
        )
        self.assertNotEqual(missing.returncode, 0)
        self.output = Path(self.temp.name) / "outside.json"
        self.assertNotEqual(self.run_plan().returncode, 0)
        self.assertFalse(self.output.exists())

    def test_overlap_and_invalid_occupancy_are_rejected(self):
        self.input["candidates"].append(self.input["candidates"][0])
        self.assertNotEqual(self.run_plan().returncode, 0)
        self.assertFalse(self.output.exists())
        self.input["candidates"].pop()
        self.input["slot"]["usedNotRunning"] = 2
        self.assertNotEqual(self.run_plan().returncode, 0)
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
