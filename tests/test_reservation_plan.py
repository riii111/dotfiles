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
        self.root = Path(self.temp.name)
        executable = self.root / "harnexus-crew"
        executable.write_text("""#!/usr/bin/env python3
import json, sys
request = json.load(sys.stdin)
task = request["taskId"]
if task == "failure":
    sys.exit(1)
identity = "gh:" + task
candidate = {"taskId": task, "identities": [identity], "repositories": ["org/repo"], "issues": [task], "operations": ["research"], "slotId": request["slotId"], "startsAt": "2030-01-01T06:00:00+09:00", "endsAt": "2030-01-01T07:00:00+09:00", "slotLimit": 2, "continuationLimit": 1}
print(json.dumps({"candidate": candidate}))
""")
        executable.chmod(0o755)
        self.env = {
            **os.environ,
            "PATH": str(self.root) + os.pathsep + os.environ["PATH"],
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
            ["python3", str(SCRIPT), str(self.output)],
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
        self.assertEqual(snapshot["candidates"][0]["identities"], ["gh:org/repo#7"])
        self.assertEqual(self.output.stat().st_mode & 0o777, 0o600)
        self.assertNotEqual(self.run_plan().returncode, 0)
        self.assertEqual(self.output.read_bytes(), original)

    def test_observation_failure_leaves_no_plan(self):
        self.input["candidates"].append(
            {**self.input["candidates"][0], "taskId": "failure"}
        )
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
