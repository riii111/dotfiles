"""Run Bun tests in disposable checkouts and validate their JUnit reports."""

import os
from pathlib import Path, PureWindowsPath
import posixpath
import re
import shutil
import tomllib
import xml.etree.ElementTree as ET


def _without_sgr(output):
    return re.sub(r"\x1b\[[0-9;:]*m", "", output)


def _normalize_file(value):
    value = value.replace("\\", "/")
    while value.startswith("./"):
        value = value[2:]
    return posixpath.normpath(value)


def _config_error(tree, paths):
    root = Path(tree).resolve()
    directories = {root}
    for value in paths:
        directory = (root / value).resolve().parent
        while directory.is_relative_to(root):
            directories.add(directory)
            if directory == root:
                break
            directory = directory.parent

    for directory in sorted(directories, key=str):
        config_path = directory / "bunfig.toml"
        if not config_path.is_file():
            continue
        if not config_path.resolve().is_relative_to(root):
            return "Bun test configuration must stay inside the disposable checkout."
        try:
            with config_path.open("rb") as stream:
                config = tomllib.load(stream)
        except (OSError, tomllib.TOMLDecodeError):
            return f"Cannot inspect Bun test configuration: {config_path.relative_to(root)}."
        test = config.get("test", {})
        if not isinstance(test, dict):
            return (
                f"Unsupported Bun test configuration: {config_path.relative_to(root)}."
            )
        configured_root = test.get("root")
        if configured_root:
            if not isinstance(configured_root, str):
                return f"Unsupported Bun test root in {config_path.relative_to(root)}."
            test_root = Path(configured_root).expanduser()
            if not test_root.is_absolute():
                test_root = root / test_root
            if not test_root.resolve().is_relative_to(root):
                return f"Bun test root in {config_path.relative_to(root)} leaves the disposable checkout."
        reporter = test.get("reporter", {})
        if not isinstance(reporter, dict):
            return f"Unsupported Bun reporter configuration: {config_path.relative_to(root)}."
        if reporter.get("junit"):
            return (
                f"Bun JUnit output configured in {config_path.relative_to(root)} is unsupported; "
                "remove the reporter setting to protect files outside the checkout."
            )
        coverage = test.get("coverage", False)
        if not isinstance(coverage, bool):
            return (
                f"Unsupported Bun coverage setting in {config_path.relative_to(root)}."
            )
        if coverage:
            reporters = test.get("coverageReporter", ["text"])
            if isinstance(reporters, str):
                reporters = [reporters]
            if not isinstance(reporters, list) or any(
                not isinstance(reporter, str) for reporter in reporters
            ):
                return f"Unsupported Bun coverage reporter in {config_path.relative_to(root)}."
            unknown = sorted(set(reporters) - {"text", "lcov"})
            if unknown:
                return (
                    f"Unsupported Bun coverage reporter in {config_path.relative_to(root)}: "
                    + ", ".join(unknown)
                    + "."
                )
            if "lcov" in reporters:
                coverage_dir = test.get("coverageDir", "coverage")
                if not isinstance(coverage_dir, str) or not coverage_dir:
                    return f"Unsupported Bun coverage directory in {config_path.relative_to(root)}."
                coverage_path = Path(coverage_dir).expanduser()
                if not coverage_path.is_absolute():
                    coverage_path = root / coverage_path
                lcov_file = (coverage_path / "lcov.info").resolve()
                if not lcov_file.is_relative_to(root):
                    return (
                        f"Bun LCOV output in {config_path.relative_to(root)} "
                        "would leave the disposable checkout."
                    )
    return None


def _bun_executable():
    candidates = [shutil.which("bun")]
    bun_install = os.environ.get("BUN_INSTALL")
    if bun_install:
        candidates.append(str(Path(bun_install) / "bin" / "bun"))
    candidates.append(str(Path.home() / ".bun" / "bin" / "bun"))
    for candidate in candidates:
        if candidate and Path(candidate).is_file() and os.access(candidate, os.X_OK):
            return str(Path(candidate).resolve())
    return "bun"


def _parse_flags(flags):
    if any(not isinstance(flag, str) for flag in flags):
        raise ValueError("Bun test arguments must be strings")

    paths = []
    pattern = None
    index = 0
    while index < len(flags):
        flag = flags[index]
        if flag in ("-t", "--test-name-pattern"):
            if pattern is not None or index + 1 >= len(flags):
                raise ValueError("use one -t/--test-name-pattern value")
            pattern = flags[index + 1]
            if not pattern or pattern.startswith("-"):
                raise ValueError("test-name pattern must be a non-empty value")
            index += 2
            continue
        if flag.startswith("--test-name-pattern="):
            if pattern is not None:
                raise ValueError("use one -t/--test-name-pattern value")
            pattern = flag.partition("=")[2]
            if not pattern:
                raise ValueError("test-name pattern must be a non-empty value")
            index += 1
            continue
        if flag.startswith("-") or flag == "--":
            raise ValueError(
                "only relative test paths and -t/--test-name-pattern are supported"
            )
        if (
            not flag
            or Path(flag).is_absolute()
            or PureWindowsPath(flag).is_absolute()
            or "\x00" in flag
            or ".." in Path(flag).parts
        ):
            raise ValueError(
                f"test path must stay inside the disposable checkout: {flag!r}"
            )
        paths.append(flag)
        index += 1
    if not paths:
        raise ValueError("select at least one relative test file")
    return paths, pattern


def _check_paths(tree, flags):
    root = tree.resolve()
    paths, _ = _parse_flags(flags)
    for value in paths:
        path = (root / value).resolve()
        if not path.is_relative_to(root):
            raise ValueError(
                f"test path must stay inside the disposable checkout: {value!r}"
            )
        if not path.is_file():
            raise ValueError(
                f"test target must be a file in the disposable checkout: {value!r}"
            )


def _int_attribute(node, name):
    value = node.attrib.get(name)
    if value is None or not value.isdecimal():
        raise ValueError(f"missing or invalid JUnit {name} count")
    return int(value)


def _summary(output):
    output = _without_sgr(output)
    run_lines = [
        (index, match)
        for index, line in enumerate(output.splitlines())
        if (
            match := re.fullmatch(
                r"Ran\s+(\d+)\s+tests?\s+across\s+(\d+)\s+files?\..*",
                line.strip(),
            )
        )
    ]
    if not run_lines:
        raise ValueError("Bun test summary is missing")
    run_index, run = run_lines[-1]
    counts = {}
    lines = output.splitlines()
    cursor = run_index - 1
    while cursor >= 0 and not lines[cursor].strip():
        cursor -= 1
    for line in reversed(lines[: cursor + 1]):
        stripped = line.strip()
        if not stripped:
            break
        match = re.fullmatch(
            r"(\d+)\s+(pass|passes|skip|skips|todo|todos|fail|fails|error|errors|filtered out)",
            stripped,
        )
        if match:
            label = {
                "pass": "pass",
                "passes": "pass",
                "skip": "skip",
                "skips": "skip",
                "todo": "todo",
                "todos": "todo",
                "fail": "fail",
                "fails": "fail",
                "error": "error",
                "errors": "error",
                "filtered out": "filtered_out",
            }[match.group(2)]
            if label in counts:
                raise ValueError("Bun test summary has duplicate counters")
            counts[label] = int(match.group(1))
    if "pass" not in counts or "fail" not in counts:
        raise ValueError("Bun test summary counters are incomplete")
    return {
        "tests": int(run.group(1)),
        "files": int(run.group(2)),
        "passed": counts["pass"],
        "failed": counts["fail"],
        "skipped": counts.get("skip", 0) + counts.get("todo", 0),
        "filtered_out": counts.get("filtered_out", 0),
        "errors": counts.get("error", 0),
    }


def _executed_files(root):
    return sorted(
        {
            _normalize_file(path)
            for suite in root.iter("testsuite")
            if (path := suite.attrib.get("file"))
        }
    )


def _resolved_files(tree, paths):
    root = Path(tree).resolve()
    return sorted(
        {
            _normalize_file((root / path).resolve().relative_to(root).as_posix())
            for path in paths
        }
    )


def _failure_name(case):
    parts = [case.attrib.get("file", "")]
    class_name = case.attrib.get("classname", "")
    name = case.attrib.get("name", "")
    if class_name:
        parts.append(class_name)
    parts.append(name or "(unnamed)")
    return " > ".join(part for part in parts if part)


def parse(log, code):
    """Classify a Bun run only when its process, log, and JUnit counts agree."""
    log = Path(log)
    junit = log.with_suffix(".xml")
    output = log.read_text(errors="replace") if log.is_file() else ""
    normalized_output = _without_sgr(output)
    result = {
        "status": "inconclusive",
        "exit": code,
        "passed": 0,
        "failed": 0,
        "skipped": 0,
        "failures": [],
        "log": log.name,
    }
    if junit.is_file():
        result["junit"] = junit.name
    if code is None:
        result["status"] = "timeout"
        return result
    if code not in (0, 1) or not junit.is_file():
        return result

    try:
        root = ET.parse(junit).getroot()
        if root.tag != "testsuites":
            return result
        expected = {
            "tests": _int_attribute(root, "tests"),
            "failures": _int_attribute(root, "failures"),
            "skipped": _int_attribute(root, "skipped"),
        }
        cases = list(root.iter("testcase"))
        executed_files = _executed_files(root)
        summary = _summary(output)
    except (ET.ParseError, OSError, ValueError):
        return result

    result["executed_files"] = executed_files

    failed_cases = [
        case
        for case in cases
        if case.find("failure") is not None or case.find("error") is not None
    ]
    skipped_cases = [case for case in cases if case.find("skipped") is not None]
    passed_cases = len(cases) - len(failed_cases) - len(skipped_cases)
    result.update(
        passed=summary["passed"],
        failed=summary["failed"],
        skipped=summary["skipped"],
        filtered_out=summary["filtered_out"],
        failures=[_failure_name(case) for case in failed_cases],
    )

    if (
        expected["tests"] != len(cases)
        or expected["failures"] != len(failed_cases)
        or expected["skipped"] != len(skipped_cases)
        or summary["tests"]
        != summary["passed"] + summary["failed"] + summary["skipped"]
        or summary["tests"] + summary["filtered_out"] != len(cases)
        or summary["passed"] != passed_cases
        or summary["failed"] != len(failed_cases)
        or summary["skipped"] + summary["filtered_out"] != len(skipped_cases)
        or passed_cases < 0
        or summary["errors"]
        or "# Unhandled error between tests" in normalized_output
        or not cases
        or summary["files"] == 0
        or summary["files"] != len(executed_files)
    ):
        return result

    if code == 0 and not failed_cases and summary["passed"] > 0:
        result["status"] = "passed"
        return result

    if code != 1 or not failed_cases or summary["failed"] == 0:
        return result

    for case in failed_cases:
        name = case.attrib.get("name", "")
        if not name or name == "(unnamed)":
            return result
        for failure in (case.find("failure"), case.find("error")):
            if failure is None:
                continue
            if failure.attrib.get("type") != "AssertionError":
                return result

    result["status"] = "tests-failed"
    return result


class Runner:
    parse = staticmethod(parse)

    def __init__(self, install=False):
        self.bun = _bun_executable()
        self.install = install
        self.setup = (
            [
                self.bun,
                "install",
                "--offline",
                "--frozen-lockfile",
                "--ignore-scripts",
                "--backend",
                "copyfile",
            ]
            if install
            else None
        )

    def command(self, flags):
        paths, pattern = _parse_flags(flags)
        normalized = [path if path.startswith("./") else f"./{path}" for path in paths]
        args = [self.bun, "--no-install", "test", *normalized]
        if pattern is not None:
            args.extend(("-t", pattern))
        return args

    def run(self, tree, command, log, timeout, run_process):
        log = Path(log)
        log.parent.mkdir(parents=True, exist_ok=True)
        junit = log.with_suffix(".xml")
        raw_report = log.with_suffix(".bun.xml")
        setup_log = log.with_name(f"{log.stem}.setup.log")
        for path in (log, junit, raw_report, setup_log, setup_log.with_suffix(".xml")):
            path.unlink(missing_ok=True)
        flags = command[3:]
        _check_paths(tree, flags)
        paths, _ = _parse_flags(flags)
        expected_files = _resolved_files(tree, paths)
        config_error = _config_error(tree, paths)
        if config_error:
            log.write_text(config_error + "\n")
            return {
                "status": "inconclusive",
                "exit": None,
                "passed": 0,
                "failed": 0,
                "skipped": 0,
                "failures": [],
                "log": log.name,
                "error": config_error,
            }

        if self.setup is not None:
            root = Path(tree).resolve()
            lockfiles = (root / "bun.lock", root / "bun.lockb")
            if not any(
                path.is_file() and path.resolve().is_relative_to(root)
                for path in lockfiles
            ):
                setup_log.write_text(
                    "Bun installation requires bun.lock or bun.lockb in the disposable checkout.\n"
                )
                result = {
                    "status": "inconclusive",
                    "exit": None,
                    "passed": 0,
                    "failed": 0,
                    "skipped": 0,
                    "failures": [],
                    "log": setup_log.name,
                    "setup_log": setup_log.name,
                }
                return result

            with setup_log.open("wb") as stream:
                setup_code = run_process(tree, self.setup, stream, timeout)
            if setup_code is None or setup_code != 0:
                result = parse(setup_log, setup_code)
                result["setup_log"] = setup_log.name
                return result
        argv = [
            *command,
            "--reporter=junit",
            "--reporter-outfile",
            str(raw_report),
        ]
        with log.open("wb") as stream:
            code = run_process(tree, argv, stream, timeout)
        if raw_report.is_file():
            shutil.copyfile(raw_report, junit)
            raw_report.unlink()
        result = parse(log, code)
        if "executed_files" in result:
            executed_files = result["executed_files"]
            missing = sorted(set(expected_files) - set(executed_files))
            extra = sorted(set(executed_files) - set(expected_files))
            if missing or extra:
                details = []
                if missing:
                    details.append("not reported by Bun JUnit: " + ", ".join(missing))
                if extra:
                    details.append("unexpected Bun JUnit source: " + ", ".join(extra))
                result["error"] = "; ".join(details)
                result["status"] = "inconclusive"
        elif code is not None:
            result["error"] = (
                "Bun JUnit did not identify requested test files: "
                + ", ".join(expected_files)
            )
        return result

    def evidence(self, log):
        log = Path(log)
        return {"log_sha256": log, "junit_sha256": log.with_suffix(".xml")}

    def tool_inputs(self, temp):
        home = Path(os.environ.get("HOME") or Path.home()).expanduser()
        xdg = os.environ.get("XDG_CONFIG_HOME")
        global_bunfig = (
            Path(xdg).expanduser() / ".bunfig.toml"
            if xdg and Path(xdg).is_absolute()
            else home / ".bunfig.toml"
        )
        return (
            [self.bun],
            [global_bunfig, Path(__file__).resolve()],
            [(self.bun, "--version")],
        )
