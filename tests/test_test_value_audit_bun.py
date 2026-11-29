import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPTS = (
    Path(__file__).resolve().parents[1] / "dot_codex/skills/test-value-audit/scripts"
)
PASS = '<testcase name="works" classname="suite" file="example.test.ts" line="4" />'
SKIP = '<testcase name="skip" file="example.test.ts" line="5"><skipped /></testcase>'
TODO = '<testcase name="todo" file="example.test.ts" line="7"><skipped message="TODO" /></testcase>'
FAIL = (
    '<testcase name="named &amp; fails" classname="suite" file="example.test.ts" line="6">'
    '<failure type="AssertionError" message="Expected true" /></testcase>'
)
SETUP = (
    '<testcase name="(unnamed)" file="example.test.ts">'
    '<failure type="Error" message="setup failed" /></testcase>'
)
WORKER = (
    '<testcase name="(worker crashed)" file="example.test.ts">'
    '<failure type="Error" message="worker process crashed before reporting results" />'
    "</testcase>"
)
TIMEOUT = (
    '<testcase name="named timeout" file="example.test.ts" line="6">'
    '<failure type="TimeoutError" message="test timed out" /></testcase>'
)


def report(tests, *, failures=0, skipped=0, cases=""):
    counts = f'tests="{tests}" failures="{failures}" skipped="{skipped}"'
    return (
        f'<testsuites name="bun test" {counts}>'
        f'<testsuite name="example.test.ts" file="example.test.ts" {counts}>'
        f'<testsuite name="suite" file="example.test.ts" {counts}>{cases}</testsuite>'
        "</testsuite></testsuites>"
    )


class BunResultTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location(
            "bun_runner", SCRIPTS / "bun_runner.py"
        )
        cls.runner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.runner)

    def parse(self, code, xml, lines):
        with tempfile.TemporaryDirectory() as temp:
            log = Path(temp) / "stage.log"
            log.write_text("bun test v1.4.4 (fixture)\n\n" + lines + "\n")
            if xml is not None:
                log.with_suffix(".xml").write_text(xml)
            return self.runner.parse(log, code)

    def test_nested_junit_counts_completed_tests_and_names_failures(self):
        result = self.parse(
            1,
            report(4, failures=1, skipped=2, cases=PASS + SKIP + FAIL + TODO),
            " 1 pass\n 1 skip\n 1 todo\n 1 fail\nRan 4 tests across 1 file. [4.00ms]",
        )
        self.assertEqual(
            (result["status"], result["passed"], result["failed"]),
            ("tests-failed", 1, 1),
        )
        self.assertEqual(result["junit"], "stage.xml")
        self.assertEqual(len(result["failures"]), 1)
        for part in ("example.test.ts", "suite", "named & fails"):
            self.assertIn(part, result["failures"][0])

    def test_no_completed_tests_and_incomplete_reports_are_inconclusive(self):
        fail_log = " 0 pass\n 1 fail\nRan 1 test across 1 file. [4.00ms]"
        for name, code, xml, log in (
            ("empty", 0, report(0), " 0 pass\n 0 fail"),
            (
                "only skipped",
                0,
                report(1, skipped=1, cases=SKIP),
                " 0 pass\n 1 skip\n 0 fail\nRan 1 test across 1 file. [4.00ms]",
            ),
            ("missing", 1, None, fail_log),
            ("malformed", 1, "<testsuites", fail_log),
            ("missing test in XML", 1, report(2, failures=1, cases=FAIL), fail_log),
            (
                "failed assertion with exit zero",
                0,
                report(1, failures=1, cases=FAIL),
                fail_log,
            ),
            (
                "load error with named failure",
                1,
                report(1, failures=1, cases=FAIL),
                "# Unhandled error between tests\n\n 0 pass\n 2 fail\n 1 error\n"
                "Ran 2 tests across 2 files. [4.00ms]",
            ),
            ("process terminated", -9, report(1, failures=1, cases=FAIL), fail_log),
            (
                "worker terminated",
                1,
                report(1, failures=1, cases=WORKER),
                "✗ example.test.ts (worker crashed: exit code 23)\n" + fail_log,
            ),
            ("setup failed", 1, report(1, failures=1, cases=SETUP), fail_log),
            ("test timed out", 1, report(1, failures=1, cases=TIMEOUT), fail_log),
        ):
            with self.subTest(name=name):
                self.assertEqual(self.parse(code, xml, log)["status"], "inconclusive")


@unittest.skipUnless(shutil.which("bun"), "Bun is not installed")
class BunTrialCliTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()
        self.repo = self.temp / "repo"
        self.repo.mkdir()
        home = self.temp / "home"
        home.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(HOME=str(home), GIT_CONFIG_NOSYSTEM="1", TMPDIR=str(self.temp))
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        header = 'import { test, expect } from "bun:test";\nimport { answer } from "./answer";\n'
        (self.repo / "answer.ts").write_text("export const answer = 42;\n")
        (self.repo / "existing.test.ts").write_text(
            header + 'test("existing test", () => expect(answer).toBeGreaterThan(0));\n'
            'test.skip("not executed", () => {});\n'
        )
        shadow = self.repo / "shadow"
        shadow.mkdir()
        (shadow / "existing.test.ts").write_text(
            header + 'test("other test file", () => expect(answer).toBe(-1));\n'
        )
        outside = self.temp / "outside.test.ts"
        outside.write_text(
            'import { test } from "bun:test";\ntest("outside", () => {});\n'
        )
        (self.repo / "external.test.ts").symlink_to(outside)
        (self.repo / "additional.test.ts").write_text(header)
        self.git("add", ".")
        self.git("commit", "-qm", "fixture")
        self.case = self.temp / "case"
        self.case.mkdir()
        self.patch("answer.ts", "export const answer = 41;\n", "production.diff")
        self.patch(
            "additional.test.ts",
            header + 'test("additional test", () => expect(answer).toBe(42));\n',
            "tests.diff",
        )
        (self.case / "focused-args.json").write_text(
            json.dumps(["./additional.test.ts", "--test-name-pattern", "^additional"])
        )

    def git(self, *args):
        return subprocess.check_output(
            ["git", *args], cwd=self.repo, env=self.env, text=True
        )

    def patch(self, name, contents, patch):
        file = self.repo / name
        original = file.read_text()
        file.write_text(contents)
        (self.case / patch).write_text(self.git("diff", "--", name))
        file.write_text(original)

    def run_trial(self, name, *args, flags=("existing.test.ts",), expected=0):
        output = self.temp / name
        proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "trial.py"),
                "--runner",
                "bun",
                "--out",
                str(output),
                *args,
                "--",
                *flags,
            ],
            cwd=self.repo,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=20,
        )
        result = output / "result.json"
        diagnostic = proc.stdout + proc.stderr
        if proc.returncode != expected and result.is_file():
            diagnostic += result.read_text()
        self.assertEqual(proc.returncode, expected, diagnostic)
        return output

    def test_only_matching_successes_are_reused_and_focused_tests_run_again(self):
        self.env.pop("NO_COLOR", None)
        self.env["FORCE_COLOR"] = "1"

        def stages(path):
            batch = json.loads((path / "result.json").read_text())
            case = json.loads((path / "cases/case/result.json").read_text())
            return (
                batch["baseline"],
                case["existing-mutant"],
                case["baseline"],
                case["mutant"],
            )

        args = ("--batch", str(self.case))
        initial = self.run_trial("first", *args)
        second = self.run_trial("second", *args, "--reuse-from", str(initial))
        second_stages = stages(second)
        self.assertEqual(
            [stage["status"] for stage in second_stages],
            ["passed", "passed", "passed", "tests-failed"],
        )
        self.assertEqual([stage["passed"] for stage in second_stages], [1, 1, 1, 0])
        for folder, stage in zip(("", "cases/case"), second_stages[:2]):
            for field in ("log", "junit"):
                file = Path(folder) / stage[field]
                self.assertEqual(
                    (second / file).read_bytes(), (initial / file).read_bytes()
                )
            self.assertEqual(Path(stage["reused_from"]).parent, initial / folder)
        for stage in second_stages[2:]:
            self.assertNotIn("reused_from", stage)

        baseline, existing, *_ = stages(initial)
        for file in (
            initial / baseline["junit"],
            initial / "cases/case" / existing["log"],
        ):
            with file.open("ab") as stream:
                stream.write(b"\n")
        retry = self.run_trial("retry", *args, "--reuse-from", str(initial))
        for stage in stages(retry)[:2]:
            self.assertEqual(stage["status"], "passed")
            self.assertNotIn("reused_from", stage)

    def test_requires_explicit_test_targets_inside_the_checkout(self):
        for index, flags in enumerate(
            (
                (),
                (str(self.repo / "existing.test.ts"),),
                ("../existing.test.ts",),
                ("./external.test.ts",),
                ("--cwd", str(self.repo)),
            )
        ):
            with self.subTest(flags=flags):
                output = self.run_trial(
                    f"rejected-{index}",
                    "--mutation",
                    str(self.case / "production.diff"),
                    flags=flags,
                    expected=2,
                )
                self.assertEqual(list(output.glob("*.xml")), [])

    def test_coverage_output_does_not_overwrite_external_file(self):
        coverage_dir = self.temp / "coverage"
        coverage_dir.mkdir()
        lcov = coverage_dir / "lcov.info"
        original = b"existing coverage\n"
        lcov.write_bytes(original)
        (self.repo / "bunfig.toml").write_text(
            '[test]\ncoverage = true\ncoverageReporter = ["lcov"]\n'
            f"coverageDir = {json.dumps(str(coverage_dir))}\n"
        )
        self.git("add", "bunfig.toml")
        self.git("commit", "-qm", "configure coverage output outside checkout")

        self.run_trial(
            "external-coverage",
            "--mutation",
            str(self.case / "production.diff"),
            expected=2,
        )
        self.assertEqual(lcov.read_bytes(), original)

    def test_ignored_explicit_file_makes_trial_inconclusive(self):
        (self.repo / "ignored.test.ts").write_text(
            'import { test } from "bun:test";\ntest("ignored", () => {});\n'
        )
        (self.repo / "bunfig.toml").write_text(
            '[test]\npathIgnorePatterns = ["**/ignored.test.ts"]\n'
        )
        self.git("add", "ignored.test.ts", "bunfig.toml")
        self.git("commit", "-qm", "ignore one selected test file")

        output = self.run_trial(
            "ignored-file",
            "--mutation",
            str(self.case / "production.diff"),
            flags=("./existing.test.ts", "./ignored.test.ts"),
            expected=2,
        )
        result = json.loads((output / "result.json").read_text())["baseline"]
        self.assertEqual(result["status"], "inconclusive")

    def test_name_filter_counts_only_tests_that_run(self):
        (self.repo / "existing.test.ts").write_text(
            'import { test } from "bun:test";\n'
            'test("selected", () => {});\n'
            'test("filtered", () => {});\n'
        )
        self.git("add", "existing.test.ts")
        self.git("commit", "-qm", "define two selectable tests")

        mutation = ("--mutation", str(self.case / "production.diff"))
        output = self.run_trial(
            "selected", *mutation, flags=("./existing.test.ts", "-t", "^selected$")
        )
        result = json.loads((output / "result.json").read_text())["baseline"]
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["passed"], 1)

        output = self.run_trial(
            "unmatched",
            *mutation,
            flags=("./existing.test.ts", "-t", "^does-not-match$"),
            expected=2,
        )
        result = json.loads((output / "result.json").read_text())["baseline"]
        self.assertEqual(result["status"], "inconclusive")
        self.assertEqual(result["passed"], 0)


if __name__ == "__main__":
    unittest.main()
