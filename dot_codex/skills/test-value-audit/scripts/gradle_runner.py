"""Run a Gradle JVM test task and interpret its fresh JUnit XML reports."""

import os
import re
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

setup = None
INIT_SCRIPT = Path(__file__).with_name("gradle-audit.init.gradle").resolve()
ASSERTION_TYPES = {
    "java.lang.AssertionError",
    "junit.framework.AssertionFailedError",
    "junit.framework.ComparisonFailure",
    "org.junit.ComparisonFailure",
    "org.opentest4j.AssertionFailedError",
    "org.opentest4j.MultipleFailuresError",
}


def _arguments(flags):
    args = iter(flags)
    project_dir = Path(".")
    task = next(args, "")
    if task == "--project-dir":
        directory = next(args, "")
        project_dir = Path(directory)
        if not directory or project_dir.is_absolute() or ".." in project_dir.parts:
            raise ValueError("Gradle project directory must be checkout-relative")
        task = next(args, "")
    if not re.fullmatch(r"(?::[\w.-]+)+", task):
        raise ValueError("select one qualified Gradle Test task, such as :app:test")
    options = []
    for option in args:
        if option in ("--tests", "--max-workers"):
            value = next(args, "")
            if not value or value.startswith("-"):
                raise ValueError(f"{option} needs a value")
            options.extend([option, value])
        elif option == "--offline" or re.fullmatch(r"-P[\w.-]+(?:=.*)?", option):
            options.append(option)
        else:
            raise ValueError(f"unsupported Gradle test option: {option}")
    return project_dir, task, options


def command(flags):
    _arguments(flags)
    return ["./gradlew", *flags]


def evidence(log):
    return {"log_sha256": log, "junit_sha256": log.with_suffix(".xml")}


def tool_inputs(temp):
    gradle_home = Path(os.environ.get("GRADLE_USER_HOME") or Path.home() / ".gradle")
    java_home = os.environ.get("JAVA_HOME")
    java = str(Path(java_home) / "bin" / "java") if java_home else "java"
    configs = [
        INIT_SCRIPT,
        gradle_home / "gradle.properties",
        gradle_home / "init.gradle",
        gradle_home / "init.gradle.kts",
        *(gradle_home / "init.d").glob("*.gradle"),
        *(gradle_home / "init.d").glob("*.gradle.kts"),
    ]
    return [java, "git"], configs, [(java, "--version")]


def run(tree, command_args, log, timeout, run_process):
    project_dir, task, options = _arguments(command_args[1:])
    project = (tree / project_dir).resolve()
    root = tree.resolve()
    wrapper = project / "gradlew"
    if (
        not project.is_relative_to(root)
        or not wrapper.resolve().is_relative_to(root)
        or not wrapper.is_file()
    ):
        raise ValueError(
            f"gradlew must be a file inside the disposable checkout: {project_dir}"
        )

    with tempfile.TemporaryDirectory(dir=tree.parent) as temp:
        xml_dir = Path(temp)
        with log.open("wb") as stream:
            code = run_process(
                project,
                [
                    "./gradlew",
                    "--no-daemon",
                    "--no-configuration-cache",
                    "--console=plain",
                    "--init-script",
                    str(INIT_SCRIPT),
                    task,
                    *options,
                ],
                stream,
                timeout,
                extra_env={
                    "TEST_VALUE_GRADLE_TASK": task,
                    "TEST_VALUE_GRADLE_XML": temp,
                },
            )
        paths = sorted(xml_dir.glob("TEST-*.xml"))
        if paths:
            report = ET.Element("testsuites", task=task)
            try:
                report.extend(ET.parse(path).getroot() for path in paths)
            except ET.ParseError as error:
                return {"status": "inconclusive", "log": log.name, "error": str(error)}
            ET.ElementTree(report).write(log.with_suffix(".xml"), encoding="utf-8")
    return parse(log, code)


def _suite_results(suite):
    counts = dict.fromkeys(("passed", "failed", "skipped", "errors"), 0)
    assertions = []
    for case in suite.findall("testcase"):
        name = case.get("name")
        class_name = case.get("classname")
        outcomes = [
            node
            for node in case
            if node.tag
            in (
                "failure",
                "error",
                "skipped",
                "flakyFailure",
                "rerunFailure",
                "rerunError",
            )
        ]
        if not name or not class_name or len(outcomes) > 1:
            raise ValueError("ambiguous Gradle testcase result")
        if not outcomes:
            counts["passed"] += 1
            continue
        (outcome,) = outcomes
        if outcome.tag == "failure":
            counts["failed"] += 1
            if outcome.get("type") in ASSERTION_TYPES:
                assertions.append(f"{class_name} > {name}")
        elif outcome.tag == "skipped":
            counts["skipped"] += 1
        elif outcome.tag == "error":
            counts["errors"] += 1
        else:
            raise ValueError("Gradle reported a retried testcase")

    expected = {
        "tests": sum(counts.values()),
        "failures": counts["failed"],
        "skipped": counts["skipped"],
        "errors": counts["errors"],
    }
    if suite.tag != "testsuite" or any(
        suite.get(key) != str(value) for key, value in expected.items()
    ):
        raise ValueError("incomplete or inconsistent Gradle JUnit counts")
    return counts, assertions


def parse(log, code):
    result = {"status": "inconclusive", "exit": code, "log": log.name}
    if code is None:
        return {**result, "status": "timeout"}
    try:
        report = ET.parse(log.with_suffix(".xml")).getroot()
        if report.tag != "testsuites" or not len(report) or not report.get("task"):
            raise ValueError("missing Gradle JUnit test suites")
        counts = dict.fromkeys(("passed", "failed", "skipped", "errors"), 0)
        failures = []
        for suite in report:
            suite_counts, suite_failures = _suite_results(suite)
            for key, value in suite_counts.items():
                counts[key] += value
            failures.extend(suite_failures)
    except (OSError, ET.ParseError, ValueError) as error:
        return {**result, "error": str(error)}

    result.update(counts, failures=failures)
    if counts["skipped"]:
        return {**result, "error": "Gradle reported skipped test cases"}

    if code == 0 and counts["passed"] and not (counts["failed"] or counts["errors"]):
        result["status"] = "passed"
    elif (
        code and counts["failed"] == len(failures) and failures and not counts["errors"]
    ):
        output = log.read_text(errors="replace")
        failed_tasks = set(
            re.findall(r"^> Task (\S+) FAILED\s*$", output, re.MULTILINE)
        )
        expected_failure = f"Execution failed for task '{report.get('task')}'.\n> There were failing tests."
        if failed_tasks == {report.get("task")} and expected_failure in output:
            result["status"] = "tests-failed"
    return result
