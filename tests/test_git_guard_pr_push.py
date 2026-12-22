import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "bin/executable_git-guard-pr-push"


@unittest.skipUnless(
    shutil.which("git-guard-pr-push-native"), "native guard unavailable"
)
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
        self.mock_pr(self.base)

    def add(self, prefix, n):
        for i in range(n):
            (self.repo / f"{prefix}{i}").touch()
        self.git("add", "--", prefix + "*")
        self.git("commit", "-qm", prefix)
        return self.git("rev-parse", "HEAD")

    url = "ssh://git@github.com/org/repo.git"

    def check_push(self, blocked, url=url):
        line = f"HEAD {self.git('rev-parse', 'HEAD')} refs/heads/topic {self.old}\n"
        result = subprocess.run(
            [str(HOOK), "origin", url],
            input=line,
            text=True,
            capture_output=True,
            cwd=self.repo,
            env=self.env,
        )
        self.assertEqual(result.returncode, int(blocked), result.stderr)
        return result.stderr

    def test_reversed_with_fallbacks_and_skips(self):
        self.git("merge", "-qm", "reverse", "topic")
        self.add("extra", 1)
        self.assertIn("第一親", self.check_push(True))
        self.assertIn(
            "第一親", self.check_push(True, "git@github.com-別名:org/repo.git")
        )
        self.check_push(False, "/tmp/target.git")
        (self.repo / "bin/gh").write_text("#!/bin/sh\necho '[]'\n")
        self.check_push(False)
        (self.repo / "bin/gh").write_text("#!/bin/sh\ntrap '' TERM\nexec sleep 20\n")
        start = time.monotonic()
        error = self.check_push(True, "git@github.com-work:org/repo.git")
        self.assertLess(time.monotonic() - start, 9)
        self.assertIn("追跡ブランチ", error)
        self.assertIn("第一親", error)

    def test_normal_merge_excludes_upstream_changes(self):
        self.git("switch", "-q", "topic")
        self.git("merge", "-qm", "normal", "main")
        self.check_push(False)
        self.add("small", 39)
        (self.repo / "日本語\nname").touch()
        self.git("add", "--", "日本語\nname")
        self.git("commit", "-qm", "unusual path")
        self.check_push(False)
        self.add("more", 9)
        self.check_push(False)
        self.add("last", 1)
        self.assertIn("10 → 60", self.check_push(True))

    def test_linear_growth_requires_fivefold_increase(self):
        self.git("switch", "-q", "topic")
        self.old = self.add("more", 5)
        self.mock_pr(self.base)
        self.add("large", 59)
        self.check_push(False)
        self.add("last", 1)
        self.assertIn("15 → 75", self.check_push(True))

    def mock_pr(self, base):
        gh = self.repo / "bin/gh"
        gh.write_text(
            "#!/bin/sh\n"
            """echo '[{"baseRefName":"main","baseRefOid":"%s","headRefOid":"%s","isCrossRepository":false}]'\n"""
            % (base, self.old)
        )
        gh.chmod(0o755)
        self.env["PATH"] = str(gh.parent) + os.pathsep + self.env["PATH"]

    def test_stale_tracking_branch(self):
        initial = self.git("merge-base", self.old, self.base)
        self.git("update-ref", "refs/remotes/origin/main", initial)
        self.git("switch", "-q", "topic")
        self.git("merge", "-qm", "normal", "main")
        self.check_push(False)
        self.git("switch", "-q", "main")
        self.git("merge", "-qm", "reverse", self.old)
        self.assertIn("第一親", self.check_push(True))

    def test_unfetched_pr_tip(self):
        self.git("clone", "-q", "--bare", ".", "upstream.git")
        self.git("config", "url.upstream.git.insteadOf", self.url)
        tip = self.git(
            "--git-dir=upstream.git",
            "commit-tree",
            "main^{tree}",
            "-p",
            "main",
            "-m",
            "new",
        )
        self.git("--git-dir=upstream.git", "update-ref", "refs/heads/main", tip)
        self.mock_pr(tip)
        initial = self.git("merge-base", self.old, self.base)
        self.git("update-ref", "refs/remotes/origin/main", initial)
        self.git("switch", "-q", "topic")
        self.git("merge", "-qm", "normal", "main")
        self.check_push(False)
        self.assertEqual(self.git("rev-parse", "origin/main"), initial)
        self.git("switch", "-q", "main")
        self.git("merge", "-qm", "reverse", self.old)
        self.assertIn("第一親", self.check_push(True))
        self.mock_pr("a" * 40)
        self.assertIn("取得して", self.check_push(True))
        self.git("update-ref", "-d", "refs/remotes/origin/main")
        self.assertIn("取得して", self.check_push(True))

    def test_stale_pr_base_does_not_count_new_main_changes(self):
        self.git("switch", "-q", "topic")
        self.git("merge", "-qm", "normal", "main")
        self.mock_pr(self.git("merge-base", self.old, self.base))
        self.git("update-ref", "refs/remotes/origin/release", self.old)
        self.git(
            "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/release"
        )
        self.check_push(False)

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
        (self.repo / "updates").write_text(
            f"HEAD {self.git('rev-parse', 'HEAD')} refs/heads/topic {self.old}\n"
        )
        rejected = subprocess.run(
            [
                "git",
                "hook",
                "run",
                "--to-stdin=updates",
                "pre-push",
                "--",
                "origin",
                self.url,
            ],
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


@unittest.skipUnless(
    shutil.which("git-guard-pr-push-native"), "native guard unavailable"
)
class GuardDeploymentTest(unittest.TestCase):
    def test_existing_guard_is_kept_until_native_is_installed(self):
        chezmoi = shutil.which("chezmoi")
        native = shutil.which("git-guard-pr-push-native")
        self.assertIsNotNone(chezmoi)
        self.assertIsNotNone(native)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            home = root / "home"
            target = home / "bin/git-guard-pr-push"
            target.parent.mkdir(parents=True)
            target.write_text("old guard\n")
            target.chmod(0o755)
            path = root / "path"
            path.mkdir()
            command = [
                chezmoi,
                "--source",
                str(ROOT),
                "--destination",
                str(home),
                "--config",
                "/dev/null",
                "--config-format",
                "toml",
                "--persistent-state",
                str(root / "state"),
                "--override-data",
                '{"type":"personal"}',
                "apply",
                "--force",
                str(target),
            ]
            env = dict(os.environ, HOME=str(home), PATH=str(path))
            first = subprocess.run(command, env=env, capture_output=True, text=True)
            self.assertNotEqual(first.returncode, 0)
            self.assertIn("not managed", first.stderr)
            self.assertEqual(target.read_text(), "old guard\n")
            (path / "git-guard-pr-push-native").symlink_to(native)
            temporary_path = subprocess.run(
                command, env=env, capture_output=True, text=True
            )
            self.assertNotEqual(temporary_path.returncode, 0)
            self.assertIn("not managed", temporary_path.stderr)
            self.assertEqual(target.read_text(), "old guard\n")
            (path / "git-guard-pr-push-native").unlink()
            target.unlink()
            subprocess.run(command, env=env, check=True, capture_output=True)
            self.assertEqual(target.read_text(), HOOK.read_text())
            result = subprocess.run(
                [target, "origin", "url"], env=env, capture_output=True
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Nix profile", result.stderr.decode())
            profile = home / ".nix-profile/bin"
            profile.mkdir(parents=True)
            (profile / "git-guard-pr-push-native").symlink_to(native)
            result = subprocess.run(
                [target, "origin", "/tmp/remote"],
                input="HEAD 123 refs/heads/topic 456\n",
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            target.write_text("old guard\n")
            subprocess.run(command, env=env, check=True, capture_output=True)
            self.assertEqual(target.read_text(), HOOK.read_text())
