---
name: test-value-audit
description: Audit Rust, Bun, and Kotlin tests for regressions they would miss, and evaluate proposed test removals. Use when a test suite needs stronger behavioral evidence or when apparently redundant cases need a deletion decision.
---

# Test value audit

Cargo is the default runner. Follow the [Rust guide](references/rust.md) for Cargo, the [Bun guide](references/bun.md) for `--runner bun`, or the [Kotlin guide](references/kotlin.md) for `--runner gradle`.

## 1. Investigate the contract

Use the runner-specific guide for the investigation procedure. Identify a plausible regression, a concrete input and what the user or caller would observe. Treat coverage as a way to locate behavior worth investigating. For a regression that needs a different change, prepare a small production patch against the audited commit.

## 2. Replay a regression

Work at the repository root. Record the commit and select the existing unit, integration and end-to-end targets that could catch the change. Use a separate directory for each case:

- `production.diff` introduces the suspected regression.
- `tests.diff` optionally adds the proposed check.
- `focused-args.json` optionally selects the runner targets containing the new checks. Use a JSON array of arguments accepted by that runner.

Use the runner-specific guide to select existing and added test targets, then pass the path to this skill's runner and use a fresh output directory.

The batch runs the existing suite on the unchanged commit and on each mutation. When a case includes a test patch, it also runs the new check on the original and mutated code. A confirmed miss requires both existing runs to pass, the new check to pass on the original, and the intended assertion to fail on the mutation. Look at the failing assertion and its diagnostic. An unrelated failure, build error, timeout or empty selection gives insufficient evidence.

For a single patch, use `--mutation bug.diff` in place of `--batch ...`. A single run compares two stages. To test an added assertion separately, add `--tests check.diff --focused-args focused-args.json`.

## 3. Reuse successful runs when revising assertions

Repeat the batch with `--reuse-from run-1 --out run-2`. Only broad stages with matching execution conditions, matching production inputs and verified success logs are eligible. Both runs of the added checks always execute. Inspect `result.json` and the per-case reports and logs in the output. A copied log records its origin in `reused_from`.

Name external files that influence the test with repeated `--input FILE` options on both invocations. For tests that depend on changing services, other untracked state or timing that needs a fresh measurement, run without reuse.

## 4. Decide and report

Before removing or combining cases, select an input and expected result from a case that would disappear and identify a realistic regression. Consider how each case reaches the behavior and under what configuration. Run the relevant tests before and after the proposed change on the original implementation; if either fails, hold the comparison. Replay the same mutation against both versions and inspect the assertion and diagnostic:

- If the original case fails for the intended reason and the remaining tests pass, report the lost guarantee and its user-visible effect.
- If both fail for the intended reason, identify the remaining assertion and do not require restoring the removed case for that regression.
- If the original case does not catch it, investigate the existing gap.

A build error, timeout, empty selection or unrelated failure is not detection. A deletion recommendation without a replay must distinguish its evidence from what remains unverified. Keep distinct guarantees; one replay does not prove equivalence for untried regressions.

Open the report with the total test-code change if the recommendations are adopted, for example `+30 / -450 lines (estimated)`. Show additions and deletions separately. Count shared edits once and exclude production mutations and trial-only patches. Use the test diff when available, label estimates, and mark an unknown count explicitly. If the recommendations have already been applied, label the measured total as actual.

State which code and test layers you inspected and which you actually exercised. Use a table with these columns and one row per actionable finding:

- **Domain** names the business or product area in the project's own terms.
- **Behavior** names the specific operation or rule within that area.
- **Next action** uses one short label in the report's language (e.g., 追加・強化・統合・削除・要調査).
  Append the signed net change in executed cases only when known and nonzero (e.g., `追加（+1）`, `統合（−19）`).
- **Potential regression** states which input triggers an incorrect outcome and what the user or caller would observe.
- **Evidence** points to the assertion or trial log that supports that consequence.

Below the table, give proposed and actual deletion totals separately, in test lines and executed cases. Count parameterized inputs individually and exclude moved or reformatted lines.
