import shutil
import subprocess
import unittest


@unittest.skipUnless(shutil.which("codex-personal-merge"), "unavailable")
class PersonalMergeCliTest(unittest.TestCase):
    def test_rejects_invalid_requests(self):
        target = '{"number":NUMBER,"head":"HEAD"}'
        base = (
            '{"repo":"REPO","operation":"merge","method":"squash","targets":[TARGET]}'
        )
        template = base.replace("REPO", "riii111/example")
        bad = target.replace("HEAD", "bad")
        valid = target.replace("NUMBER", "1").replace("HEAD", "a" * 40)
        cases = [
            (template.replace("TARGET", bad.replace("NUMBER", n)), reason)
            for n, reason in (
                ("1.0", "invalid pull request number"),
                ("1e0", "invalid pull request number"),
                ("true", "invalid pull request number"),
                ("1", "a full head SHA is required"),
            )
        ]
        cases.extend(
            [
                (
                    base.replace("REPO", "company/example").replace("TARGET", valid),
                    "only an explicit riii111 repository is allowed",
                ),
                (
                    template.replace("merge", "admin").replace("TARGET", valid),
                    "invalid operation or merge method",
                ),
                (template.replace("TARGET", valid + "," + valid), "duplicate targets"),
                (
                    template.replace("TARGET", valid)[:-1] + ',"extra":true}',
                    "expected repo, operation, method and targets",
                ),
            ]
        )
        for payload, reason in cases:
            with self.subTest(reason=reason):
                result = subprocess.run(
                    ["codex-personal-merge"],
                    input=payload,
                    text=True,
                    capture_output=True,
                    timeout=5,
                )
                self.assertEqual(result.returncode, 1)
                self.assertIn(reason, result.stderr)
                self.assertEqual(result.stdout, "")
