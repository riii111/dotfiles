import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

SELECTOR_PATH = Path(__file__).with_name("selection.py")
spec = importlib.util.spec_from_file_location("ci_selector", SELECTOR_PATH)
selector = importlib.util.module_from_spec(spec)
spec.loader.exec_module(selector)

ACTIVATION = "tests/ondemand/test_affected_activation.py"
INTEGRATION = "tests/ondemand/test_affected_integration.py"


class SelectionTests(unittest.TestCase):
    def test_aggregate_requires_selected_jobs_to_succeed(self):
        workflow = SELECTOR_PATH.parents[2] / ".github/workflows/main-verify.yml"
        script = workflow.read_text().split(
            '          [ "$SELECT_RESULT" = success ]\n', 1
        )[1]
        script = '[ "$SELECT_RESULT" = success ]\n' + "\n".join(
            line.removeprefix("          ") for line in script.splitlines()
        )
        base = {
            "SELECT_RESULT": "success",
            "LINUX_RESULT": "success",
            "DARWIN_RESULT": "success",
            "NIX": "true",
            "DOT_TOOLS": "true",
            "REPO": "true",
            "ONDEMAND": "",
            "DARWIN": "true",
        }
        for darwin, result, succeeds in (
            ("true", "success", True),
            ("true", "failure", False),
            ("true", "skipped", False),
            ("false", "skipped", True),
            ("false", "failure", False),
            ("", "skipped", False),
        ):
            with self.subTest(darwin=darwin, result=result):
                env = {**os.environ, **base, "DARWIN": darwin, "DARWIN_RESULT": result}
                actual = subprocess.run(
                    ["bash", "-e", "-c", script], env=env, capture_output=True
                )
                self.assertEqual(actual.returncode == 0, succeeds)

    def test_darwin_selection_preserves_linux_checks(self):
        safe = [
            "scripts/cloud-setup.sh",
            "dot_zshrc.tmpl",
            "private_dot_config/wezterm/wezterm.lua",
        ]
        self.assertTrue(all(Path(path).is_file() for path in selector.DARWIN_UNRELATED))
        self.assertFalse(selector.DARWIN_UNRELATED & selector.SKILL_TEST_INPUTS)
        self.assertEqual(selector.select(safe), selector.full())
        self.assertFalse(selector.needs_darwin(safe))
        for path in (
            "flake.lock",
            "darwin/hosts/personal.nix",
            "dot-tools/package.nix",
            ACTIVATION,
            "scripts/ci/selection.py",
        ):
            with self.subTest(path=path):
                self.assertTrue(selector.needs_darwin(safe + [path]))
        self.assertFalse(selector.needs_darwin(["README.md"]))
        self.assertTrue(selector.needs_darwin(["deleted.md"]))

    def test_missing_fast_path_tests_keep_darwin_fallback(self):
        with patch.object(selector, "CLOUD_TESTS", ("missing-test.py",)):
            self.assertTrue(selector.needs_darwin(["scripts/cloud-setup/local-only-skills.list"]))

    def test_path_categories_and_ondemand_targets(self):
        cases = [
            (["README.md"], set()),
            (
                ["scripts/ai-docs/package.json", "scripts/ai-docs/package-lock.json"],
                set(),
            ),
            (["scripts/ai-docs/package-lock.json", "flake.lock"], selector.full()),
            (["scripts/ai-docs/new-input.json"], selector.full()),
            # No on-demand test reads Markdown, even under a directory it exercises.
            (["darwin/README.md"], set()),
            (["dot_codex/skills/example/SKILL.md"], {"cloud"}),
            (
                [
                    "dot_codex/skills/test-value-audit/scripts/trial.py",
                    "tests/test_cloud_setup.py",
                ],
                {"cloud", "skill_tests"},
            ),
            (
                ["scripts/cloud-setup/local-only-skills.list", "bin/executable_dotctl"],
                {"cloud", "skill_tests", "repo"},
            ),
            (["dot_codex/skills/test-value-audit/scripts/unknown.py"], selector.full()),
            # Unclassified paths select what --full does, on-demand tests included.
            (["nix/moonbit.nix"], selector.full()),
            (["new-unclassified-file"], selector.full()),
            (
                ["dot-tools/cmd/agent_hooks/permission/policy.mbt"],
                {"dot_tools", "repo", "hooks"},
            ),
            # The CLI profile and the Darwin configurations consume the package recipe.
            (["dot-tools/package.nix"], selector.full()),
            (["scripts/build-open-apps.sh"], {"repo"}),
            (["dot_codex/skills/task-dispatch/references/unknown.py"], selector.full()),
            # Narrow categories must still pull in the integration tests they affect.
            (["darwin/hosts/personal.nix"], {"nix", "repo", "hooks", ACTIVATION}),
            (["bin/lib/dot/cli.py"], {"repo", INTEGRATION}),
            (["flake.lock"], selector.full()),
            # An on-demand test change runs that test and the repo checks that lint it.
            ([INTEGRATION], {INTEGRATION, "repo"}),
            (["tests/ondemand/test_new.py"], {"tests/ondemand/test_new.py", "repo"}),
            (["tests/ondemand/fixture.json"], selector.full()),
            # A helper is no test, and the tests importing it are unknown.
            (["tests/ondemand/helpers.py"], selector.all_ondemand() | {"repo"}),
        ]
        for paths, expected in cases:
            with self.subTest(paths=paths):
                self.assertEqual(selector.select(paths), expected)

    def test_every_ondemand_target_changes_the_selection(self):
        # A target that would select its test anyway is dead weight, so each must matter.
        for name, targets in selector.ONDEMAND.items():
            for target in targets:
                path = target + "x" if target.endswith("/") else target
                with self.subTest(name=name, target=target):
                    test = selector.ONDEMAND_DIR + name
                    self.assertIn(test, selector.select([path]))
                    original = selector.ONDEMAND
                    selector.ONDEMAND = {**original, name: ()}
                    try:
                        self.assertNotIn(test, selector.select([path]))
                    finally:
                        selector.ONDEMAND = original

    def test_darwin_only_ondemand_tests_are_listed_separately(self):
        selected = {ACTIVATION, INTEGRATION, "tests/ondemand/test_new.py"}
        self.assertEqual(
            selector.ondemand_lists(selected),
            (
                [INTEGRATION, "tests/ondemand/test_new.py"],
                [ACTIVATION],
            ),
        )

    def test_diff_against_base_and_push_before(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)

            def git(*args):
                return subprocess.run(
                    ["git", *args], cwd=repo, check=True, capture_output=True, text=True
                ).stdout.strip()

            def run(*args):
                return subprocess.run(
                    [sys.executable, str(SELECTOR_PATH), *args],
                    cwd=repo,
                    capture_output=True,
                    text=True,
                )

            git("init", "-q")
            git("config", "user.name", "Test")
            git("config", "user.email", "test@example.com")
            (repo / "unknown").write_text("contents\n")
            git("add", ".")
            git("commit", "-qm", "base")
            base = git("rev-parse", "HEAD")
            # The old side of a rename still selects its checks.
            git("mv", "unknown", "renamed.md")
            git("commit", "-qm", "rename")
            self.assertIn("repo=true", run("--base", base).stdout.splitlines())
            self.assertIn("darwin=true", run("--base", base).stdout.splitlines())
            self.assertNotEqual(run("--base", "bad-base").returncode, 0)

            before = git("rev-parse", "HEAD")
            (repo / "renamed.md").write_text("docs\n")
            git("commit", "-qam", "docs only")
            self.assertIn("repo=false", run("--before", before).stdout.splitlines())
            self.assertIn("darwin=false", run("--before", before).stdout.splitlines())
            # Removing a named fast-path test uses full discovery on the new tree.
            for name in (*selector.CLOUD_TESTS, *selector.SKILL_TESTS):
                test = repo / name
                test.parent.mkdir(exist_ok=True)
                test.touch()
            git("add", "tests")
            git("commit", "-qm", "skill tests")
            before_delete = git("rev-parse", "HEAD")
            git("rm", selector.SKILL_TESTS[0])
            git("commit", "-qm", "remove skill test")
            lines = run("--before", before_delete).stdout.splitlines()
            self.assertIn("repo=true", lines)
            self.assertIn("nix=true", lines)
            # A new branch or a force push has no usable before, so check everything.
            for before in ("", "0" * 40, "1" * 40):
                with self.subTest(before=before):
                    lines = run("--before", before).stdout.splitlines()
                    self.assertIn("repo=true", lines)
                    self.assertIn("darwin=true", lines)
                    # Only on-demand tests present in the checkout are listed.
                    self.assertIn("ondemand=", lines)
                    self.assertIn("ondemand_darwin=", lines)


if __name__ == "__main__":
    unittest.main()
