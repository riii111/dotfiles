import importlib.machinery
import importlib.util
import io
import unittest
from contextlib import redirect_stderr
from pathlib import Path


SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "dot_codex/skills/task-issue/scripts/executable_validate.py"
)
loader = importlib.machinery.SourceFileLoader("task_issue_validate", str(SCRIPT))
spec = importlib.util.spec_from_loader(loader.name, loader)
assert spec and spec.loader
validate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validate)


class DraftTest(unittest.TestCase):
    def test_warns_on_title_and_parent_only(self):
        for title, body in [
            ("検索を直す", "# 検索を直す\n"),
            ("検索を直す", "親: owner/repo#12\n"),
        ]:
            with self.subTest(body=body), redirect_stderr(io.StringIO()) as stderr:
                validate.check_draft(title, body)
                self.assertIn("warning:", stderr.getvalue())

    def test_parent_reference_with_explanation_is_not_parent_only(self):
        with redirect_stderr(io.StringIO()) as stderr:
            validate.check_draft("検索を直す", "親: #12 の検索性能を改善する。")
        self.assertEqual(stderr.getvalue(), "")


class ParentTest(unittest.TestCase):
    def test_parent_must_match_repository_and_number(self):
        data = {
            "schemaVersion": 1,
            "data": {"parent": {"repository": "owner/repo", "number": 12}},
        }
        validate.check_parent(data, "owner/repo#12")
        for expected in ("owner/other#12", "owner/repo#13", "none"):
            with self.subTest(expected=expected), self.assertRaises(ValueError):
                validate.check_parent(data, expected)

    def test_missing_or_invalid_response_never_matches_none(self):
        for data in (
            {},
            {"schemaVersion": 1, "data": {}},
            {"schemaVersion": 1, "data": {"parent": {}}},
        ):
            with self.subTest(data=data), self.assertRaises(ValueError):
                validate.check_parent(data, "none")
        validate.check_parent({"schemaVersion": 1, "data": {"parent": None}}, "none")


if __name__ == "__main__":
    unittest.main()
