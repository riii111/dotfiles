import json
import runpy
import unittest
from pathlib import Path

SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "dot_codex/skills/task-dispatch/references/dispatch-picker.py"
)
render = runpy.run_path(str(SCRIPT))["render"]


class DispatchPickerTest(unittest.TestCase):
    def setUp(self):
        self.item = dict(
            key="gh:a/b#1",
            kind="research",
            group="単独のIssue",
            task="</script><script>alert(1)</script>",
            rank=2,
            reason="調査",
            status="追加候補",
        )

    def test_priority_and_safe_embedding(self):
        first = dict(self.item, key="gh:c/d#1", rank=1)
        page = render([self.item, first]).decode()
        self.assertNotIn(self.item["task"], page)
        rows, _ = json.JSONDecoder().raw_decode(page.split("const items = ")[1])
        self.assertEqual(rows, [first, self.item])

    def test_reject_ambiguous_or_unknown_rows(self):
        for rows in (
            [self.item, self.item],
            [dict(self.item, status="不明")],
            [dict(self.item, key="#1")],
        ):
            with self.assertRaises(ValueError):
                render(rows)
