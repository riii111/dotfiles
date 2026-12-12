import json
import datetime
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "dot_codex/skills/task-orchestration/scripts/executable_record-rework.py"
)
OBSERVATION = {
    "case_id": "case-1",
    "incident_id": "incident-1",
    "at": "2026-12-12T01:02:03Z",
    "cause": "CI failed",
    "action": "Asked worker to investigate",
    "status": "unresolved",
    "evidence": "event:abc",
}


class RecordReworkTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "rework.jsonl"

    def record(self, row):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--input", str(self.path)],
            input=json.dumps(row),
            capture_output=True,
            text=True,
            check=False,
        )

    def rows(self):
        return [json.loads(line) for line in self.path.read_text().splitlines()]

    def test_retries_are_deduplicated_and_changes_retained(self):
        self.assertEqual(self.record(OBSERVATION).stdout.strip(), "recorded")
        self.assertEqual(self.record(OBSERVATION).stdout.strip(), "unchanged")
        resolved = {
            **OBSERVATION,
            "at": "2026-12-12T01:03:03Z",
            "status": "resolved",
            "evidence": "result:abc",
        }
        self.assertEqual(self.record(resolved).stdout.strip(), "recorded")
        retry = {**OBSERVATION, "at": "2026-12-12T01:04:03Z"}
        self.assertEqual(self.record(retry).stdout.strip(), "unchanged")
        self.assertEqual(self.rows(), [OBSERVATION, resolved])

    def test_conflicts_and_missing_evidence_fail_without_writing(self):
        self.record(OBSERVATION)
        before = self.path.read_bytes()
        for row in (
            {**OBSERVATION, "status": "resolved"},
            {**OBSERVATION, "at": "2026-02-30T00:00:00Z"},
            {**OBSERVATION, "evidence": ""},
        ):
            with self.subTest(row=row):
                self.assertNotEqual(self.record(row).returncode, 0)
                self.assertEqual(self.path.read_bytes(), before)

    def test_late_observation_is_saved(self):
        first = OBSERVATION
        resolved = {
            **first,
            "at": "2026-12-12T01:02:04Z",
            "status": "resolved",
            "evidence": "result:abc",
        }
        reopened = {**first, "at": "2026-12-12T01:02:05Z", "evidence": "event:reopened"}
        for row in (first, reopened, resolved):
            self.assertEqual(self.record(row).returncode, 0)
        self.assertEqual(self.rows(), [first, reopened, resolved])

    @unittest.skipUnless(shutil.which("agents-retro"), "agents-retro unavailable")
    def test_late_observation_preserves_reopened_incident(self):
        now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)

        def at(seconds):
            return (now - datetime.timedelta(seconds=seconds)).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            )

        first = {**OBSERVATION, "at": at(30)}
        resolved = {
            **first,
            "at": at(20),
            "status": "resolved",
            "evidence": "result:abc",
        }
        reopened = {**first, "at": at(10), "evidence": "event:reopened"}
        for row in (first, reopened, resolved, resolved):
            self.assertEqual(self.record(row).returncode, 0)
        other_first = {**first, "incident_id": "incident-2"}
        other_resolved = {**resolved, "incident_id": "incident-2"}
        retry = {**other_first, "at": at(5)}
        for row in (other_first, other_resolved, retry):
            self.assertEqual(self.record(row).returncode, 0)
        report = subprocess.run(
            ["agents-retro", "agent-rework", "--input", str(self.path), "--days", "7"],
            capture_output=True,
            text=True,
            check=True,
        )
        summary = json.loads(report.stdout)
        self.assertEqual(
            (summary["resolved"], summary["unresolved"], summary["reopened"]), (1, 1, 1)
        )
        self.assertEqual(len(self.rows()), 5)

    def test_broken_history_is_not_extended(self):
        self.path.write_text('{"broken":true}\n')
        self.assertNotEqual(self.record(OBSERVATION).returncode, 0)
        self.assertEqual(self.path.read_text(), '{"broken":true}\n')


if __name__ == "__main__":
    unittest.main()
