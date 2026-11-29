"""Replay Rust mutations against selected tests in disposable checkouts."""

import argparse
from contextlib import contextmanager, suppress
from functools import cache
import hashlib
import json
import os
import platform
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile


def git(*args, cwd=None, env=None):
    return subprocess.check_output(["git", *args], cwd=cwd, env=env, text=True).strip()


@cache
def checkout_environment():
    local_keys = set(git("rev-parse", "--local-env-vars").splitlines())
    return {k: v for k, v in os.environ.items() if k not in local_keys}


def apply_patch(tree, patch):
    subprocess.run(
        ["git", "apply", "--check", str(patch)],
        cwd=tree,
        env=checkout_environment(),
        check=True,
    )
    subprocess.run(
        ["git", "apply", str(patch)], cwd=tree, env=checkout_environment(), check=True
    )


def verify_manifest(tree, command):
    # Cargo resolves this option in the checkout and stops parsing its flags at --.
    args = iter(command[2:])
    manifest = Path("Cargo.toml")
    for arg in args:
        if arg == "--":
            break
        if arg == "--manifest-path":
            manifest = Path(next(args, ""))
        elif arg.startswith("--manifest-path="):
            manifest = Path(arg.partition("=")[2])
        else:
            continue
        if manifest.is_absolute():
            raise ValueError("use a checkout-relative --manifest-path")
    path = (tree / manifest).resolve()
    if not path.is_relative_to(tree.resolve()) or not path.is_file():
        raise ValueError(
            f"manifest must be a file in the disposable checkout: {manifest}"
        )


def test_run(tree, command, log, timeout):
    verify_manifest(tree, command)
    with log.open("wb") as stream:
        proc = subprocess.Popen(
            command,
            cwd=tree,
            stdout=stream,
            stderr=subprocess.STDOUT,
            env={
                **checkout_environment(),
                "CARGO_TERM_COLOR": "never",
                "RUST_BACKTRACE": "0",
                "INSTA_UPDATE": "no",
                "CARGO_BUILD_BUILD_DIR": str(tree.parent / "target"),
            },
            start_new_session=True,
        )
        try:
            code = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return {"status": "timeout", "log": log.name}
        finally:
            if proc.returncode is None:
                with suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()

    return test_outcome(log.read_text(errors="replace"), code, log.name)


def test_outcome(output, code, log_name):
    summaries = re.findall(
        r"^test result: (?:ok|FAILED)\. (\d+) passed; (\d+) failed;", output, re.M
    )
    passed = sum(int(ok) for ok, _ in summaries)
    failed = sum(int(bad) for _, bad in summaries)
    failures = [
        name if name else terse_name
        for name, terse_name in re.findall(
            r"^(?:test (.+?) \.\.\. |(.+?) --- )FAILED$", output, re.M
        )
    ]
    panics = re.findall(
        r"^thread '([^']+)'(?: \(\d+\))? panicked at ([^\n]+)", output, re.M
    )
    if code == 0 and passed and not failed:
        status = "passed"
    elif (
        code
        and failed
        and failures
        and not (
            "error: doctest failed" in output
            and "Couldn't compile the test." in output.splitlines()
        )
    ):
        status = "tests-failed"
    else:
        status = "inconclusive"
    return {
        "status": status,
        "exit": code,
        "passed": passed,
        "failed": failed,
        "failures": failures,
        "panic_sites": [list(site) for site in panics],
        "log": log_name,
    }


@contextmanager
def checkout(repo, commit):
    with tempfile.TemporaryDirectory(prefix="test-value-") as temp:
        tree = Path(temp) / "tree"
        git(
            "clone",
            "--quiet",
            "--shared",
            "--no-checkout",
            "--",
            repo,
            str(tree),
            cwd=temp,
            env=checkout_environment(),
        )
        git(
            "checkout",
            "--quiet",
            "--detach",
            commit,
            cwd=tree,
            env=checkout_environment(),
        )
        yield tree


def run_variant(repo, commit, command, patches, log, timeout):
    with checkout(repo, commit) as tree:
        for patch in patches:
            apply_patch(tree, patch)
        return test_run(tree, command, log, timeout)


def digest_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def fingerprint(repo, commit, command, timeout, inputs):
    temp = Path(tempfile.gettempdir()).resolve()
    cargo_home = Path(os.environ.get("CARGO_HOME", Path.home() / ".cargo"))
    rustup_home = Path(os.environ.get("RUSTUP_HOME", Path.home() / ".rustup"))
    config_dirs = [cargo_home, *(p / ".cargo" for p in (temp, *temp.parents))]
    tracked = {
        Path(__file__),
        *(p.resolve() for p in inputs),
    }
    configs = [p / name for p in config_dirs for name in ("config", "config.toml")]
    configs.append(rustup_home / "settings.toml")
    tracked.update(p for p in configs if p.is_file())
    tools = ["cargo", "rustc", "git"]
    for variable in ("RUSTC", "RUSTC_WRAPPER", "RUSTC_WORKSPACE_WRAPPER"):
        if os.environ.get(variable):
            tools.append(os.environ[variable])
    for tool in tools:
        executable = shutil.which(tool)
        if executable:
            tracked.add(Path(executable).absolute())

    versions = {}
    with checkout(repo, commit) as tree:
        for tool, flag in (("cargo", "-Vv"), ("rustc", "-vV")):
            if shutil.which(tool):
                try:
                    probe = subprocess.run(
                        [tool, flag],
                        cwd=tree,
                        env=checkout_environment(),
                        capture_output=True,
                        timeout=min(timeout, 10),
                    )
                except (OSError, subprocess.TimeoutExpired):
                    return None
                if probe.returncode:
                    return None
                versions[tool] = hashlib.sha256(probe.stdout).hexdigest()

    return {
        "repo": repo,
        "commit": commit,
        "command": command,
        "timeout_seconds": timeout,
        "host": list(platform.uname()[:5]),
        "temp_root": str(temp),
        "tool_version_output_sha256": versions,
        "environment_sha256": hashlib.sha256(
            json.dumps(dict(os.environ), sort_keys=True).encode()
        ).hexdigest(),
        "files_sha256": {str(p): digest_file(p) for p in sorted(tracked)},
    }


def read_report(path):
    try:
        report = json.loads(path.read_bytes())
        return report if isinstance(report, dict) else {}
    except (OSError, ValueError):
        return {}


class PreviousBatch:
    def __init__(self, directory, context):
        self.logs = {}
        if directory is None:
            return
        report = read_report(directory / "result.json")
        if report.get("execution_conditions") != context:
            return
        self.logs[None] = (directory / "baseline.log", report.get("baseline"))
        for p in (directory / "cases").glob("*/result.json"):
            case = read_report(p)
            patches = case.get("patches")
            if not isinstance(patches, dict):
                continue
            mutation = patches.get("mutation")
            if (
                isinstance(mutation, str)
                and case.get("commit") == context["commit"]
                and case.get("command") == context["command"]
            ):
                self.logs[mutation] = (
                    p.parent / "existing-mutant.log",
                    case.get("existing-mutant"),
                )

    def copy_success(self, mutation, destination):
        source, record = self.logs.get(mutation, (None, None))
        if (
            not isinstance(record, dict)
            or record.get("status") != "passed"
            or type(record.get("exit")) is not int
            or record["exit"] != 0
            or type(record.get("passed")) is not int
            or record["passed"] <= 0
            or type(record.get("failed")) is not int
            or record["failed"] != 0
        ):
            return None
        try:
            data = source.read_bytes()
        except OSError:
            return None
        if hashlib.sha256(data).hexdigest() != record.get("log_sha256"):
            return None
        verified = test_outcome(data.decode(errors="replace"), 0, destination.name)
        if verified["status"] != "passed" or any(
            record.get(k) != v for k, v in verified.items()
        ):
            return None
        destination.write_bytes(data)
        return {
            **verified,
            "log_sha256": record["log_sha256"],
            "reused_from": str(source),
        }


def broad_run(repo, commit, command, patches, log, timeout, previous, mutation):
    if previous is not None:
        success = previous.copy_success(mutation, log)
        if success is not None:
            return success
    result = run_variant(repo, commit, command, patches, log, timeout)
    if result["status"] == "passed":
        result["log_sha256"] = digest_file(log)
    return result


def write_result(out, report):
    path = out / "result.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(path)


def cargo_command(flags):
    return ["cargo", "test", "--no-fail-fast", "--target-dir", "../target", *flags]


def run_case(
    repo,
    commit,
    command,
    mutation,
    tests,
    out,
    timeout,
    batch=False,
    focused_args=None,
    previous=None,
):
    out.mkdir(parents=True, exist_ok=False)
    report = {"commit": commit, "command": command, "patches": {}}
    try:
        focused_command = command
        if focused_args is not None:
            if tests is None:
                raise ValueError("focused arguments require a test patch")
            flags = json.loads(focused_args.read_text())
            if (
                not isinstance(flags, list)
                or not flags
                or not all(isinstance(flag, str) and flag for flag in flags)
            ):
                raise ValueError(
                    f"{focused_args}: expected a nonempty JSON array of arguments"
                )
            focused_command = cargo_command(flags)
            report["focused_command"] = focused_command

        for name, source in [("mutation", mutation), ("tests", tests)]:
            if source is not None:
                data = source.read_bytes()
                (out / f"{name}.diff").write_bytes(data)
                report["patches"][name] = hashlib.sha256(data).hexdigest()

        mutant = out / "mutation.diff"
        test_patches = [out / "tests.diff"] if tests is not None else []
        stages = [("existing-mutant", command, [mutant])] if batch else []
        if not batch or test_patches:
            stages.extend(
                [
                    ("baseline", focused_command, test_patches),
                    ("mutant", focused_command, [*test_patches, mutant]),
                ]
            )

        for name, stage_command, patches in stages:
            log = out / f"{name}.log"
            if name == "existing-mutant":
                result = broad_run(
                    repo,
                    commit,
                    stage_command,
                    patches,
                    log,
                    timeout,
                    previous,
                    report["patches"]["mutation"],
                )
            else:
                result = run_variant(repo, commit, stage_command, patches, log, timeout)
            report[name] = result
            if result["status"] == "passed":
                continue
            if name == "baseline" or result["status"] != "tests-failed":
                return 2, report
        return 0, report
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        report["error"] = str(error)
        return 2, report
    finally:
        write_result(out, report)


def run_batch(repo, commit, command, cases, out, timeout, reuse_from=None, inputs=()):
    out.mkdir(parents=True, exist_ok=False)
    report = {
        "commit": commit,
        "command": command,
        "cases": dict.fromkeys(case.name for case in cases),
    }
    try:
        context = fingerprint(repo, commit, command, timeout, inputs)
        report["execution_conditions"] = context
        previous = PreviousBatch(reuse_from if context is not None else None, context)
        baseline = broad_run(
            repo, commit, command, [], out / "baseline.log", timeout, previous, None
        )
        report["baseline"] = baseline
        if baseline["status"] != "passed":
            return 2
        for case in cases:
            tests = case / "tests.diff"
            focused_args = case / "focused-args.json"
            dest = out / "cases" / case.name
            code, case_report = run_case(
                repo,
                commit,
                command,
                case / "production.diff",
                tests if tests.exists() or tests.is_symlink() else None,
                dest,
                timeout,
                batch=True,
                previous=previous,
                focused_args=focused_args
                if focused_args.exists() or focused_args.is_symlink()
                else None,
            )
            report["cases"][case.name] = {
                "status": "completed" if code == 0 else "inconclusive",
                "result": str((dest / "result.json").relative_to(out)),
                "stages": {
                    name: case_report[name]["status"]
                    for name in ("existing-mutant", "baseline", "mutant")
                    if name in case_report
                },
            }
        return (
            2
            if any(v["status"] == "inconclusive" for v in report["cases"].values())
            else 0
        )
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        report["error"] = str(error)
        return 2
    finally:
        write_result(out, report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref", default="HEAD")
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--mutation", type=Path)
    modes.add_argument("--batch", nargs="+", type=Path, metavar="CASE_DIR")
    parser.add_argument("--tests", type=Path)
    parser.add_argument(
        "--reuse-from",
        type=Path,
        metavar="BATCH",
        help="reuse matching successful broad stages from this prior batch",
    )
    parser.add_argument(
        "--input",
        type=Path,
        action="append",
        default=[],
        metavar="FILE",
        help="external input file to fingerprint for batch reuse; repeat as needed",
    )
    parser.add_argument(
        "--focused-args",
        type=Path,
        metavar="FILE",
        help="JSON array of cargo test arguments used with --tests",
    )
    parser.add_argument(
        "--out", type=Path, required=True, help="new evidence directory"
    )
    parser.add_argument("--timeout", type=int, default=600, help="seconds per test run")
    parser.add_argument("cargo_args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    if args.focused_args is not None and (args.batch or args.tests is None):
        parser.error("--focused-args requires --mutation and --tests")
    if not args.batch and (args.reuse_from or args.input):
        parser.error("--reuse-from and --input require --batch")
    if args.batch:
        if args.tests:
            parser.error(
                "--tests applies only to --mutation; batch cases use tests.diff"
            )
        names = [p.resolve().name for p in args.batch]
        if not all(names) or len(set(names)) != len(names):
            parser.error("batch case directories need distinct, nonempty names")
    out = args.out.resolve()
    if out.exists():
        parser.error("--out must be a new directory")
    repo = git("rev-parse", "--show-toplevel")
    commit = git("rev-parse", "--verify", "--end-of-options", args.ref + "^{commit}")
    flags = args.cargo_args
    command = cargo_command(flags[1:] if flags[:1] == ["--"] else flags)
    if args.batch:
        return run_batch(
            repo,
            commit,
            command,
            [p.resolve() for p in args.batch],
            out,
            args.timeout,
            args.reuse_from.resolve() if args.reuse_from else None,
            args.input,
        )
    code, _ = run_case(
        repo,
        commit,
        command,
        args.mutation,
        args.tests,
        out,
        args.timeout,
        focused_args=args.focused_args,
    )
    return code


def exit_on_termination(signum, _frame):
    raise SystemExit(128 + signum)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, exit_on_termination)
    sys.exit(main())
