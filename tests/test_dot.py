import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from bin.lib.dot import cli


class ShellSafetyTest(unittest.TestCase):
    def test_lint_excludes_templates_and_zsh(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bash, template, zsh = (
                root / name for name in ("check.sh", "check.sh.tmpl", "hook.zsh")
            )
            bash.write_text("#!/bin/bash\n")
            template.write_text("#!/bin/bash\n{{ end }}\n")
            zsh.write_text("#!/bin/zsh\n")
            self.assertEqual(
                cli.collect_lintable_shell_targets([bash, template, zsh]), [bash]
            )

    def test_template_render_uses_throwaway_home_and_state(self):
        bash = shutil.which("bash")
        if not bash:
            self.skipTest("bash is not installed")
        real_run = subprocess.run
        homes = []

        def run(args, **kwargs):
            if args[0] != "/bin/chezmoi":
                return real_run(args, **kwargs)
            env = kwargs["env"]
            home = Path(env["HOME"])
            homes.append(home)
            self.assertTrue(home.is_dir())
            self.assertNotEqual(home, Path.home())
            self.assertEqual(set(env), {"PATH", "HOME"})
            self.assertEqual(
                Path(args[args.index("--persistent-state") + 1]).parent, home
            )
            return subprocess.CompletedProcess(args, 0, stdout=b"echo ok\n", stderr=b"")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = root / cli.CHEZMOI_TEST_DATA_DIR
            data.mkdir(parents=True)
            for machine in cli.MACHINE_TYPES:
                (data / f"{machine}.toml").write_text("")
            template = root / "script.sh.tmpl"
            template.write_text("echo ok\n")
            with (
                mock.patch("shutil.which", return_value="/bin/chezmoi"),
                mock.patch("subprocess.run", side_effect=run),
            ):
                self.assertEqual(cli.check_shell_template(root, template, bash), [])
            self.assertEqual(len(homes), len(cli.MACHINE_TYPES))
            self.assertTrue(all(not home.exists() for home in homes))


class OndemandTestsTest(unittest.TestCase):
    def test_streams_unittest_output_and_fails_on_skips(self):
        cases = (
            ("pass", 0),
            ("self.skipTest('no tool')", 1),
        )
        for body, expected in cases:
            with self.subTest(body), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / "tests/ondemand").mkdir(parents=True)
                (root / "tests/ondemand/test_x.py").write_text(
                    "import unittest\n\n\nclass T(unittest.TestCase):\n"
                    f"    def test_x(self):\n        {body}\n"
                )
                with (
                    mock.patch("sys.stderr") as stderr,
                    mock.patch("sys.stdout"),
                ):
                    code = cli.run_ondemand_tests(root, [])
                self.assertEqual(code, expected)
                written = "".join(call.args[0] for call in stderr.write.call_args_list)
                self.assertIn("test_x", written)


@unittest.skipUnless(shutil.which("ruff"), "ruff is not installed")
class AgentHookTestsTest(unittest.TestCase):
    def test_a_failing_hook_test_fails_unless_skipped(self):
        dotctl = Path(__file__).resolve().parents[1] / "bin/executable_dotctl"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            (root / "tests").mkdir()
            (root / "tests/test_ok.py").write_text(
                "import unittest\n\n\nclass T(unittest.TestCase):\n"
                "    def test_ok(self):\n        pass\n"
            )
            (root / "tests/test-comment-review-hook.sh").write_text("exit 1\n")
            for args, expected in (([], 1), (["--skip-agent-hooks"], 0)):
                result = subprocess.run(
                    [sys.executable, str(dotctl), "test", *args],
                    cwd=root,
                    capture_output=True,
                    # An inherited GIT_DIR would point dotctl at this checkout instead.
                    env={
                        k: v for k, v in os.environ.items() if not k.startswith("GIT_")
                    },
                )
                self.assertEqual(result.returncode, expected, args)


class SyncCheckoutsTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        # An inherited GIT_DIR would point git at this checkout instead.
        environment = mock.patch.dict(
            os.environ,
            {k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
            clear=True,
        )
        environment.start()
        self.addCleanup(environment.stop)

    def init(self, path, branch="main"):
        subprocess.run(["git", "init", "-q", "-b", branch, str(path)], check=True)
        self.commit(path)

    def commit(self, path):
        subprocess.run(
            [
                "git",
                "-C",
                str(path),
                "-c",
                "user.name=test",
                "-c",
                "user.email=test@example.com",
                "-c",
                "commit.gpgsign=false",
                "commit",
                "-q",
                "--allow-empty",
                "-m",
                "change",
            ],
            check=True,
        )

    def target(self, name, setup=(("install",),), follows_commit=False):
        return cli.SyncTarget(
            name=name,
            path=self.root / name,
            repo=None,
            setup=setup,
            moved_notice=f"reopen {name}",
            setup_follows_commit=follows_commit,
        )

    def sync(self, targets, failing=None, pull_moves=False, force=False):
        self.calls = []

        def run_command(target, args, cwd):
            self.calls.append(args)
            if args[:2] == ["git", "pull"] and pull_moves:
                self.commit(cwd)
            return args != failing

        with (
            mock.patch.object(cli, "run_sync_command", run_command),
            mock.patch("sys.stdout") as stdout,
            mock.patch("sys.stderr"),
        ):
            code = cli.sync_checkouts(targets, force=force)
        printed = "".join(call.args[0] for call in stdout.write.call_args_list)
        return code, printed

    def test_changes_nothing_when_a_checkout_is_off_main(self):
        self.init(self.root / "first")
        self.init(self.root / "second", branch="topic")
        with self.assertRaisesRegex(RuntimeError, "second is on topic, not main"):
            self.sync([self.target("first"), self.target("second")])
        self.assertEqual(self.calls, [])

    def test_detached_main_commit_blocks_all_pulls(self):
        target = self.target("app")
        self.init(target.path)
        subprocess.run(["git", "switch", "-q", "--detach"], cwd=target.path, check=True)
        with self.assertRaisesRegex(RuntimeError, "a detached HEAD"):
            self.sync([target])
        self.assertEqual(self.calls, [])

    def test_pull_colors_only_for_terminal_and_skips_only_dotfiles_hook(self):
        pull = ["git", "pull", "--ff-only"]
        done = subprocess.CompletedProcess(pull, 0)
        with (
            mock.patch.dict(os.environ, NO_COLOR=""),
            mock.patch("sys.stdout.isatty", return_value=True) as tty,
            mock.patch.object(cli.subprocess, "run", return_value=done) as run,
        ):
            cli.run_sync_command(self.target("app"), pull, self.root)
            self.assertIn("color.diff=always", run.call_args.args[0])
            self.assertIsNone(run.call_args.kwargs["env"])
            tty.return_value = False
            cli.run_sync_command(self.target("app"), pull, self.root)
            self.assertEqual(run.call_args.args[0], pull)
            cli.run_sync_command(self.target("dotfiles"), pull, self.root)
            self.assertEqual(run.call_args.kwargs["env"]["DOTCTL_SYNC_DOTFILES"], "1")
            cli.run_sync_command(
                self.target("dotfiles"), ["chezmoi", "apply"], self.root
            )
            self.assertIsNone(run.call_args.kwargs["env"])

    def test_other_targets_finish_after_a_failing_step(self):
        self.init(self.root / "first")
        self.init(self.root / "second")
        code, printed = self.sync(
            [
                self.target("first", setup=(("build",), ("link",))),
                self.target("second"),
            ],
            failing=["build"],
        )
        self.assertEqual(code, 1)
        self.assertEqual(self.calls.count(["git", "pull", "--ff-only"]), 2)
        self.assertIn(["build"], self.calls)
        self.assertNotIn(["link"], self.calls)
        self.assertIn(["install"], self.calls)
        self.assertRegex(printed, r"first: \w+ \(unchanged\), failed")
        self.assertRegex(printed, r"second: \w+ \(unchanged\)")

    def test_missing_checkouts_are_cloned_concurrently_before_branch_check(self):
        targets = [
            self.target(name)._replace(repo=name) for name in ("first", "second")
        ]
        clones = threading.Barrier(2, timeout=5)

        def run(target, args, cwd):
            if args[:2] == ["ghq", "get"]:
                clones.wait()
                self.init(target.path)
            return True

        with mock.patch.object(cli, "run_sync_command", run), mock.patch("sys.stdout"):
            self.assertEqual(cli.sync_checkouts(targets), 0)

    def test_sync_output_keeps_failure_details_and_dotfiles_attached(self):
        target = self.target("other")
        failed = subprocess.CompletedProcess(
            ["install"], 1, stdout="output", stderr="reason"
        )
        with (
            mock.patch.object(cli.subprocess, "run", return_value=failed) as run,
            mock.patch("sys.stderr") as stderr,
        ):
            self.assertFalse(cli.run_sync_command(target, ["install"], self.root))
        self.assertIn("reason", "".join(c.args[0] for c in stderr.write.call_args_list))
        self.assertTrue(run.call_args.kwargs["capture_output"])
        done = subprocess.CompletedProcess(["chezmoi", "apply"], 0)
        with mock.patch.object(cli.subprocess, "run", return_value=done) as run:
            self.assertTrue(
                cli.run_sync_command(
                    self.target("dotfiles"), ["chezmoi", "apply"], self.root
                )
            )
        self.assertFalse(run.call_args.kwargs["capture_output"])

    def test_invalid_output_bytes_preserve_failure_and_other_summary(self):
        failed = self.target(
            "failed",
            setup=(
                (
                    sys.executable,
                    "-c",
                    "import os; os.write(2, b'reason: \\xff'); exit(1)",
                ),
            ),
        )
        other = self.target("other", setup=((sys.executable, "-c", "print('done')"),))
        for target in (failed, other):
            self.init(target.path)
        run = cli.run_sync_step

        def run_step(target, step):
            return True if step[0] == "git" else run(target, step)

        with (
            mock.patch.object(cli, "run_sync_step", run_step),
            mock.patch("sys.stdout") as stdout,
            mock.patch("sys.stderr") as stderr,
        ):
            self.assertEqual(cli.sync_checkouts([failed, other]), 1)
        output = "".join(call.args[0] for call in stdout.write.call_args_list)
        errors = "".join(call.args[0] for call in stderr.write.call_args_list)
        self.assertIn("reason:", errors)
        self.assertIn("failed:", output)
        self.assertIn("other:", output)
        self.assertIn("done", output)

    def test_setup_git_error_reports_stderr(self):
        target = self.target("app", follows_commit=True)
        self.init(target.path)
        capture = cli.run_capture

        def run_capture(*args, **kwargs):
            if "--git-path" in args:
                raise subprocess.CalledProcessError(
                    128, args, stderr="git error detail"
                )
            return capture(*args, **kwargs)

        with (
            mock.patch.object(cli, "run_capture", run_capture),
            mock.patch.object(cli, "run_sync_step", return_value=True),
            mock.patch("sys.stdout"),
            mock.patch("sys.stderr") as stderr,
        ):
            self.assertEqual(cli.sync_checkouts([target]), 1)
        self.assertIn(
            "git error detail", "".join(c.args[0] for c in stderr.write.call_args_list)
        )

    def test_pulls_and_setups_run_concurrently_with_dotfiles_dependency(self):
        targets = [self.target(name) for name in ("dotfiles", "harnexus-crew", "other")]
        for target in targets:
            self.init(target.path)
        pulls = threading.Barrier(3, timeout=5)
        other_started = threading.Event()
        dotfiles_done = threading.Event()

        def run(target, args, cwd):
            if args[:2] == ["git", "pull"]:
                pulls.wait()
            elif target.name == "dotfiles":
                self.assertTrue(other_started.wait(5))
                dotfiles_done.set()
            elif target.name == "harnexus-crew":
                self.assertTrue(dotfiles_done.is_set())
            else:
                other_started.set()
            return True

        with mock.patch.object(cli, "run_sync_command", run), mock.patch("sys.stdout"):
            self.assertEqual(cli.sync_checkouts(targets), 0)

    def test_dotfiles_failure_skips_crew_but_other_setup_finishes(self):
        targets = [self.target(name) for name in ("dotfiles", "harnexus-crew", "other")]
        for target in targets:
            self.init(target.path)
        calls = []

        def run(target, args, cwd):
            calls.append((target.name, args))
            return not (target.name == "dotfiles" and args == ["install"])

        with (
            mock.patch.object(cli, "run_sync_command", run),
            mock.patch("sys.stdout"),
            mock.patch("sys.stderr"),
        ):
            self.assertEqual(cli.sync_checkouts(targets), 1)
        self.assertNotIn(("harnexus-crew", ["install"]), calls)
        self.assertIn(("other", ["install"]), calls)

    def setup_runs(self, target, **options):
        code, _ = self.sync([target], **options)
        return code, self.calls[1:]

    def test_sets_up_a_commit_once(self):
        self.init(self.root / "app")
        app = self.target("app", follows_commit=True)
        self.assertEqual(self.setup_runs(app), (0, [["install"]]))
        self.assertEqual(self.setup_runs(app), (0, []))
        self.assertEqual(self.setup_runs(app, pull_moves=True), (0, [["install"]]))
        every_run = self.target("app")
        self.assertEqual(self.setup_runs(every_run), (0, [["install"]]))

    def test_sets_up_again_after_a_failed_setup(self):
        self.init(self.root / "app")
        app = self.target("app", follows_commit=True)
        self.assertEqual(self.setup_runs(app, failing=["install"]), (1, [["install"]]))
        self.assertEqual(self.setup_runs(app), (0, [["install"]]))
        self.assertEqual(
            self.setup_runs(app, failing=["install"], force=True), (1, [["install"]])
        )
        self.assertEqual(self.setup_runs(app), (0, [["install"]]))

    def test_desk_setup_uses_installer_and_respects_force(self):
        app = next(t for t in cli.AGENT_TOOLS if t.name == "harnexus-desk")
        self.assertEqual(app.repo, "git@github.com:riii111/harnexus-desk.git")
        app = app._replace(path=self.root / "harnexus-desk")
        self.init(app.path)
        install = ["python3", "scripts/install.py"]
        self.assertEqual(self.setup_runs(app), (0, [install]))
        self.assertEqual(self.setup_runs(app), (0, []))
        self.assertEqual(self.setup_runs(app, force=True), (0, [install]))

    def test_pr_wake_sync_reports_watch_restart(self):
        label = "io.github.riii111.pr-wake.watch"
        header = "PID\tStatus\tLabel\n"

        def listing(pid):
            return (0, header + f"{pid}\t0\t{label}\n")

        cases = (
            (
                "changed",
                [listing(123), listing("-"), listing(456)],
                "PID changed from 123 to 456",
            ),
            (
                "unchanged",
                [listing(123), listing(123), (1, "")],
                "restart was not verified",
            ),
            ("unavailable", [listing(123), (1, "")], "restart was not verified"),
            ("bad-header", [(0, "")], "restart was not verified"),
            ("stopped", [listing("-")], None),
            ("missing", [(0, header)], None),
        )
        configured = next(t for t in cli.AGENT_TOOLS if t.name == "pr-wake")
        self.assertEqual(configured.repo, "git@github.com:riii111/pr-wake.git")
        real_run = subprocess.run
        for name, responses, expected in cases:
            with self.subTest(name=name):
                app = configured._replace(path=self.root / name)
                self.init(app.path)
                remaining = iter(responses)
                queries = []

                def run(args, **kwargs):
                    if args == ["launchctl", "list"]:
                        queries.append(args)
                        code, output = next(remaining)
                        return subprocess.CompletedProcess(args, code, stdout=output)
                    return real_run(args, **kwargs)

                with (
                    mock.patch.object(cli.sys, "platform", "darwin"),
                    mock.patch.object(cli.subprocess, "run", side_effect=run),
                    mock.patch.object(cli.time, "sleep"),
                ):
                    code, printed = self.sync([app])
                self.assertEqual(code, 0)
                self.assertEqual(self.calls[-1], ["scripts/install.sh"])
                self.assertEqual(len(queries), len(responses))
                if expected:
                    self.assertIn(expected, printed)
                else:
                    self.assertNotIn("watch", printed)

    def test_pr_wake_failed_install_is_retried(self):
        app = next(t for t in cli.AGENT_TOOLS if t.name == "pr-wake")
        app = app._replace(path=self.root / "pr-wake")
        self.init(app.path)
        label = "io.github.riii111.pr-wake.watch"
        responses = iter((123, 123, 456, 456, 789))
        real_run = subprocess.run

        def run(args, **kwargs):
            if args == ["launchctl", "list"]:
                pid = next(responses)
                output = f"PID\tStatus\tLabel\n{pid}\t0\t{label}\n"
                return subprocess.CompletedProcess(args, 0, stdout=output)
            return real_run(args, **kwargs)

        with (
            mock.patch.object(cli.sys, "platform", "darwin"),
            mock.patch.object(cli.subprocess, "run", side_effect=run),
        ):
            code, printed = self.sync([app], failing=["scripts/install.sh"])
            self.assertEqual(code, 1)
            self.assertIn("restart was not verified", printed)
            code, printed = self.sync([app])
            self.assertEqual(code, 0)
            self.assertEqual(self.calls[-1], ["scripts/install.sh"])
            self.assertIn("PID changed from 123 to 456", printed)
            code, printed = self.sync([app])
            self.assertEqual(code, 0)
            self.assertNotIn(["scripts/install.sh"], self.calls)
            self.assertNotIn("watch", printed)
            code, printed = self.sync([app], force=True)
            self.assertEqual(code, 0)
            self.assertEqual(self.calls[-1], ["scripts/install.sh"])
            self.assertIn("PID changed from 456 to 789", printed)

    def test_pr_wake_sync_without_launchctl_reports_unverified(self):
        app = next(t for t in cli.AGENT_TOOLS if t.name == "pr-wake")
        app = app._replace(path=self.root / "pr-wake")
        self.init(app.path)
        with mock.patch.object(cli.sys, "platform", "linux"):
            code, printed = self.sync([app])
        self.assertEqual(code, 0)
        self.assertIn("restart was not verified", printed)


if __name__ == "__main__":
    unittest.main()
