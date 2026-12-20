import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "bin/executable_pr-confirm"


class PrConfirmTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.com")
        self.bin = self.root / "bin"
        self.bin.mkdir()
        stub = self.bin / "gh-loupe"
        stub.write_text('#!/bin/sh\ncat "$TEST_PR_RESPONSE"\n')
        stub.chmod(0o755)
        self.response = self.root / "response.json"
        self.env = {
            **os.environ,
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "XDG_STATE_HOME": str(self.root / "state"),
            "TEST_PR_RESPONSE": str(self.response),
        }

    def git(self, *args):
        return subprocess.run(
            ["git", *args],
            cwd=self.repo,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def commit(self, contents):
        (self.repo / "file.txt").write_text(contents)
        self.git("add", "file.txt")
        self.git("commit", "-qm", contents.strip())
        return self.git("rev-parse", "HEAD")

    def head(self, sha):
        self.response.write_text(
            json.dumps(
                {
                    "schemaVersion": 1,
                    "data": {
                        "pullRequest": {
                            "number": 12,
                            "state": "OPEN",
                            "headRefOid": sha,
                        }
                    },
                }
            )
        )

    def run_cli(self, *args):
        return subprocess.run(
            ["python3", str(SCRIPT), *args],
            cwd=self.repo,
            env=self.env,
            capture_output=True,
            text=True,
        )

    def test_confirmation_and_revalidation(self):
        first = self.commit("first\n")
        self.head(first)
        show = self.run_cli("show", "owner/repo", "12")
        self.assertIn("first confirmation", show.stdout)
        self.assertIn(first, show.stdout)
        self.assertNotEqual(
            self.run_cli("confirm", "owner/repo", "12", "--sha", "0" * 40).returncode, 0
        )
        self.assertIn(
            "first confirmation", self.run_cli("show", "owner/repo", "12").stdout
        )
        confirmed = self.run_cli("confirm", "owner/repo", "12", "--sha", first)
        self.assertEqual(confirmed.returncode, 0, confirmed.stderr)
        self.assertIn("deletion: not performed", confirmed.stdout)
        self.assertIn("unchanged", self.run_cli("show", "owner/repo", "12").stdout)
        second = self.commit("second\n")
        self.head(second)
        changed = self.run_cli("show", "owner/repo", "12")
        self.assertIn("additional changes", changed.stdout)
        self.assertIn("+second", changed.stdout)
        self.assertNotEqual(
            self.run_cli("confirm", "owner/repo", "12", "--sha", first).returncode, 0
        )
        self.assertIn(first, self.run_cli("show", "owner/repo", "12").stdout)
        self.git("reset", "--hard", first)
        rewritten = self.commit("rewritten\n")
        self.head(rewritten)
        self.assertIn("history rewritten", self.run_after_rewrite(second, rewritten))

    def run_after_rewrite(self, previous, head):
        self.head(previous)
        result = self.run_cli("confirm", "owner/repo", "12", "--sha", previous)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.head(head)
        return self.run_cli("show", "owner/repo", "12").stdout

    def test_missing_commit_and_bad_record_do_not_guess(self):
        first = self.commit("first\n")
        self.head(first)
        self.assertEqual(
            self.run_cli("confirm", "owner/repo", "12", "--sha", first).returncode, 0
        )
        self.head("a" * 40)
        self.assertIn(
            "commit missing locally", self.run_cli("show", "owner/repo", "12").stdout
        )
        path = self.root / "state/pr-confirm/owner/repo/12.json"
        path.write_text("{}")
        result = self.run_cli("confirm", "owner/repo", "12", "--sha", "a" * 40)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(path.read_text(), "{}")

    def test_shallow_history_is_unknown_until_fetched(self):
        first = self.commit("first\n")
        second = self.commit("second\n")
        shallow = self.root / "shallow"
        subprocess.run(
            ["git", "clone", "-q", "--depth=1", self.repo.as_uri(), str(shallow)],
            check=True,
        )
        self.repo = shallow
        self.git("fetch", "-q", "--depth=1", "origin", first)
        self.head(first)
        self.assertEqual(
            self.run_cli("confirm", "owner/repo", "12", "--sha", first).returncode, 0
        )
        self.head(second)
        self.assertIn(
            "shallow history", self.run_cli("show", "owner/repo", "12").stdout
        )
        self.git("fetch", "-q", "--unshallow", "origin")
        self.assertIn(
            "additional changes", self.run_cli("show", "owner/repo", "12").stdout
        )


if __name__ == "__main__":
    unittest.main()
