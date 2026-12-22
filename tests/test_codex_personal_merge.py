import json
import shutil
import subprocess
import unittest


@unittest.skipUnless(
    shutil.which("codex-personal-merge"), "requires the full test shell"
)
class PersonalMergeCliTest(unittest.TestCase):
    def test_invalid_requests_are_refused_before_github_access(self):
        valid = {
            "repo": "riii111/example",
            "operation": "merge",
            "method": "squash",
            "targets": [{"number": 1, "head": "a" * 40}],
        }
        for update in (
            {"repo": "company/example"},
            {"operation": "admin"},
            {"targets": [{"number": True, "head": "a" * 40}]},
            {"targets": [{"number": 1, "head": "bad"}]},
            {"extra": True},
        ):
            with self.subTest(update=update):
                result = subprocess.run(
                    ["codex-personal-merge"],
                    input=json.dumps({**valid, **update}),
                    text=True,
                    capture_output=True,
                    timeout=5,
                )
                self.assertEqual(result.returncode, 1)
                self.assertIn("refused or result unknown", result.stderr)
                self.assertEqual(result.stdout, "")

    def test_arguments_are_rejected(self):
        result = subprocess.run(
            ["codex-personal-merge", "--help"],
            input="{}",
            text=True,
            capture_output=True,
            timeout=5,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("standard input", result.stderr)


if __name__ == "__main__":
    unittest.main()
