---
name: test-value-audit
description: Audit Rust tests for regressions they would miss, and evaluate proposed test removals. Use when a test suite needs stronger behavioral evidence or when apparently redundant cases need a deletion decision.
---

# Test value audit

## 1. Investigate the contract

Use ytakano's [Rust test audit at revision 9692ab77](https://raw.githubusercontent.com/ytakano/rust_skills/9692ab77d916cb5aeb7f190651b76861c8a876f0/skills/rust-coverage-meaningful-tests/SKILL.md) as the investigation procedure. Read the pinned file from an available local checkout or the link. Apply the replay, deletion and reporting instructions below; leave Clippy to project CI.

If the pinned source is unavailable, report that limitation and proceed from the repository's public contract, implementation, coverage and existing tests. Identify a plausible regression, a concrete input and what the caller would observe. Treat coverage as a way to locate behavior worth investigating. When available, use cargo-mutants to try generated mutations. For a regression that needs a different change, prepare a small production patch against the audited commit.

## 2. Replay a regression

Work at the root of the Rust repository. Record the commit and select the existing unit and integration targets that could catch the change. Use a separate directory for each case:

- `production.diff` introduces the suspected regression.
- `tests.diff` optionally adds the proposed check.
- `focused-args.json` optionally selects the Cargo targets containing the new checks. Use a JSON array, for example `["--locked", "--offline", "--test", "cli", "reports_missing_input"]`. Include any needed package and feature options.

Pass the path to this skill's runner and use a fresh output directory:

```bash
python3 <skill>/scripts/trial.py --ref HEAD --batch cases/files cases/checks --out run-1 -- --locked --offline --lib --test cli
```

The batch runs the existing suite on the unchanged commit and on each mutation. When a case includes a test patch, it also runs the new check on the original and mutated code. A confirmed miss requires both existing runs to pass, the new check to pass on the original, and the intended assertion to fail on the mutation. Look at the failing assertion and its diagnostic. An unrelated failure, build error, timeout or empty selection gives insufficient evidence.

Paths passed to Cargo's `--manifest-path` must refer to a manifest inside the disposable checkout and be relative to its root. Without this option, run against a commit with a root `Cargo.toml`. For a single patch, use `--mutation bug.diff` in place of `--batch ...`. A single run compares two stages; to test an added assertion separately, add `--tests check.diff --focused-args focused-args.json`.

## 3. Reuse successful runs when revising assertions

Repeat the batch with `--reuse-from run-1 --out run-2`. Only broad stages with matching execution conditions, matching production inputs and verified success logs are eligible. Both runs of the added checks always execute. Inspect `result.json` and the per-case reports and logs in the output. A copied log records its origin in `reused_from`.

Name external files that influence the test with repeated `--input FILE` options on both invocations. For tests that depend on changing services, other untracked state or timing that needs a fresh measurement, run without reuse.

## 4. Decide and report

Before removing or combining cases, identify a realistic regression that only one case could catch. Consider how each reaches the behavior and under what configuration. Keep distinct guarantees. To confirm a removal, replay the same mutation after removing the case and identify the remaining assertion that catches it.

State which code and test layers you inspected and which you actually exercised. Report actionable findings in a table:

- **Target** identifies the behavior or test.
- **Potential regression** states which input triggers an incorrect outcome and what the user or caller would observe.
- **Result** gives the next action: strengthen, combine, remove or investigate.
- **Evidence** points to the assertion or trial log that supports that consequence.

Below the table, give proposed and actual deletion totals separately, in test lines and executed cases. Count parameterized inputs individually and exclude moved or reformatted lines.
