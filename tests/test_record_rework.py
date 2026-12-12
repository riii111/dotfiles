import json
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
        same = {**OBSERVATION, "at": "2026-12-12T01:03:03Z"}
        self.assertEqual(self.record(same).stdout.strip(), "unchanged")
        resolved = {**same, "status": "resolved", "evidence": "result:abc"}
        self.assertEqual(self.record(resolved).stdout.strip(), "recorded")
        self.assertEqual(self.rows(), [OBSERVATION, resolved])

    def test_conflicts_and_missing_evidence_fail_without_writing(self):
        self.record(OBSERVATION)
        before = self.path.read_bytes()
        for row in (
            {**OBSERVATION, "status": "resolved"},
            {**OBSERVATION, "at": "2026-02-30T00:00:00Z"},
            {**OBSERVATION, "evidence": ""},
            {**OBSERVATION, "at": "2026-12-12T01:02:02Z"},
        ):
            with self.subTest(row=row):
                self.assertNotEqual(self.record(row).returncode, 0)
                self.assertEqual(self.path.read_bytes(), before)

    def test_broken_history_is_not_extended(self):
        self.path.write_text('{"broken":true}\n')
        self.assertNotEqual(self.record(OBSERVATION).returncode, 0)
        self.assertEqual(self.path.read_text(), '{"broken":true}\n')


if __name__ == "__main__":
    unittest.main()
