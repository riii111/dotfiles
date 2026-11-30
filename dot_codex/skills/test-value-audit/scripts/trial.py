"""Replay mutations against selected tests in disposable checkouts."""

import argparse
from contextlib import contextmanager, suppress
from functools import cache
import hashlib
import importlib
import json
import os
import platform
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile


SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))


def git(*args, cwd=None, env=None):
    return subprocess.check_output(["git", *args], cwd=cwd, env=env, text=True).strip()


@cache
def checkout_environment():
    local_keys = set(git("rev-parse", "--local-env-vars").splitlines())
    return {k: v for k, v in os.environ.items() if k not in local_keys}


def load_runner(name, bun_install=False):
    module = importlib.import_module(f"{name}_runner")
    if name == "bun":
        return module.Runner(bun_install)
    if name in ("cargo", "gradle"):
        return module
    raise ValueError(f"unsupported runner: {name}")


def runner_module(runner):
    if hasattr(runner, "__file__"):
        return runner
    return sys.modules[type(runner).__module__]


def run_process(tree, argv, stream, timeout, extra_env=None):
    proc = subprocess.Popen(
        argv,
        cwd=tree,
        stdout=stream,
        stderr=subprocess.STDOUT,
        env={**checkout_environment(), **(extra_env or {})},
        start_new_session=True,
    )
    try:
        return proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        return None
    finally:
        if proc.returncode is None:
            with suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()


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


def stage_result(runner, tree, command_args, log, timeout):
    result = runner.run(tree, command_args, log, timeout, run_process)
    return attach_evidence(runner, log, result)


def attach_evidence(runner, log, result):
    evidence = runner.evidence(log)
    for field, path in evidence.items():
        path = Path(path)
        if not path.is_file():
            if result.get("status") == "passed":
                return {
                    **result,
                    "status": "inconclusive",
                    "error": f"missing test evidence: {path.name}",
                }
            continue
        result[field] = digest_file(path)
    return result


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


def run_variant(repo, commit, runner, command_args, patches, log, timeout):
    with checkout(repo, commit) as tree:
        for patch in patches:
            apply_patch(tree, patch)
        return stage_result(runner, tree, command_args, log, timeout)


def digest_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def fingerprint(repo, commit, runner_name, runner, command_args, timeout, inputs):
    temp = Path(tempfile.gettempdir()).resolve()
    module_path = Path(runner_module(runner).__file__).resolve()
    tools, configs, versions_to_probe = runner.tool_inputs(temp)
    tracked = {Path(__file__).resolve(), module_path}
    tracked.update(p.resolve() for p in inputs)
    tracked.update(Path(p).resolve() for p in configs if Path(p).is_file())
    for tool in tools:
        executable = shutil.which(tool)
        if executable:
            tracked.add(Path(executable).resolve())

    versions = {}
    with checkout(repo, commit) as tree:
        for tool, flag in versions_to_probe:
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

    setup = getattr(runner, "setup", None)
    return {
        "runner": runner_name,
        "setup": setup,
        "repo": repo,
        "commit": commit,
        "command": command_args,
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
    def __init__(self, directory, context, runner):
        self.logs = {}
        self.runner = runner
        if directory is None:
            return
        report = read_report(directory / "result.json")
        if report.get("execution_conditions") != context or report.get(
            "runner"
        ) != context.get("runner"):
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
                and case.get("runner") == context["runner"]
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
        source_evidence = self.runner.evidence(source)
        destination_evidence = self.runner.evidence(destination)
        if source_evidence.keys() != destination_evidence.keys():
            return None
        try:
            for field, source_path in source_evidence.items():
                source_path = Path(source_path)
                destination_path = Path(destination_evidence[field])
                if not source_path.is_file() or not isinstance(record.get(field), str):
                    raise ValueError("missing prior test evidence")
                destination_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source_path, destination_path)
            for field, destination_path in destination_evidence.items():
                destination_path = Path(destination_path)
                if digest_file(destination_path) != record[field]:
                    raise ValueError("copied test evidence digest mismatch")
            verified = self.runner.parse(destination, 0)
        except (OSError, ValueError, SyntaxError):
            for path in destination_evidence.values():
                with suppress(OSError):
                    Path(path).unlink()
            return None
        if verified.get("status") != "passed" or any(
            record.get(key) != value for key, value in verified.items()
        ):
            for path in destination_evidence.values():
                with suppress(OSError):
                    Path(path).unlink()
            return None
        return {
            **verified,
            **{field: record[field] for field in destination_evidence},
            "reused_from": str(source),
        }


def broad_run(
    repo, commit, runner, command_args, patches, log, timeout, previous, mutation
):
    if previous is not None:
        success = previous.copy_success(mutation, log)
        if success is not None:
            return success
    return run_variant(repo, commit, runner, command_args, patches, log, timeout)


def write_result(out, report):
    path = out / "result.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(path)


def run_case(
    repo,
    commit,
    runner_name,
    runner,
    command_args,
    mutation,
    tests,
    out,
    timeout,
    batch=False,
    focused_args=None,
    previous=None,
):
    out.mkdir(parents=True, exist_ok=False)
    report = {
        "runner": runner_name,
        "commit": commit,
        "command": command_args,
        "patches": {},
    }
    try:
        focused_command = command_args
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
            focused_command = runner.command(flags)
            report["focused_command"] = focused_command

        for name, source in [("mutation", mutation), ("tests", tests)]:
            if source is not None:
                data = source.read_bytes()
                (out / f"{name}.diff").write_bytes(data)
                report["patches"][name] = hashlib.sha256(data).hexdigest()

        mutant = out / "mutation.diff"
        test_patches = [out / "tests.diff"] if tests is not None else []
        stages = [("existing-mutant", command_args, [mutant])] if batch else []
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
                    runner,
                    stage_command,
                    patches,
                    log,
                    timeout,
                    previous,
                    report["patches"]["mutation"],
                )
            else:
                result = run_variant(
                    repo, commit, runner, stage_command, patches, log, timeout
                )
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


def run_batch(
    repo,
    commit,
    runner_name,
    runner,
    command_args,
    cases,
    out,
    timeout,
    reuse_from=None,
    inputs=(),
):
    out.mkdir(parents=True, exist_ok=False)
    report = {
        "runner": runner_name,
        "commit": commit,
        "command": command_args,
        "cases": dict.fromkeys(case.name for case in cases),
    }
    try:
        context = fingerprint(
            repo, commit, runner_name, runner, command_args, timeout, inputs
        )
        report["execution_conditions"] = context
        previous = PreviousBatch(
            reuse_from if context is not None else None, context, runner
        )
        baseline = broad_run(
            repo,
            commit,
            runner,
            command_args,
            [],
            out / "baseline.log",
            timeout,
            previous,
            None,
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
                runner_name,
                runner,
                command_args,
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
        help="JSON array of runner arguments used with --tests",
    )
    parser.add_argument(
        "--runner",
        choices=("cargo", "bun", "gradle"),
        default="cargo",
        help="test runner (default: cargo)",
    )
    parser.add_argument(
        "--bun-install",
        action="store_true",
        help="run Bun dependency installation in each disposable checkout",
    )
    parser.add_argument(
        "--out", type=Path, required=True, help="new evidence directory"
    )
    parser.add_argument("--timeout", type=int, default=600, help="seconds per test run")
    parser.add_argument("runner_args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    if args.bun_install and args.runner != "bun":
        parser.error("--bun-install requires --runner bun")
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
    flags = args.runner_args
    runner = load_runner(args.runner, args.bun_install)
    try:
        command_args = runner.command(flags[1:] if flags[:1] == ["--"] else flags)
    except ValueError as error:
        parser.error(str(error))
    if args.batch:
        return run_batch(
            repo,
            commit,
            args.runner,
            runner,
            command_args,
            [p.resolve() for p in args.batch],
            out,
            args.timeout,
            args.reuse_from.resolve() if args.reuse_from else None,
            args.input,
        )
    code, _ = run_case(
        repo,
        commit,
        args.runner,
        runner,
        command_args,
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
