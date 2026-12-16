import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "bin/executable_git-guard-pr-push"


class PushGuardTest(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(
            ["git", *args], cwd=self.repo, env=self.env, text=True
        ).strip()

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.repo = Path(directory.name)
        self.env = dict(os.environ, HOME=str(self.repo), GIT_CONFIG_NOSYSTEM="1")
        for key in ("GIT_CONFIG_GLOBAL", "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
            self.env.pop(key, None)
        self.git("init", "-q", "-b", "main")
        config = (
            (ROOT / "dot_gitconfig.tmpl")
            .read_text()
            .split('[hook "guard-pr-push"]')[1]
            .split("\n\n")[0]
        )
        (self.repo / ".gitconfig").write_text(
            '[user]\n name = Tester\n email = test@example.org\n[hook "guard-pr-push"]'
            + config
        )
        (self.repo / "bin").mkdir()
        shutil.copy(HOOK, self.repo / "bin/git-guard-pr-push")
        self.git("commit", "--allow-empty", "-qm", "initial")
        self.git("switch", "-qc", "topic")
        self.old = self.add("topic", 10)
        self.git("switch", "-q", "main")
        self.base = self.add("upstream", 80)
        self.git("update-ref", "refs/remotes/origin/main", self.base)

    def add(self, prefix, n):
        for i in range(n):
            (self.repo / f"{prefix}{i}").touch()
        self.git("add", "--", prefix + "*")
        self.git("commit", "-qm", prefix)
        return self.git("rev-parse", "HEAD")

    def check_push(self, blocked):
        line = f"HEAD {self.git('rev-parse', 'HEAD')} refs/heads/topic {self.old}\n"
        result = subprocess.run(
            [str(HOOK), "origin", "local"],
            input=line,
            text=True,
            capture_output=True,
            cwd=self.repo,
            env=self.env,
        )
        self.assertEqual(result.returncode, int(blocked), result.stderr)
        return result.stderr

    def test_reversed_with_followup(self):
        self.git("merge", "-qm", "reverse", "topic")
        self.add("extra", 1)
        self.assertIn("第一親", self.check_push(True))

    def test_normal_merge_excludes_upstream_changes(self):
        self.git("switch", "-q", "topic")
        self.git("merge", "-qm", "normal", "main")
        self.check_push(False)
        self.add("small", 49)
        self.check_push(False)
        self.add("last", 1)
        self.assertIn("10 → 60", self.check_push(True))

    def test_stale_pr_base_does_not_count_new_main_changes(self):
        self.git("switch", "-q", "topic")
        self.git("merge", "-qm", "normal", "main")
        gh = self.repo / "bin/gh"
        gh.write_text(
            "#!/bin/sh\n"
            """echo '[{"baseRefName":"main","baseRefOid":"%s","headRefOid":"%s","isCrossRepository":false}]'\n"""
            % (self.git("merge-base", self.old, self.base), self.old)
        )
        gh.chmod(0o755)
        self.env["PATH"] = str(gh.parent) + os.pathsep + self.env["PATH"]
        self.git("update-ref", "refs/remotes/origin/release", self.old)
        self.git(
            "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/release"
        )
        result = subprocess.run(
            [str(HOOK), "origin", "ssh://git@github.com/org/repo.git"],
            input=f"HEAD {self.git('rev-parse', 'HEAD')} refs/heads/topic {self.old}\n",
            cwd=self.repo,
            env=self.env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_existing_hook_receives_same_input(self):
        hooks = subprocess.run(
            ["git", "hook", "list", "pre-push"],
            cwd=self.repo,
            env=self.env,
            capture_output=True,
            text=True,
        )
        if "guard-pr-push" not in hooks.stdout:
            self.skipTest("Git without config-based hooks")
        self.git("init", "-q", "--bare", "target.git")
        self.git("remote", "add", "origin", "target.git")
        self.git("push", "-q", "origin", "topic")
        self.git("merge", "-qm", "reverse", "topic")
        rejected = subprocess.run(
            ["git", "push", "-q", "origin", "HEAD:topic"],
            cwd=self.repo,
            env=self.env,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("第一親", rejected.stderr)
        hook = self.repo / ".git/hooks/pre-push"
        hook.write_text("#!/bin/sh\ncat > received\nexit 1\n")
        hook.chmod(0o755)
        self.git("switch", "-q", "topic")
        self.git("merge", "-qm", "normal", self.base)
        push = subprocess.run(
            ["git", "push", "-q", "origin", "topic"],
            cwd=self.repo,
            env=self.env,
            capture_output=True,
        )
        self.assertNotEqual(push.returncode, 0)
        self.assertEqual(
            (self.repo / "received").read_text().split(),
            [
                "refs/heads/topic",
                self.git("rev-parse", "HEAD"),
                "refs/heads/topic",
                self.old,
            ],
        )
