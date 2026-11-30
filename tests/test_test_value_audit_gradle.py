import importlib.util
import tempfile
import unittest
from pathlib import Path

RUNNER = (
    Path(__file__).resolve().parents[1]
    / "dot_codex/skills/test-value-audit/scripts/gradle_runner.py"
)
SPEC = importlib.util.spec_from_file_location("gradle_runner", RUNNER)
GRADLE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GRADLE)

TEST_FAILURE = """\
> Task :app:test FAILED
Execution failed for task ':app:test'.
> There were failing tests. See the report at: test-report
"""


class GradleResultTest(unittest.TestCase):
    def parse(
        self, body, *, code=0, output="", failures=0, skipped=0, tests=1, other_cases=""
    ):
        with tempfile.TemporaryDirectory() as temp:
            log = Path(temp) / "stage.log"
            log.write_text(output)
            log.with_suffix(".xml").write_text(
                f'<testsuites task=":app:test"><testsuite tests="{tests}" '
                f'failures="{failures}" skipped="{skipped}" errors="0">'
                f'<testcase name="returns page 2" classname="app.PageTest">{body}</testcase>'
                f"{other_cases}"
                "</testsuite></testsuites>"
            )
            return GRADLE.parse(log, code)

    def test_requires_executed_testcases_and_consistent_counts(self):
        self.assertEqual(self.parse("")["status"], "passed")
        self.assertEqual(self.parse("<skipped/>", skipped=1)["status"], "inconclusive")
        self.assertEqual(self.parse("", tests=2)["status"], "inconclusive")
        self.assertEqual(
            self.parse("<flakyFailure/>")["status"],
            "inconclusive",
        )

    def test_accepts_named_assertion_only_when_the_selected_task_failed(self):
        assertion = '<failure type="org.opentest4j.AssertionFailedError"/>'
        result = self.parse(
            assertion,
            code=1,
            output="> Task :app:test FAILED\n" + TEST_FAILURE,
            failures=1,
        )
        self.assertEqual(result["status"], "tests-failed")
        self.assertEqual(result["failures"], ["app.PageTest > returns page 2"])
        self.assertEqual(
            self.parse(
                assertion,
                code=1,
                output=TEST_FAILURE + "> Task :app:lint FAILED\n",
                failures=1,
            )["status"],
            "inconclusive",
        )

    def test_rejects_non_assertion_failure(self):
        result = self.parse(
            '<failure type="java.lang.IllegalStateException"/>',
            code=1,
            output=TEST_FAILURE,
            failures=1,
        )
        self.assertEqual(result["status"], "inconclusive")

    def test_skipped_cases_make_mixed_results_inconclusive(self):
        skipped_case = '<testcase name="returns page 3" classname="app.PageTest"><skipped/></testcase>'
        result = self.parse("", tests=2, skipped=1, other_cases=skipped_case)
        self.assertEqual(result["status"], "inconclusive")
        self.assertEqual((result["passed"], result["skipped"]), (1, 1))

        result = self.parse(
            '<failure type="org.opentest4j.AssertionFailedError"/>',
            code=1,
            output=TEST_FAILURE,
            tests=2,
            failures=1,
            skipped=1,
            other_cases=skipped_case,
        )
        self.assertEqual(result["status"], "inconclusive")
        self.assertEqual((result["failed"], result["skipped"]), (1, 1))
