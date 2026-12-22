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
        for update, reason in (
            (
                {"repo": "company/example"},
                "only an explicit riii111 repository is allowed",
            ),
            ({"operation": "admin"}, "invalid operation or merge method"),
            (
                {"targets": [{"number": True, "head": "a" * 40}]},
                "invalid pull request number",
            ),
            (
                {"targets": [{"number": 1, "head": "bad"}]},
                "a full head SHA is required",
            ),
            ({"extra": True}, "expected repo, operation, method and targets"),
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
                self.assertIn(reason, result.stderr)
                self.assertEqual(result.stdout, "")

    def test_number_requires_an_integer_literal(self):
        template = json.dumps(
            {
                "repo": "riii111/example",
                "operation": "merge",
                "method": "squash",
                "targets": [{"number": "NUMBER", "head": "bad"}],
            }
        )
        for literal, reason in (
            ("1.0", "invalid pull request number"),
            ("1e0", "invalid pull request number"),
            ("1", "a full head SHA is required"),
        ):
            with self.subTest(literal=literal):
                result = subprocess.run(
                    ["codex-personal-merge"],
                    input=template.replace('"NUMBER"', literal),
                    text=True,
                    capture_output=True,
                    timeout=5,
                )
                self.assertEqual(result.returncode, 1)
                self.assertIn(reason, result.stderr)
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
