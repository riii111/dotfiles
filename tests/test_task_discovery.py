import json
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "dot_codex/skills/task-discovery/scripts/ledger.py"
)


class DiscoveryLedgerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ledger = Path(self.tmp.name) / "ledger.json"

    def run_cli(self, *args, data=None):
        return subprocess.run(
            ["python3", str(SCRIPT), "--ledger", str(self.ledger), *args],
            input=json.dumps(data) if data is not None else None,
            text=True,
            capture_output=True,
        )

    def put(self, key, *, occurrences=("one",), origin="logs", check="clear"):
        candidate = {
            "id": key,
            "hypothesis": "A cause",
            "falsification": "A counterexample",
            "origin": origin,
            "check": check,
            "evidence": [
                {"occurrence": x, "source": f"local:{n}"}
                for n, x in enumerate(occurrences)
            ],
        }
        self.assertEqual(self.run_cli("put", data=candidate).returncode, 0)

    def test_single_repeated_and_later_independent_evidence(self):
        self.put("a", occurrences=("one", "one"))
        self.assertNotEqual(
            self.run_cli("propose", "--week", "2026-W51", "a").returncode, 0
        )
        self.put("a", occurrences=("one", "two"))
        self.assertEqual(
            self.run_cli("propose", "--week", "2026-W52", "a").returncode, 0
        )

    def test_owner_exception_still_needs_evidence_and_clearance(self):
        self.put("a", occurrences=(), origin="owner")
        self.assertNotEqual(
            self.run_cli("propose", "--week", "2026-W51", "a").returncode, 0
        )
        self.put("a", origin="owner", check="unknown")
        self.assertNotEqual(
            self.run_cli("propose", "--week", "2026-W51", "a").returncode, 0
        )
        self.put("a", origin="owner")
        self.assertEqual(
            self.run_cli("propose", "--week", "2026-W51", "a").returncode, 0
        )

    def test_duplicate_resolved_and_rejected_are_not_proposed(self):
        for status in ("duplicate", "resolved", "rejected"):
            with self.subTest(status=status):
                self.put(status, occurrences=("one", "two"), check=status)
                self.assertNotEqual(
                    self.run_cli("propose", "--week", "2026-W51", status).returncode, 0
                )

    def test_weekly_limit_persists_and_failed_call_does_not_modify_ledger(self):
        for key in "abcd":
            self.put(key, occurrences=("one", "two"))
        self.assertEqual(
            self.run_cli("propose", "--week", "2026-W51", "a", "b").returncode, 0
        )
        self.assertEqual(
            self.run_cli("propose", "--week", "2026-W51", "b", "c").returncode, 0
        )
        before = self.ledger.read_bytes()
        self.assertNotEqual(
            self.run_cli("propose", "--week", "2026-W51", "d").returncode, 0
        )
        self.assertEqual(self.ledger.read_bytes(), before)
        for spelling in ("2026-W 1", "2026-W５１", "2026-W+1"):
            with self.subTest(spelling=spelling):
                self.assertNotEqual(
                    self.run_cli("propose", "--week", spelling, "d").returncode, 0
                )
                self.assertEqual(self.ledger.read_bytes(), before)
        self.assertEqual(
            self.run_cli("propose", "--week", "2026-W52", "d").returncode, 0
        )
        ledger = json.loads(self.ledger.read_text())
        ledger["weeks"]["2026-W 1"] = ["d"]
        self.ledger.write_text(json.dumps(ledger))
        result = self.run_cli("show")
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("Traceback", result.stderr)

    def test_selection_policy_and_cost_are_retained_across_updates(self):
        self.put("a", occurrences=("one", "two"))
        self.assertEqual(
            self.run_cli("propose", "--week", "2026-W51", "a").returncode, 0
        )
        candidate = json.loads(self.run_cli("show").stdout)["candidates"]["a"]
        candidate["selection"] = {
            "decision": "selected",
            "reason": "test",
            "seconds": 30,
        }
        self.assertEqual(self.run_cli("put", data=candidate).returncode, 0)
        candidate = json.loads(self.run_cli("show").stdout)["candidates"]["a"]
        candidate["policy"] = {"decision": "accepted", "reason": "test", "seconds": 60}
        candidate["tokens"] = 1000
        candidate["cost"] = 0.5
        self.assertEqual(self.run_cli("put", data=candidate).returncode, 0)
        saved = json.loads(self.run_cli("show").stdout)["candidates"]["a"]
        self.assertEqual(saved["selection"]["seconds"], 30)
        self.assertEqual(saved["policy"]["seconds"], 60)
        self.assertEqual((saved["tokens"], saved["cost"]), (1000, 0.5))


if __name__ == "__main__":
    unittest.main()
