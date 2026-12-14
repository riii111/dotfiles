import runpy
import unittest
from pathlib import Path

CHECK = (
    Path(__file__).resolve().parents[1]
    / "dot_codex/skills/task-orchestration/references/dispatch-check.py"
)
assignments = runpy.run_path(str(CHECK))["assignments"]


def registration(*issues, thread="parent", repos=("org/app",)):
    return dict(
        active=True, threadId=thread, repositories=list(repos), issues=list(issues)
    )


class DispatchCheck(unittest.TestCase):
    def test_only_explicit_issues_are_reserved_even_across_repositories(self):
        row = registration(
            "org/other#7", "https://github.com/Org/Other/issues/7", "manual:job"
        )
        self.assertEqual(
            assignments([row]),
            {
                "owners": {"gh:org/other#7": ["parent"], "manual:job": ["parent"]},
                "unresolved": [],
            },
        )

    def test_stop_or_expiry_returns_issue_to_dispatch(self):
        row = registration("#7", "7", "gh:org/app#7")
        self.assertEqual(assignments([row])["owners"], {"gh:org/app#7": ["parent"]})
        self.assertEqual(assignments([{**row, "active": False}]), assignments([]))
        self.assertEqual(assignments([registration()])["owners"], {})

    def test_conflicting_threads_remain_visible(self):
        rows = [registration("org/app#7", thread=t) for t in ("a", "b")]
        self.assertEqual(assignments(rows)["owners"], {"gh:org/app#7": ["a", "b"]})

    def test_ambiguous_number_does_not_reserve_unrelated_issue(self):
        row = registration("#7", repos=("org/app", "org/other"))
        self.assertEqual(
            assignments([row]),
            {"owners": {}, "unresolved": [{"threadId": "parent", "issue": "#7"}]},
        )

    def test_failed_lookup_is_not_an_empty_list(self):
        with self.assertRaises(ValueError):
            assignments({"outcome": "tool_error"})
