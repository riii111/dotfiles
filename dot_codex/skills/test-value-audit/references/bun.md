# Bun

`trial.py` defaults to Cargo. To use Bun, pass `--runner bun`. Before choosing a mutation, compare the public contract, caller, implementation and existing tests. Coverage can help locate behavior to investigate.

After `--`, pass one or more relative test file paths and optionally `-t` or `--test-name-pattern` with its value.

```sh
python3 <skill>/scripts/trial.py --runner bun --batch cases/read-error --out results -- ./src/foo.test.ts
```

The runner requires explicit test file paths; it does not use Bun automatic discovery. This keeps the selected tests inside the disposable checkout. Absolute paths, paths outside the checkout and other Bun flags are rejected.

## Select tests

`-t` filters test names within the selected files.

For a single added check, `focused-args.json` can select the file and test name:

```json
["./src/foo.test.ts", "-t", "reports a read error"]
```

## Interpret results

The runner writes each stage's JUnit report to `<stage>.xml` and checks the counts in JUnit against Bun's stdout summary. A stage passes only when at least one test passed and none failed.

A test failure is evidence only when the counts match and JUnit contains a named `AssertionError`. The failure can be the only completed test, with zero passes and one failure. Load, setup, hook, worker or spawn errors, timeouts, crashes, unnamed failures, non-assertion failures and incomplete JUnit reports are inconclusive.

## Install dependencies

Use `--bun-install` only when the tests require Bun dependencies. It installs into the disposable checkout with the selected Bun executable and `bun.lock`, using offline, frozen-lockfile and ignore-scripts options with the copyfile linker. Do not reuse `node_modules` from outside the checkout. A dependency installation failure is inconclusive.

See [Bun's test runner documentation](https://bun.sh/docs/test) and [test discovery documentation](https://bun.sh/docs/test/discovery).
