import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from bin.lib.dot import cli


class ShellDetectionTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def write(self, name, text="# comment\n"):
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_detect_shell(self):
        for name, text, expected in (
            ("script", "#!/usr/bin/env bash\n", "bash"),
            ("strict", "#!/usr/bin/env -S bash -eu\n", "bash"),
            ("tool", "#!/usr/bin/env python3\n", None),
            ("fish_tool", "#!/usr/bin/env fish\n", None),
            # A template is classified by the file it renders to.
            ("dot_zshrc.tmpl", "# comment\n", "zsh"),
            ("hook.zsh.tmpl", "# comment\n", "zsh"),
            ("install.sh.tmpl", "# comment\n", "bash"),
            ("config.toml.tmpl", "# comment\n", None),
            ("dot_zshenv", "# comment\n", "zsh"),
            ("dot_psqlrc", "# comment\n", None),
        ):
            with self.subTest(name=name):
                self.assertEqual(cli.detect_shell(self.write(name, text)), expected)

    def test_lint_targets_exclude_zsh_and_templates(self):
        bash_script = self.write("check.sh", "#!/usr/bin/env bash\n")
        zsh_script = self.write("hook.zsh", "#!/bin/zsh\n")
        # shfmt -w would rewrite the actions of a bash template.
        bash_template = self.write("install.sh.tmpl", "#!/bin/bash\n{{ end }}\n")

        targets = cli.collect_lintable_shell_targets(
            [bash_script, zsh_script, bash_template]
        )

        self.assertEqual(targets, [bash_script])


class ShellTemplateTest(unittest.TestCase):
    def check_template(self, render, machines=cli.MACHINE_TYPES):
        """Run check_shell_template with a fake chezmoi and a real bash -n.

        `render` maps a machine type to (exit code, rendered bytes). Returns the
        failed checks, the environment of each render, and the names of the
        rendered files that bash was given.
        """
        bash = shutil.which("bash")
        if bash is None:
            self.skipTest("bash is not installed")
        real_run = subprocess.run
        render_envs = {}
        checked = []

        def fake_run(args, **kwargs):
            if args[0] == "/bin/chezmoi":
                machine = Path(args[args.index("--config") + 1]).stem
                render_envs[machine] = kwargs["env"]
                code, output = render(machine)
                return subprocess.CompletedProcess(args, code, output, b"")
            checked.append(Path(args[-1]).name)
            return real_run(args, **kwargs)

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            data_dir = root / cli.CHEZMOI_TEST_DATA_DIR
            data_dir.mkdir(parents=True)
            for machine in machines:
                (data_dir / f"{machine}.toml").write_text(
                    f'[data]\ntype = "{machine}"\n', encoding="utf-8"
                )
            template = root / "dot_zshrc.tmpl"
            template.write_text('{{ if eq .type "work" }}\n', encoding="utf-8")
            with (
                mock.patch("shutil.which", return_value="/bin/chezmoi"),
                mock.patch("subprocess.run", side_effect=fake_run),
                mock.patch("sys.stderr"),
            ):
                failures = cli.check_shell_template(root, template, bash)

            for env in render_envs.values():
                home = Path(env["HOME"])
                self.assertNotIn(root, home.parents)
                self.assertFalse(home.exists(), f"{home} was left behind")
        return failures, render_envs, checked

    def test_renders_each_machine_type_in_a_throwaway_home(self):
        failures, render_envs, checked = self.check_template(
            lambda machine: (0, b"# caf\xe9\necho ok\n")
        )

        self.assertEqual(failures, [])
        self.assertEqual(set(render_envs), set(cli.MACHINE_TYPES))
        for env in render_envs.values():
            self.assertEqual(set(env), {"PATH", "HOME"})
        self.assertCountEqual(
            checked, [f"dot_zshrc.{machine}" for machine in cli.MACHINE_TYPES]
        )

    def test_reports_each_failing_machine_type(self):
        for name, render, machines, failures, checked in (
            (
                "crlf line endings",
                lambda machine: (0, b"if true; then\r\n  echo hi\r\nfi\r\n"),
                cli.MACHINE_TYPES,
                [f"dot_zshrc.tmpl for {m}" for m in cli.MACHINE_TYPES],
                [f"dot_zshrc.{m}" for m in cli.MACHINE_TYPES],
            ),
            (
                "failed render skips the syntax check",
                lambda machine: (1, b"") if machine == "work" else (0, b"echo ok\n"),
                cli.MACHINE_TYPES,
                ["dot_zshrc.tmpl for work"],
                ["dot_zshrc.personal"],
            ),
            (
                "missing test data",
                lambda machine: (0, b"echo ok\n"),
                ("personal",),
                ["dot_zshrc.tmpl for work"],
                ["dot_zshrc.personal"],
            ),
        ):
            with self.subTest(name):
                actual, _, actual_checked = self.check_template(render, machines)
                self.assertCountEqual(actual, failures)
                self.assertCountEqual(actual_checked, checked)


class OndemandTestsTest(unittest.TestCase):
    def test_rejects_paths_that_are_not_tests(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "tests/ondemand").mkdir(parents=True)
            (root / "tests/ondemand/helpers.py").write_text("")
            with (
                mock.patch.object(cli.subprocess, "Popen") as popen,
                mock.patch("sys.stderr"),
            ):
                code = cli.run_ondemand_tests(root, ["tests/ondemand/helpers.py"])
            self.assertEqual(code, 1)
            popen.assert_not_called()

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

    def test_leaves_darwin_tests_out_on_linux_unless_named(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "tests/ondemand").mkdir(parents=True)
            (root / "tests/ondemand/test_mac.py").write_text("REQUIRES_DARWIN = True\n")
            (root / "tests/ondemand/test_x.py").write_text("REQUIRES_DARWIN = False\n")
            for platform, paths, expected, notice in (
                ("linux", [], ["tests/ondemand/test_x.py"], True),
                (
                    "darwin",
                    [],
                    ["tests/ondemand/test_mac.py", "tests/ondemand/test_x.py"],
                    False,
                ),
                (
                    "linux",
                    ["tests/ondemand/test_mac.py"],
                    ["tests/ondemand/test_mac.py"],
                    False,
                ),
            ):
                with (
                    self.subTest(platform=platform, paths=paths),
                    mock.patch.object(cli.sys, "platform", platform),
                    mock.patch.object(cli.subprocess, "Popen") as popen,
                    mock.patch("sys.stderr") as stderr,
                    mock.patch("sys.stdout"),
                ):
                    process = popen.return_value.__enter__.return_value
                    process.stderr = ["OK\n"]
                    process.returncode = 0
                    self.assertEqual(cli.run_ondemand_tests(root, paths), 0)
                    self.assertEqual(popen.call_args.args[0][4:], expected)
                    written = "".join(
                        call.args[0] for call in stderr.write.call_args_list
                    )
                    self.assertEqual("test_mac.py" in written, notice)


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

    def target(self, name, setup=(("install",),), repo=None, follows_commit=False):
        return cli.SyncTarget(
            name=name,
            path=self.root / name,
            repo=repo,
            setup=setup,
            moved_notice=f"reopen {name}",
            setup_follows_commit=follows_commit,
        )

    def sync(self, targets, failing=None, pull_moves=False, force=False):
        self.calls = []

        def run_command(args, cwd):
            self.calls.append(args)
            if args[:2] == ["ghq", "get"]:
                self.init(self.root / args[2])
            if args[:2] == ["git", "pull"] and pull_moves:
                self.commit(cwd)
            return subprocess.CompletedProcess(args, 1 if args == failing else 0)

        with (
            mock.patch.object(cli, "run_command", run_command),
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

    def test_stops_at_the_first_failing_step(self):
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
        self.assertEqual(self.calls, [["git", "pull", "--ff-only"], ["build"]])
        self.assertRegex(printed, r"^first: \w+ \(unchanged\), failed\n$")

    def test_shows_the_notice_of_a_moved_checkout_when_its_setup_fails(self):
        self.init(self.root / "app")
        code, printed = self.sync(
            [self.target("app")], failing=["install"], pull_moves=True
        )
        self.assertEqual(code, 1)
        self.assertRegex(printed, r"^app: \w+ -> \w+, failed\nreopen app\n$")

    def test_clones_a_missing_checkout(self):
        app = self.target("app", repo="app", follows_commit=True)
        code, printed = self.sync([app])
        self.assertEqual(code, 0)
        self.assertEqual(
            self.calls,
            [["ghq", "get", "app"], ["git", "pull", "--ff-only"], ["install"]],
        )
        self.assertRegex(printed, r"^app: \w+ \(cloned\)\nreopen app\n$")
        self.assertEqual(self.setup_runs(app), (0, []))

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

    def test_sets_up_again_when_forced_or_when_the_steps_change(self):
        self.init(self.root / "app")
        app = self.target("app", follows_commit=True)
        self.setup_runs(app)
        self.assertEqual(self.setup_runs(app, force=True), (0, [["install"]]))
        relinked = self.target("app", setup=(("link",),), follows_commit=True)
        self.assertEqual(self.setup_runs(relinked), (0, [["link"]]))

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
