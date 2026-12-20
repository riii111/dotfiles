import json
import subprocess
import unittest
from pathlib import Path

SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "dot_codex/skills/task-dispatch/references/dispatch-purpose.py"
)


class PurposeSelection(unittest.TestCase):
    def setUp(self):
        self.candidates = [
            {"key": "auth-1", "purpose": "auth", "rank": 0},
            {"key": "auth-2", "purpose": "auth", "rank": 0},
            {"key": "payment-1", "purpose": "payment", "rank": 1},
            {"key": "auth-3", "purpose": "auth", "rank": 2},
            {"key": "payment-2", "purpose": "payment", "rank": 2},
        ]

    def invoke(self, selection=None, limit=5):
        data = {"candidates": self.candidates, "limit": limit}
        if selection is not None:
            data["selection"] = selection
        return subprocess.run(
            ["python3", str(SCRIPT)],
            input=json.dumps(data),
            text=True,
            capture_output=True,
        )

    def test_default_never_fills_with_other_purposes(self):
        self.assertEqual(
            json.loads(self.invoke(limit=5).stdout)["selected"],
            ["auth-1", "auth-2"],
        )
        self.assertEqual(
            json.loads(self.invoke(limit=1).stdout)["selected"], ["auth-1"]
        )
        self.assertEqual(json.loads(self.invoke(limit=0).stdout)["selected"], [])

    def test_partial_and_multiple_purpose_selections(self):
        partial = {"keys": ["auth-1", "auth-2"], "count": 2}
        self.assertEqual(
            json.loads(self.invoke(partial).stdout)["selected"], ["auth-1", "auth-2"]
        )
        both = {"purposes": ["auth", "payment"], "count": 5}
        self.assertEqual(
            json.loads(self.invoke(both).stdout)["selected"],
            [c["key"] for c in self.candidates],
        )

    def test_same_rank_can_group_past_another_purpose(self):
        for candidate in self.candidates:
            candidate["rank"] = 0
        self.assertEqual(
            json.loads(self.invoke().stdout)["selected"],
            ["auth-1", "auth-2", "auth-3"],
        )

    def test_priority_order_must_be_valid(self):
        self.candidates[1]["rank"] = 2
        self.assertNotEqual(self.invoke().returncode, 0)

    def test_invalid_selection_never_returns_selected(self):
        cases = [
            {"purposes": ["auth"], "count": 2},
            {"purposes": ["unknown"], "count": 1},
            {"keys": ["auth-1"]},
            {"keys": ["auth-1", "auth-1"], "count": 2},
            {"purposes": ["auth", "payment"], "count": 5},
        ]
        for case in cases:
            with self.subTest(case=case):
                result = self.invoke(case, limit=4)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")

    def test_duplicate_candidates_rejected(self):
        self.candidates.append(self.candidates[0])
        self.assertNotEqual(self.invoke().returncode, 0)


if __name__ == "__main__":
    unittest.main()
