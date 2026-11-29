"""Run Rust test commands and interpret Cargo's test output."""

import os
from pathlib import Path
import re


setup = None


def command(flags):
    return ["cargo", "test", "--no-fail-fast", "--target-dir", "../target", *flags]


def verify_manifest(tree, command_args):
    # Cargo resolves this option in the checkout and stops parsing its flags at --.
    args = iter(command_args[2:])
    manifest = Path("Cargo.toml")
    for arg in args:
        if arg == "--":
            break
        if arg == "--manifest-path":
            manifest = Path(next(args, ""))
        elif arg.startswith("--manifest-path="):
            manifest = Path(arg.partition("=")[2])
        else:
            continue
        if manifest.is_absolute():
            raise ValueError("use a checkout-relative --manifest-path")
    path = (tree / manifest).resolve()
    if not path.is_relative_to(tree.resolve()) or not path.is_file():
        raise ValueError(
            f"manifest must be a file in the disposable checkout: {manifest}"
        )


def run(tree, command_args, log, timeout, run_process):
    verify_manifest(tree, command_args)
    with log.open("wb") as stream:
        code = run_process(
            tree,
            command_args,
            stream,
            timeout,
            extra_env={
                "CARGO_TERM_COLOR": "never",
                "RUST_BACKTRACE": "0",
                "INSTA_UPDATE": "no",
                "CARGO_BUILD_BUILD_DIR": str(tree.parent / "target"),
            },
        )
    return parse(log, code)


def parse(log, code):
    output = log.read_text(errors="replace")
    if code is None:
        return {"status": "timeout", "log": log.name}

    summaries = re.findall(
        r"^test result: (?:ok|FAILED)\. (\d+) passed; (\d+) failed;", output, re.M
    )
    passed = sum(int(ok) for ok, _ in summaries)
    failed = sum(int(bad) for _, bad in summaries)
    failures = [
        name if name else terse_name
        for name, terse_name in re.findall(
            r"^(?:test (.+?) \.\.\. |(.+?) --- )FAILED$", output, re.M
        )
    ]
    panics = re.findall(
        r"^thread '([^']+)'(?: \(\d+\))? panicked at ([^\n]+)", output, re.M
    )
    if code == 0 and passed and not failed:
        status = "passed"
    elif (
        code
        and failed
        and failures
        and not (
            "error: doctest failed" in output
            and "Couldn't compile the test." in output.splitlines()
        )
    ):
        status = "tests-failed"
    else:
        status = "inconclusive"
    return {
        "status": status,
        "exit": code,
        "passed": passed,
        "failed": failed,
        "failures": failures,
        "panic_sites": [list(site) for site in panics],
        "log": log.name,
    }


def evidence(log):
    return {"log_sha256": log}


def tool_inputs(temp):
    cargo_home = Path(os.environ.get("CARGO_HOME", Path.home() / ".cargo"))
    rustup_home = Path(os.environ.get("RUSTUP_HOME", Path.home() / ".rustup"))
    config_dirs = [cargo_home, *(p / ".cargo" for p in (temp, *temp.parents))]
    configs = [p / name for p in config_dirs for name in ("config", "config.toml")]
    configs.append(rustup_home / "settings.toml")

    tools = ["cargo", "rustc", "git"]
    for variable in ("RUSTC", "RUSTC_WRAPPER", "RUSTC_WORKSPACE_WRAPPER"):
        if os.environ.get(variable):
            tools.append(os.environ[variable])
    versions = [("cargo", "-Vv"), ("rustc", "-vV")]
    return tools, configs, versions
