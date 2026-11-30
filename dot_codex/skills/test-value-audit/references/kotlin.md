# Kotlin and Gradle

Use `--runner gradle` for Kotlin/JVM tests executed by a Gradle `Test` task. Read the project's testing conventions and trace the contract from its caller through the implementation. Select existing checks in every layer that can observe the regression. For each task, repeat the same production patch and record the task and filters in the report.

## Select tests

Start at the Git root. Pass one fully qualified task path after `--`, preceded by `--project-dir` if the Gradle wrapper is in a subdirectory. Without `--tests`, Gradle runs the selected task's normal suite. Use repeated `--tests` filters to select relevant classes or methods. Use the declared package and class names and verify which test cases actually executed in the XML, especially for nested, parameterized and skipped tests.

Before writing a mutation patch, confirm that the selected tests pass in a fresh checkout of the pinned commit. Use the project's JDK, Gradle wrapper, task and filters. Only tracked files are present initially, so follow the project's setup for inputs such as a dictionary or a test database. Check the new JUnit XML for the expected cases and zero skips. If setup fails, resolve it or report what blocked the baseline. A successful run already recorded under these conditions satisfies this check.

```sh
python3 <skill>/scripts/trial.py --runner gradle --ref HEAD \
  --batch cases/page-size --out run-1 -- \
  --project-dir service :catalog:test \
  --tests 'example.catalog.PageSizeTest' \
  --tests 'example.catalog.CatalogQueryTest'
```

For an added check, `focused-args.json` lists the project directory, task and filters for the focused run. The runner also accepts `--offline`, `--max-workers N` and Gradle project properties such as `-Pname=value`.

## Choose the test layer

- For unit tests, start with the class that owns the rule. In the example above, `PageSizeTest` checks pagination parameters in isolation.
- For integration tests, use the existing repository or API `Test` task and record the real database, test HTTP engine and mocks involved. An API test calling the production route and its downstream code can verify an HTTP contract end to end within that application. Record which dependencies were replaced and whether the test used a socket.
- For browser E2E, use the project's `e2e` commands separately. For both runs, start the application from the corresponding checkout and verify the browser reaches it. Compare the same spec with equivalent seeded state, the same feature flags and a fresh test report. A remote environment on a different build, an environment-based skip or a browser setup failure leaves the mutation unverified.

## Interpret evidence

Each stage records the Gradle output and, when available, a `<stage>.xml` containing the selected task's JUnit suites. The runner executes the selected test task afresh, even when Gradle can reuse compilation artifacts. Review the executed test names, expected and actual values, and stack location. Named JVM assertion failures are candidates for evidence. Check that the assertion belongs to the intended behavior and ran in the test body or a check that directly establishes that behavior.

An empty selection, any skipped or retried test case, a timeout, incomplete XML, a non-assertion exception or a build failure is inconclusive. If Gradle uses mutable inputs such as a local database, run without `--reuse-from`. For stable external inputs, record their paths with `--input`.

For a deletion trial, use the same production patch with the full existing selection first, then with the proposed removal in `tests.diff`. Select the remaining checks in the focused run. Verify that the remaining check still fails at the intended assertion and consider the distinct guarantees provided by the deleted input and other layers.
