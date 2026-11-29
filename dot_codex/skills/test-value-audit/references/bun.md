# Bun

`trial.py` defaults to Cargo. To use Bun, pass `--runner bun`. Before choosing a mutation, compare the public contract, caller, implementation and existing tests. Coverage can help locate behavior to investigate.

The minimal invocation was exercised with Bun 1.4.4. The Bun runner requires Python 3.11 or newer to read `bunfig.toml` with the standard-library `tomllib` module.

After `--`, pass one or more relative test file paths and optionally `-t` or `--test-name-pattern` with its value.

```sh
python3 <skill>/scripts/trial.py --runner bun --batch cases/read-error --out results -- ./src/foo.test.ts
```

The runner requires explicit test file paths; it does not use Bun automatic discovery. This keeps the selected tests inside the disposable checkout. Absolute paths, paths outside the checkout and other Bun flags are rejected.

## Select tests

`-t` filters test names within the selected files.
Bun configuration such as `test.pathIgnorePatterns` can still exclude an explicitly named file.
The runner compares the requested file set with the files in JUnit and reports a missing or unexpected file as inconclusive.
If a test name filter selects no tests, the run is inconclusive.

For a single added check, `focused-args.json` can select the file and test name:

```json
["./src/foo.test.ts", "-t", "reports a read error"]
```

## Interpret results

The runner writes each stage's JUnit report to `<stage>.xml` and checks the counts in JUnit against Bun's stdout summary. A stage passes only when at least one test passed and none failed.

A project `bunfig.toml` setting `[test.reporter].junit` can override the CLI report path.
When that setting is present, the runner stops before starting Bun and reports the stage as inconclusive to keep the report inside the evidence directory.

Text-only coverage is allowed, but with `[test].coverage = true` the runner resolves file reporters such as `coverageReporter = ["lcov"]` to `coverageDir/lcov.info` (default `coverage/lcov.info`) and rejects output paths outside the checkout or unknown reporter formats whose paths cannot be verified.

A named JUnit `AssertionError` with matching counts is a candidate test failure, including an assertion thrown from `beforeEach` or `afterEach` and reported under the test body's name. Check the log location and assertion against the expected mutation; only the intended assertion counts as evidence. An unrelated assertion, including one from a hook, does not establish a miss.

The failure can be the only completed test, with zero passes and one failure. Load or setup errors, timeouts, crashes, unnamed failures, non-assertion failures and incomplete JUnit reports are inconclusive.

## Install dependencies

Use `--bun-install` only when the tests require Bun dependencies. The disposable checkout must contain `bun.lock` or `bun.lockb`; setup is rejected as inconclusive if neither exists. Installation uses the selected Bun executable with offline, frozen-lockfile and ignore-scripts options and the copyfile linker. Do not reuse `node_modules` from outside the checkout. A dependency installation failure is inconclusive.

Before an offline install, populate Bun's cache in the originating project with the same environment and lockfile.

See [Bun's test runner documentation](https://bun.sh/docs/test) and [test discovery documentation](https://bun.sh/docs/test/discovery).
