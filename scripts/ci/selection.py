#!/usr/bin/env python3
"""Select Main Verify work from a complete, NUL-delimited git diff."""

import argparse
import re
import subprocess
from pathlib import Path

# Only explicitly understood inputs get narrower checks. All other paths run all
# checks and on-demand tests, as --full does, including deleted paths and both
# sides of renames (--no-renames).
REPO_ONLY = {
    "bin/executable_dotctl",
    "bin/lib/dot/cli.py",
    "tests/test_dot.py",
    "scripts/build-open-apps.sh",
    "scripts/setup-default-apps.sh",
}
# These existing files are not inputs to Darwin builds or Darwin-only tests.
# Linux selection remains independent and continues to cover their effects.
DARWIN_UNRELATED = {
    "scripts/cloud-setup.sh",
    "scripts/codex-cloud-setup.sh",
    "scripts/cloud-setup/claude-settings.py",
    "scripts/cloud-setup/codex-auth.sh",
    "scripts/cloud-setup/codex-settings.py",
    "scripts/cloud-setup/crew-moon.sh",
    "scripts/cloud-setup/crew.sh",
    "scripts/cloud-setup/refresh.sh",
    "scripts/install-agent-hooks.sh",
    "bin/executable_pr-confirm",
    "dot_codex/skills/task-discovery/scripts/ledger.py",
    "private_dot_config/private_harnexus/pr-watch.json.tmpl",
    "dot_zprofile",
    "dot_zshenv",
    "dot_zshrc.tmpl",
    "run_after_git-prune-gone-links.sh",
    "run_after_install-agents-retro.sh",
    "run_after_zz-notify-affected.sh.tmpl",
    "run_onchange_after_install-gh-extensions.sh",
    "run_onchange_after_install-pi.sh",
    "private_dot_config/cmux/private_settings.json",
    "private_dot_config/kitty/tab_bar.py",
    "private_dot_config/wezterm/wezterm.lua",
    "tests/test_agent_hooks_registration.py",
    "tests/test_git_guard_pr_push.py",
    "tests/test_moonbit_async.py",
    "tests/test_pr_confirm.py",
    "tests/test_shell_environment.py",
    "tests/test_task_discovery.py",
    "tests/test_task_issue_url.py",
    "tests/test_task_issue_validate.py",
    "tests/test_tool_install_scripts.py",
}
# These inputs are exercised by the select job's skill and cloud setup tests.
# Keep new scripts on the full path until their consumers are known.
CLOUD_TESTS = ("tests/test_cloud_setup.py", "tests/test_reply_reminder_rules.py")
SKILL_TESTS = (
    "tests/test_test_value_audit.py",
    "tests/test_test_value_audit_bun.py",
    "tests/test_test_value_audit_gradle.py",
)
SKILL_TEST_INPUTS = {
    "dot_codex/skills/task-shaping/LICENSE.pstack",
    "dot_codex/skills/test-value-audit/scripts/bun_runner.py",
    "dot_codex/skills/test-value-audit/scripts/cargo_runner.py",
    "dot_codex/skills/test-value-audit/scripts/gradle-audit.init.gradle",
    "dot_codex/skills/test-value-audit/scripts/gradle_runner.py",
    "dot_codex/skills/test-value-audit/scripts/trial.py",
    "scripts/cloud-setup/local-only-skills.list",
    *CLOUD_TESTS,
    *SKILL_TESTS,
}
ALL = {"nix", "dot_tools", "repo", "hooks"}
ONDEMAND_DIR = "tests/ondemand/"
# `dotctl test` skips these slow integration tests, so each runs only when its
# own file or a path it exercises changes. Entries ending in "/" are prefixes.
# A path that already runs everything (see select) needs no entry, so only paths
# the narrow categories cover are listed; test_select keeps the table to those.
ONDEMAND = {
    "test_affected_activation.py": ("darwin/",),
    "test_affected_integration.py": ("bin/lib/dot/cli.py",),
    "test_shell_widget.py": (),
    "test_terminal_queries.py": (),
}
# The tests mark themselves, so a new macOS-only test needs no entry here.
REQUIRES_DARWIN = re.compile(r"^REQUIRES_DARWIN = True$", re.M)
DARWIN_ONDEMAND = {
    test.name
    for test in (Path(__file__).resolve().parents[2] / ONDEMAND_DIR).glob("test_*.py")
    if REQUIRES_DARWIN.search(test.read_text())
}
# A push event carries this "before" for a new branch.
NULL_SHA = re.compile(r"0{40}")


def matches(path: str, targets: tuple[str, ...]) -> bool:
    return any(
        path.startswith(target) if target.endswith("/") else path == target
        for target in targets
    )


def select(paths: list[str]) -> set[str]:
    selected: set[str] = set()
    for path in paths:
        # The always-on ai-docs job installs and tests these npm dependencies.
        if path in {
            "scripts/ai-docs/package.json",
            "scripts/ai-docs/package-lock.json",
        }:
            continue
        if path in SKILL_TEST_INPUTS:
            selected.update({"skill_tests", "cloud"})
            continue
        if path.endswith(".md"):
            # Cloud setup and the reply reminder consume these Markdown files, not just people.
            # No on-demand target is Markdown, so a README beside one selects nothing.
            if path.startswith((".chezmoitemplates/", "dot_codex/skills/")):
                selected.add("cloud")
            continue  # ai-docs always runs.
        for name, targets in ONDEMAND.items():
            if matches(path, targets):
                selected.add(ONDEMAND_DIR + name)
        if path.startswith(ONDEMAND_DIR) and path.endswith(".py"):
            # The repo checks lint these, and dotctl test skips running them.
            selected.add("repo")
            if Path(path).name.startswith("test_"):
                selected.add(path)
            else:
                # Any on-demand test may import a helper.
                selected.update(all_ondemand())
            continue
        if path in REPO_ONLY:
            selected.add("repo")
        # The CLI profile and both Darwin configurations consume the package recipe.
        elif path.startswith("dot-tools/") and path != "dot-tools/package.nix":
            selected.update({"dot_tools", "repo", "hooks"})
        elif path.startswith("darwin/"):
            selected.update({"nix", "repo", "hooks"})
        else:
            # Unknown effects may reach any on-demand target too.
            selected.update(full())
    # After a test is removed or renamed, discover the suite from the checkout.
    if "cloud" in selected and not all(Path(name).is_file() for name in CLOUD_TESTS):
        selected.update(full())
    if "skill_tests" in selected and not all(
        Path(name).is_file() for name in SKILL_TESTS
    ):
        selected.update(full())
    return selected


def all_ondemand() -> set[str]:
    return {ONDEMAND_DIR + name for name in ONDEMAND}


def full() -> set[str]:
    return ALL | all_ondemand()


def ondemand_lists(selected: set[str]) -> tuple[list[str], list[str]]:
    """Split the selected on-demand tests into Linux and macOS runs."""
    tests = sorted(name for name in selected if name.startswith(ONDEMAND_DIR))
    darwin = [name for name in tests if Path(name).name in DARWIN_ONDEMAND]
    return [name for name in tests if name not in darwin], darwin


def needs_darwin(paths: list[str]) -> bool:
    for path in paths:
        # Deleted paths, including the old side of a rename, have unknown consumers.
        if not Path(path).is_file():
            return True
        if path in DARWIN_UNRELATED:
            continue
        selected = select([path])
        if selected & {"nix", "dot_tools"} or ondemand_lists(selected)[1]:
            return True
    return False


def is_commit(revision: str) -> bool:
    return (
        subprocess.run(
            ["git", "cat-file", "-e", f"{revision}^{{commit}}"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode
        == 0
    )


def changed_paths(base: str) -> list[str]:
    diff = subprocess.run(
        ["git", "diff", "--no-renames", "--name-only", "-z", base, "HEAD", "--"],
        check=True,
        stdout=subprocess.PIPE,
    ).stdout
    return [
        path.decode("utf-8", errors="surrogateescape")
        for path in diff.split(b"\0")
        if path
    ]


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--base", help="pull request base; a bad base fails")
    # A new branch has no before, and a force push can leave it unreachable.
    group.add_argument("--before", help="push before; falls back to --full")
    group.add_argument("--full", action="store_true")
    args = parser.parse_args()
    if args.full or (
        args.before is not None
        and (
            not args.before
            or NULL_SHA.fullmatch(args.before)
            or not is_commit(args.before)
        )
    ):
        selected = full()
        darwin_required = True
    else:
        paths = changed_paths(args.base or args.before)
        selected = (
            select(paths) if all(Path(path).is_file() for path in paths) else full()
        )
        darwin_required = needs_darwin(paths)
    for name in sorted(ALL | {"cloud", "skill_tests"}):
        print(f"{name}={str(name in selected).lower()}")
    print(f"darwin={str(darwin_required).lower()}")
    # A deleted on-demand test has nothing left to run.
    linux, darwin = ondemand_lists(
        {
            name
            for name in selected
            if not name.startswith(ONDEMAND_DIR) or Path(name).is_file()
        }
    )
    print("ondemand=" + " ".join(linux))
    print("ondemand_darwin=" + " ".join(darwin))


if __name__ == "__main__":
    main()
