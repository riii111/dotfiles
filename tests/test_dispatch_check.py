import runpy
import tempfile
import unittest
from pathlib import Path

CHECK = (
    Path(__file__).resolve().parents[1]
    / "dot_codex/skills/task-orchestration/references/dispatch-check.py"
)
check = runpy.run_path(str(CHECK))["check"]


class DispatchCheck(unittest.TestCase):
    def test_requires_explicit_exclusion_and_readable_desk(self):
        with tempfile.TemporaryDirectory() as tmp:
            desk = Path(tmp)
            self.assertNotEqual(check(desk, False), "clear")
            self.assertNotEqual(check(desk / "missing", True), "clear")
            (desk / "items").mkdir()
            self.assertEqual(check(desk, True), "clear")

    def test_retained_records_require_case_by_case_comparison(self):
        with tempfile.TemporaryDirectory() as tmp:
            desk = Path(tmp)
            (desk / "items").mkdir()
            (desk / "items/old.yaml").write_text("key: manual:other\nstatus: done\n")
            self.assertEqual(check(desk, True), "inspect-records")
            (desk / "config.yaml").touch()
            self.assertTrue(check(desk, True).startswith("review:"))

    def test_does_not_clear_ambiguous_ownership(self):
        for entry in (
            "config.yaml",
            ".lock",
            "items/alias.yaml",
            "requests/old.json",
            "items",
        ):
            with self.subTest(entry=entry), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / entry
                path.parent.mkdir(exist_ok=True)
                path.touch()
                self.assertNotEqual(check(Path(tmp), True), "clear")
