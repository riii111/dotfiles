from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple


LINTABLE_SHELLS = frozenset({"bash", "sh"})
# chezmoi source names of the zsh startup files. They have neither a shebang nor an
# extension, and may carry attribute prefixes such as private_.
ZSH_STARTUP_FILES = (
    "dot_zshenv",
    "dot_zprofile",
    "dot_zshrc",
    "dot_zlogin",
    "dot_zlogout",
)
# The machine types of .chezmoi.toml.tmpl. Shell templates are rendered for each of
# them with the static data in tests/chezmoi/<machine type>.toml.
MACHINE_TYPES = ("personal", "work")
CHEZMOI_TEST_DATA_DIR = Path("tests") / "chezmoi"
# Keep in sync with NIX_DOTFILES_PROFILE in dot_zshrc.tmpl.
NIX_DOTFILES_PROFILE = Path.home() / ".nix-profile"
NIX_DOTFILES_PROFILE_ELEMENT = "cli"
NIX_DOTFILES_INSTALLABLE = ".#cli"


class WorkTool(NamedTuple):
    repo: str
    path: Path


WORK_TOOL_REPOS = {
    "prod-errors": WorkTool(
        repo="git@github.com:riii111/prod-errors.git",
        path=Path.home() / "ghq" / "github.com" / "riii111" / "prod-errors",
    ),
}


class SyncTarget(NamedTuple):
    name: str
    path: Path
    repo: str | None
    setup: tuple[tuple[str, ...], ...]
    moved_notice: str | None = None
    setup_follows_commit: bool = False


# The harnexus checkouts pin their toolchains in .envrc, so installs run through direnv.
# nix develop would leave the Bun the harnexus command runs on open to garbage collection.
# The same checkout's install script runs next, so allowing its .envrc adds no trust.
AGENT_TOOLS = (
    SyncTarget(
        name="harnexus",
        path=Path.home() / "ghq" / "github.com" / "riii111" / "harnexus",
        repo="git@github.com:riii111/harnexus.git",
        setup=(
            ("direnv", "allow", "."),
            ("direnv", "exec", ".", "bun", "install", "--frozen-lockfile"),
            ("direnv", "exec", ".", "bun", "run", "install:cli"),
        ),
        moved_notice="Quit the ChatGPT app and reopen it with `harnexus open-app`.",
        setup_follows_commit=True,
    ),
    SyncTarget(
        name="harnexus-crew",
        path=Path.home() / "ghq" / "github.com" / "riii111" / "harnexus-crew",
        repo="git@github.com:riii111/harnexus-crew.git",
        setup=(
            ("direnv", "allow", "."),
            ("direnv", "exec", ".", "scripts/install.sh"),
            *(
                (
                    sys.executable,
                    "scripts/link-autonomy-skills.py",
                    str(Path.home() / host / "skills"),
                )
                for host in (".codex", ".claude")
            ),
        ),
        setup_follows_commit=True,
    ),
    SyncTarget(
        name="pr-wake",
        path=Path.home() / "ghq" / "github.com" / "riii111" / "pr-wake",
        repo="git@github.com:riii111/pr-wake.git",
        setup=(("scripts/install.sh",),),
        setup_follows_commit=True,
    ),
    SyncTarget(
        name="harnexus-desk",
        path=Path.home() / "ghq" / "github.com" / "riii111" / "harnexus-desk",
        repo="git@github.com:riii111/harnexus-desk.git",
        setup=(("python3", "scripts/install.py"),),
        setup_follows_commit=True,
    ),
)


def run_capture(*args: str, cwd: Path | None = None) -> str:
    return subprocess.run(
        list(args),
        check=True,
        cwd=cwd,
        text=True,
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ).stdout.strip()


def resolve_repo_root() -> Path:
    try:
        return Path(run_capture("git", "rev-parse", "--show-toplevel")).resolve()
    except subprocess.CalledProcessError:
        pass

    chezmoi = shutil.which("chezmoi")
    if chezmoi:
        try:
            return Path(run_capture(chezmoi, "source-path")).resolve()
        except subprocess.CalledProcessError:
            pass

    raise RuntimeError("repository root could not be resolved")


def git_tracked_files(repo_root: Path) -> list[Path]:
    output = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=repo_root,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ).stdout.decode()
    return [repo_root / entry for entry in output.split("\0") if entry]


def git_staged_files(repo_root: Path) -> list[Path]:
    output = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR"],
        cwd=repo_root,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ).stdout.decode()
    return [repo_root / entry for entry in output.split("\0") if entry]


def read_first_line(path: Path) -> str:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return handle.readline().strip()
    except (OSError, UnicodeDecodeError):
        return ""


def detect_shebang_shell(first_line: str) -> str | None:
    if not first_line.startswith("#!"):
        return None

    try:
        tokens = shlex.split(first_line[2:].strip())
    except ValueError:
        return None

    if not tokens:
        return None

    command = Path(tokens[0]).name
    if command == "env":
        command = ""
        for token in tokens[1:]:
            if token.startswith("-"):
                continue
            command = Path(token).name
            break

    if command.startswith("python"):
        return None
    if command in {"zsh", "bash", "sh"}:
        return command
    return None


def detect_shell(path: Path) -> str | None:
    # A chezmoi template is classified by the file it renders to.
    name = path.name.removesuffix(".tmpl")
    suffix = Path(name).suffix
    # `.zsh` files in this repo are intentionally treated as zsh scripts
    # even if the shebang is omitted or differs.
    if suffix == ".zsh" or name.endswith(ZSH_STARTUP_FILES):
        return "zsh"

    shell = detect_shebang_shell(read_first_line(path))
    if shell is not None:
        return shell
    if suffix == ".sh":
        return "bash"
    return None


def collect_detected_shell_targets(paths: list[Path]) -> list[tuple[Path, str]]:
    targets: list[tuple[Path, str]] = []
    for path in paths:
        # Templates are not shell syntax until chezmoi renders them, and shfmt -w
        # would rewrite their actions. See collect_shell_template_targets.
        if path.suffix == ".tmpl" or not path.is_file():
            continue
        shell = detect_shell(path)
        if shell is not None:
            targets.append((path, shell))
    return targets


def collect_shell_template_targets(paths: list[Path]) -> list[tuple[Path, str]]:
    targets: list[tuple[Path, str]] = []
    for path in paths:
        if path.suffix != ".tmpl" or not path.is_file():
            continue
        shell = detect_shell(path)
        if shell is not None:
            targets.append((path, shell))
    return targets


def collect_shell_targets(repo_root: Path) -> list[tuple[Path, str]]:
    paths = git_tracked_files(repo_root)
    return collect_detected_shell_targets(paths) + collect_shell_template_targets(paths)


def collect_lintable_shell_targets(paths: list[Path]) -> list[Path]:
    return [
        path
        for path, shell in collect_detected_shell_targets(paths)
        if shell in LINTABLE_SHELLS
    ]


def run_lint_shell_targets(
    repo_root: Path,
    targets: list[Path],
) -> int:
    if not targets:
        return 0

    shfmt = shutil.which("shfmt")
    shellcheck = shutil.which("shellcheck")
    if shfmt is None and shellcheck is None:
        print("Skipping shell lint: shfmt and shellcheck are not installed")
        return 0

    target_args = [str(path.relative_to(repo_root)) for path in targets]
    if shfmt:
        result = run_command([shfmt, "-w", *target_args], repo_root)
        if result.returncode != 0:
            print_process_failure("shfmt", result)
            return 1
    else:
        print("Skipping shfmt: not installed")

    if shellcheck:
        result = run_command([shellcheck, *target_args], repo_root)
        if result.returncode != 0:
            print_process_failure("shellcheck", result)
            return 1
    else:
        print("Skipping shellcheck: not installed")

    return 0


def run_command(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    print("$", shlex.join(args))
    return subprocess.run(args, cwd=cwd, check=False, text=True)


def print_process_failure(
    label: str,
    result: subprocess.CompletedProcess[str] | subprocess.CompletedProcess[bytes],
) -> None:
    print(f"{label}: failed (exit {result.returncode})", file=sys.stderr)
    for output in (result.stderr, result.stdout):
        if isinstance(output, bytes):
            output = output.decode("utf-8", errors="replace")
        if output:
            print(output.rstrip(), file=sys.stderr)


def check_shell_syntax(shell_path: str, script: Path, label: str, cwd: Path) -> bool:
    result = subprocess.run(
        [shell_path, "-n", str(script)],
        cwd=cwd,
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        # The shell echoes the offending line, which need not be valid UTF-8.
        errors="replace",
    )
    if result.returncode != 0:
        print_process_failure(f"shell syntax ({label})", result)
    return result.returncode == 0


def render_chezmoi_template(
    chezmoi: str,
    repo_root: Path,
    template: Path,
    data_file: Path,
    scratch: Path,
) -> subprocess.CompletedProcess[bytes]:
    # Only PATH and a throwaway HOME reach chezmoi, and its state goes to scratch
    # rather than next to the config file in the repo. That keeps the render from
    # reading or writing the machine's own chezmoi config, source and state.
    # The output stays raw bytes: text mode would turn CRLF into LF, hiding what
    # a shell rejects, and fail on bytes that are not UTF-8.
    return subprocess.run(
        [
            chezmoi,
            "--config",
            str(data_file),
            "--source",
            str(repo_root),
            "--persistent-state",
            str(scratch / "chezmoistate.boltdb"),
            "execute-template",
            "--file",
            str(template),
        ],
        cwd=repo_root,
        env={"PATH": os.environ.get("PATH", os.defpath), "HOME": str(scratch)},
        check=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def check_shell_template(repo_root: Path, template: Path, shell_path: str) -> list[str]:
    """Render a shell template for each machine type and syntax-check the result.

    Returns the failed checks, each named "<template> for <machine type>".
    """
    name = str(template.relative_to(repo_root))
    chezmoi = shutil.which("chezmoi")
    if chezmoi is None:
        print(
            f"shell syntax ({name}): chezmoi not found "
            "(run inside nix develop or install chezmoi)",
            file=sys.stderr,
        )
        return [name]

    failures: list[str] = []
    for machine in MACHINE_TYPES:
        label = f"{name} for {machine}"
        data_name = CHEZMOI_TEST_DATA_DIR / f"{machine}.toml"
        data_file = repo_root / data_name
        if not data_file.is_file():
            # chezmoi ignores a missing --config, and the render would then fail on
            # the first data key with a message that hides the real cause.
            print(f"template render ({label}): {data_name} not found", file=sys.stderr)
            failures.append(label)
            continue

        with tempfile.TemporaryDirectory() as scratch_dir:
            scratch = Path(scratch_dir)
            rendered = render_chezmoi_template(
                chezmoi, repo_root, template, data_file, scratch
            )
            if rendered.returncode != 0:
                print_process_failure(f"template render ({label})", rendered)
                failures.append(label)
                continue

            script = scratch / f"{template.name.removesuffix('.tmpl')}.{machine}"
            script.write_bytes(rendered.stdout)
            if not check_shell_syntax(shell_path, script, label, repo_root):
                failures.append(label)
                # The shell numbers the lines of the render, not of the template.
                print(
                    "line numbers refer to the rendered text: chezmoi "
                    f"--config {data_name} --source . execute-template "
                    f"--file {shlex.quote(name)}",
                    file=sys.stderr,
                )
    return failures


def requires_darwin(test: Path) -> bool:
    """The marker scripts/ci/selection.py also reads to run the test on macOS."""
    return re.search(r"^REQUIRES_DARWIN = True$", test.read_text(), re.M) is not None


def run_ondemand_tests(repo_root: Path, paths: list[str]) -> int:
    ondemand = repo_root / "tests/ondemand"
    if paths:
        tests = []
        for path in paths:
            test = (repo_root / path).resolve()
            # unittest finds no tests in a helper and exits 5.
            if (
                test.parent != ondemand
                or not test.is_file()
                or not test.name.startswith("test_")
                or test.suffix != ".py"
            ):
                print(f"Not an on-demand test: {path}", file=sys.stderr)
                return 1
            tests.append(test)
    else:
        tests = sorted(ondemand.glob("test_*.py"))
        if sys.platform != "darwin":
            # They skip off macOS, and a skip fails the run; one named explicitly still runs and fails.
            left_out = [test for test in tests if requires_darwin(test)]
            if left_out:
                names = ", ".join(test.name for test in left_out)
                print(f"Left out macOS-only on-demand tests: {names}", file=sys.stderr)
            tests = [test for test in tests if test not in left_out]
    if not tests:
        # Bare unittest would discover from the repo root and exit 5 with "NO TESTS RAN".
        print("No on-demand tests to run")
        return 0
    args = ["python3", "-m", "unittest", "-v"]
    args += [str(test.relative_to(repo_root)) for test in tests]
    print("$", shlex.join(args), flush=True)
    # Streamed so a hanging test shows where it hangs; the copy is checked for skips.
    lines: list[str] = []
    with subprocess.Popen(
        args, cwd=repo_root, text=True, stderr=subprocess.PIPE
    ) as process:
        for line in process.stderr:
            print(line, end="", file=sys.stderr, flush=True)
            lines.append(line)
    if process.returncode != 0:
        return 1
    # Requested tests that skip for a missing tool or input would otherwise pass silently.
    if re.search(r"^OK \(.*skipped=", "".join(lines), re.M):
        print("On-demand tests were skipped", file=sys.stderr)
        return 1
    return 0


def command_test(args: argparse.Namespace) -> int:
    repo_root = resolve_repo_root()
    if args.ondemand is not None:
        return run_ondemand_tests(repo_root, args.ondemand)
    failures = 0

    ruff = shutil.which("ruff")
    if ruff is None:
        failures += 1
        print("ruff check: ruff not found", file=sys.stderr)
    else:
        ruff_result = run_command([ruff, "check", "."], repo_root)
        if ruff_result.returncode != 0:
            failures += 1
            print_process_failure("ruff check", ruff_result)

    test_result = run_command(
        ["python3", "-m", "unittest", "discover", "tests"], repo_root
    )
    if test_result.returncode != 0:
        failures += 1
        print_process_failure("python tests", test_result)

    bash = shutil.which("bash")
    for test_path in sorted((repo_root / "tests").glob("test-*.sh")):
        if args.skip_agent_hooks and test_path.name in {
            "test-codex-permission-hook.sh",
            "test-comment-review-hook.sh",
        }:
            print(f"Skipping agent-hooks integration: {test_path.name}")
            continue
        label = f"shell test ({test_path.relative_to(repo_root)})"
        if bash is None:
            failures += 1
            print(f"{label}: bash not found", file=sys.stderr)
            continue
        test_result = run_command([bash, str(test_path)], repo_root)
        if test_result.returncode != 0:
            failures += 1
            print_process_failure(label, test_result)

    targets = collect_shell_targets(repo_root)
    if not targets:
        print("No shell targets found")
        return 1 if failures else 0

    print(f"Checking {len(targets)} shell targets")
    shell_failures: list[str] = []
    for path, shell in targets:
        name = str(path.relative_to(repo_root))
        shell_path = shutil.which(shell)
        if shell_path is None:
            shell_failures.append(name)
            print(f"shell syntax ({name}): {shell} not found", file=sys.stderr)
            continue

        if path.suffix == ".tmpl":
            shell_failures.extend(check_shell_template(repo_root, path, shell_path))
        elif not check_shell_syntax(shell_path, path, name, repo_root):
            shell_failures.append(name)

    if shell_failures:
        failures += 1
        print(
            "Shell syntax failed: " + ", ".join(shell_failures),
            file=sys.stderr,
        )
    else:
        print("Shell syntax OK")

    return 1 if failures else 0


def command_lint_staged_shell(_: argparse.Namespace) -> int:
    repo_root = resolve_repo_root()
    targets = collect_lintable_shell_targets(git_staged_files(repo_root))
    return run_lint_shell_targets(repo_root, targets)


def command_sync_nix_profile(_: argparse.Namespace) -> int:
    repo_root = resolve_repo_root()
    nix = shutil.which("nix")
    if nix is None:
        raise RuntimeError("nix is not installed")

    NIX_DOTFILES_PROFILE.parent.mkdir(parents=True, exist_ok=True)
    listing = json.loads(
        run_capture(
            nix,
            "profile",
            "list",
            "--profile",
            str(NIX_DOTFILES_PROFILE),
            "--json",
        )
    )

    if NIX_DOTFILES_PROFILE_ELEMENT in listing.get("elements", {}):
        result = run_command(
            [
                nix,
                "profile",
                "upgrade",
                "--profile",
                str(NIX_DOTFILES_PROFILE),
                NIX_DOTFILES_PROFILE_ELEMENT,
            ],
            repo_root,
        )
        if result.returncode != 0:
            print_process_failure("nix profile upgrade", result)
            return 1
    else:
        result = run_command(
            [
                nix,
                "profile",
                "add",
                "--profile",
                str(NIX_DOTFILES_PROFILE),
                NIX_DOTFILES_INSTALLABLE,
            ],
            repo_root,
        )
        if result.returncode != 0:
            print_process_failure("nix profile add", result)
            return 1

    # The root nix-gc daemon only prunes profiles under /nix/var/nix/profiles.
    result = run_command(
        [
            str(Path(nix).with_name("nix-env")),
            "--delete-generations",
            "+3",
            "--profile",
            str(NIX_DOTFILES_PROFILE),
        ],
        repo_root,
    )
    if result.returncode != 0:
        print_process_failure("nix-env --delete-generations", result)
        return 1

    notify_affected_after_apply()
    print(f"Nix CLI profile synced: {NIX_DOTFILES_PROFILE}")
    return 0


def notify_affected_after_apply() -> None:
    hook = Path.home() / "bin/affected-agent"
    if not os.access(hook, os.X_OK):
        return
    try:
        subprocess.run(
            [sys.executable, str(hook), "after-apply"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        pass


def select_work_tools(name: str | None) -> list[tuple[str, WorkTool]]:
    if name is None:
        return list(WORK_TOOL_REPOS.items())
    try:
        return [(name, WORK_TOOL_REPOS[name])]
    except KeyError as exc:
        available = ", ".join(WORK_TOOL_REPOS)
        raise RuntimeError(
            f"unknown work tool: {name} (available: {available})"
        ) from exc


def command_work_tools_install(args: argparse.Namespace) -> int:
    failures = 0
    for name, tool in select_work_tools(args.name):
        if tool.path.exists():
            print(f"{name}: already installed")
            continue

        result = run_command(["ghq", "get", tool.repo], Path.home())
        if result.returncode != 0:
            print_process_failure(f"{name} install", result)
            failures += 1

    return 1 if failures else 0


def apply_work_tool(name: str, tool: WorkTool) -> int:
    path = tool.path
    if not path.exists():
        raise RuntimeError(
            f"{name} is not installed; run `dotctl work-tools install {name}`"
        )

    result = run_command(
        ["chezmoi", "-S", str(path), "apply", "--force", "--no-tty"],
        path,
    )
    if result.returncode != 0:
        print_process_failure(f"{name} apply", result)
        return 1
    return 0


def command_work_tools_apply(args: argparse.Namespace) -> int:
    failures = 0
    for name, tool in select_work_tools(args.name):
        failures += apply_work_tool(name, tool)
    return 1 if failures else 0


def command_work_tools_update(args: argparse.Namespace) -> int:
    failures = 0
    for name, tool in select_work_tools(args.name):
        path = tool.path
        if not path.exists():
            raise RuntimeError(
                f"{name} is not installed; run `dotctl work-tools install {name}`"
            )

        pull = run_command(["git", "pull", "--ff-only"], path)
        if pull.returncode != 0:
            print_process_failure(f"{name} update", pull)
            failures += 1
            continue
        failures += apply_work_tool(name, tool)

    return 1 if failures else 0


def run_sync_command(target: SyncTarget, command: list[str], cwd: Path) -> bool:
    label = f"{target.name}: {shlex.join(command)}"
    capture = target.name != "dotfiles"
    env = None
    if command[:2] == ["git", "pull"]:
        if not capture:
            env = dict(os.environ, DOTCTL_SYNC_DOTFILES="1")
        elif sys.stdout.isatty() and not os.environ.get("NO_COLOR"):
            command = ["git", "-c", "color.diff=always", *command[1:]]
    try:
        result = subprocess.run(
            command,
            cwd=cwd,
            env=env,
            check=False,
            text=True,
            errors="replace",
            capture_output=capture,
        )
    except OSError as exc:
        print(f"{label}: {exc}", file=sys.stderr)
        return False
    output = "\n".join(part.rstrip() for part in (result.stdout, result.stderr) if part)
    if result.returncode:
        print(f"{label}: failed (exit {result.returncode})\n{output}", file=sys.stderr)
        return False
    if output:
        print(f"{label}\n{output}")
    return True


def run_sync_step(target: SyncTarget, step: tuple[str, ...]) -> bool:
    return run_sync_command(target, list(step), target.path)


def set_up(target: SyncTarget) -> bool:
    return all(run_sync_step(target, step) for step in target.setup)


def watch_pid() -> tuple[str, int | None]:
    if sys.platform != "darwin":
        return "unavailable", None
    try:
        result = subprocess.run(
            ["launchctl", "list"], capture_output=True, text=True, timeout=2
        )
    except (OSError, subprocess.TimeoutExpired):
        return "unavailable", None
    if result.returncode != 0:
        return "unavailable", None
    lines = result.stdout.splitlines()
    if not lines or lines[0].split() != ["PID", "Status", "Label"]:
        return "unavailable", None
    for line in lines[1:]:
        fields = line.split()
        if len(fields) == 3 and fields[2] == "io.github.riii111.pr-wake.watch":
            if fields[0] == "-":
                return "stopped", None
            if fields[0].isdigit() and int(fields[0]) > 0:
                return "running", int(fields[0])
            return "unavailable", None
    return "stopped", None


def report_watch_restart(before: tuple[str, int | None], installed: bool) -> None:
    state, pid = before
    if state == "stopped":
        return
    if state == "running" and installed:
        deadline = time.monotonic() + 45
        while True:
            current_state, current_pid = watch_pid()
            if current_state == "running" and current_pid != pid:
                print(f"pr-wake: watch PID changed from {pid} to {current_pid}.")
                return
            remaining = deadline - time.monotonic()
            if current_state == "unavailable" or remaining <= 0:
                break
            time.sleep(min(1, remaining))
    print(
        "pr-wake: watch restart was not verified; if watch was running, "
        "check `pr-wake watch logs` after its next poll."
    )


def set_up_after_pull(target: SyncTarget, force: bool) -> bool:
    if not target.setup_follows_commit:
        return set_up(target)

    record_path, head = run_capture(
        "git", "rev-parse", "--git-path", "dotctl-setup", "HEAD", cwd=target.path
    ).rsplit("\n", 1)
    record = target.path / record_path
    # The steps are part of the record, so editing them here runs the setup again.
    finished = "\n".join([head, *(shlex.join(step) for step in target.setup)])
    if not force and record.is_file() and record.read_text() == finished:
        return True
    # A setup that fails halfway undoes an earlier success, so its record goes first.
    record.unlink(missing_ok=True)
    before = watch_pid() if target.name == "pr-wake" else None
    installed = set_up(target)
    if before is not None:
        report_watch_restart(before, installed)
    if not installed:
        return False
    record.write_text(finished)
    return True


def sync_checkouts(targets: list[SyncTarget], force: bool = False) -> int:
    cloned = {
        target.name for target in targets if target.repo and not target.path.exists()
    }
    with ThreadPoolExecutor(max_workers=max(1, len(targets))) as pool:
        clones = {
            target.name: pool.submit(
                run_sync_command, target, ["ghq", "get", target.repo], Path.home()
            )
            for target in targets
            if target.name in cloned
        }
        clone_results = {name: future.result() for name, future in clones.items()}
    if not all(clone_results.values()):
        for name, succeeded in clone_results.items():
            print(f"{name}: " + ("cloned" if succeeded else "clone failed"))
        return 1

    def checked_head(target: SyncTarget) -> str:
        current = run_capture(
            "git",
            "branch",
            "--format=%(if)%(HEAD)%(then)%(objectname:short) %(refname)%(end)",
            cwd=target.path,
        )
        head, _, ref = current.partition(" ")
        if ref != "refs/heads/main":
            branch = (
                ref.removeprefix("refs/heads/")
                if ref.startswith("refs/heads/")
                else "a detached HEAD"
            )
            raise RuntimeError(f"{target.name} is on {branch}, not main: {target.path}")
        return head

    # Crew validates task.json and updates managed links after chezmoi finishes.
    dotfiles = next((target for target in targets if target.name == "dotfiles"), None)

    def current_head(target: SyncTarget) -> str:
        return run_capture("git", "rev-parse", "--short", "HEAD", cwd=target.path)

    def sync_target(target: SyncTarget, dependency=None) -> bool:
        if not run_sync_step(target, ("git", "pull", "--ff-only")):
            return False
        if dependency is not None and not dependency.result():
            print(
                "harnexus-crew: setup skipped because dotfiles failed", file=sys.stderr
            )
            return False
        try:
            return set_up_after_pull(target, force)
        except (OSError, subprocess.CalledProcessError) as exc:
            detail = (
                exc.stderr if isinstance(exc, subprocess.CalledProcessError) else None
            )
            print(f"{target.name}: setup failed: {exc}", file=sys.stderr)
            if detail:
                print(detail.rstrip(), file=sys.stderr)
            return False

    with ThreadPoolExecutor(max_workers=max(1, len(targets))) as pool:
        # Check every branch before any pull can update a checkout.
        before = {
            t.name: head for t, head in zip(targets, pool.map(checked_head, targets))
        }
        dotfiles_job = pool.submit(sync_target, dotfiles) if dotfiles else None
        jobs = {dotfiles.name: dotfiles_job} if dotfiles else {}
        jobs.update(
            {
                target.name: pool.submit(
                    sync_target,
                    target,
                    dotfiles_job if target.name == "harnexus-crew" else None,
                )
                for target in targets
                if target != dotfiles
            }
        )
        results = {name: job.result() for name, job in jobs.items()}
        heads = list(pool.map(current_head, targets))

    summary = []
    notices = []
    for target, after in zip(targets, heads):
        if target.name in cloned:
            state = f"{after} (cloned)"
        elif before[target.name] == after:
            state = f"{after} (unchanged)"
        else:
            state = f"{before[target.name]} -> {after}"
        summary.append(
            f"{target.name}: {state}" + ("" if results[target.name] else ", failed")
        )
        if target.moved_notice and (
            target.name in cloned or before[target.name] != after
        ):
            notices.append(target.moved_notice)

    print("\n".join(summary + notices))
    return 0 if all(results.values()) else 1


def command_sync_agent_tools(args: argparse.Namespace) -> int:
    dotfiles = SyncTarget(
        name="dotfiles",
        path=Path(run_capture("chezmoi", "source-path")),
        repo=None,
        setup=(("chezmoi", "apply"),),
    )
    return sync_checkouts([dotfiles, *AGENT_TOOLS], force=args.force)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="dotctl")
    subparsers = parser.add_subparsers(dest="command", required=True)

    test_parser = subparsers.add_parser("test", help="run repo verification")
    test_parser.add_argument(
        "--skip-agent-hooks",
        action="store_true",
        help="skip agent-hooks integration scripts (for selective CI only)",
    )
    test_parser.add_argument(
        "--ondemand",
        nargs="*",
        metavar="PATH",
        help="run only the given tests/ondemand files (all when none are given)",
    )
    test_parser.set_defaults(func=command_test)

    lint_staged_shell_parser = subparsers.add_parser(
        "lint-staged-shell",
        help="format and lint staged bash/sh files",
    )
    lint_staged_shell_parser.set_defaults(func=command_lint_staged_shell)

    nix_profile_parser = subparsers.add_parser(
        "sync-nix-profile",
        help="install/update the dotfiles Nix CLI profile",
    )
    nix_profile_parser.set_defaults(func=command_sync_nix_profile)

    work_tools_parser = subparsers.add_parser(
        "work-tools",
        help="install/update private work tool layers",
    )
    work_tools_subparsers = work_tools_parser.add_subparsers(
        dest="work_tools_command",
        required=True,
    )

    work_tools_install_parser = work_tools_subparsers.add_parser(
        "install",
        help="clone private work tool repositories",
    )
    work_tools_install_parser.add_argument("name", nargs="?")
    work_tools_install_parser.set_defaults(func=command_work_tools_install)

    work_tools_apply_parser = work_tools_subparsers.add_parser(
        "apply",
        help="apply private work tool chezmoi layers",
    )
    work_tools_apply_parser.add_argument("name", nargs="?")
    work_tools_apply_parser.set_defaults(func=command_work_tools_apply)

    work_tools_update_parser = work_tools_subparsers.add_parser(
        "update",
        help="pull and apply private work tool repositories",
    )
    work_tools_update_parser.add_argument("name", nargs="?")
    work_tools_update_parser.set_defaults(func=command_work_tools_update)

    sync_agent_tools_parser = subparsers.add_parser(
        "sync-agent-tools",
        help="pull and install dotfiles and agent tools",
    )
    sync_agent_tools_parser.add_argument(
        "--force",
        action="store_true",
        help="set up agent tools even when their commit is already set up",
    )
    sync_agent_tools_parser.set_defaults(func=command_sync_agent_tools)

    return parser


def main(argv: list[str]) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
        return args.func(args)
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as exc:
        print(f"Error: {' '.join(str(part) for part in exc.cmd)}", file=sys.stderr)
        if exc.stderr:
            print(exc.stderr.rstrip(), file=sys.stderr)
        return exc.returncode or 1
