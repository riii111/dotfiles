# Rust and Cargo

Cargo is the default runner. Omit `--runner` to keep existing Rust invocations unchanged. `--runner cargo` is also supported.

## Investigate the contract

Use ytakano's [Rust test audit at revision 9692ab77](https://raw.githubusercontent.com/ytakano/rust_skills/9692ab77d916cb5aeb7f190651b76861c8a876f0/skills/rust-coverage-meaningful-tests/SKILL.md) as the Rust investigation procedure. Read the pinned file from an available local checkout or the link. Apply the replay, deletion and reporting instructions in the [common skill](../SKILL.md). Leave Clippy to project CI.

If the pinned source is unavailable, report that limitation and proceed from the repository's public contract, implementation, coverage and existing tests. When available, use `cargo-mutants` to try generated mutations.

## Replay a regression

Work at the root of the Rust repository. Record the commit and select the existing unit and integration targets that could catch the change. Use a separate directory for each case:

- `production.diff` introduces the suspected regression.
- `tests.diff` optionally adds the proposed check.
- `focused-args.json` optionally selects the Cargo targets containing the new checks. Use a JSON array, for example `["--locked", "--offline", "--test", "cli", "reports_missing_input"]`. Include any needed package and feature options.

Pass the path to this skill's runner and use a fresh output directory:

```sh
python3 <skill>/scripts/trial.py --ref HEAD --batch cases/files cases/checks --out run-1 -- --locked --offline --lib --test cli
```

Paths passed to Cargo's `--manifest-path` must refer to a manifest inside the disposable checkout and be relative to its root. Without this option, run against a commit with a root `Cargo.toml`.

For a single patch, use `--mutation bug.diff` in place of `--batch ...`. A single run compares two stages. To test an added assertion separately, add `--tests check.diff --focused-args focused-args.json`.
