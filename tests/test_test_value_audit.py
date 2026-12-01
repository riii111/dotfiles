# CI timing replay for the audit suite.
import fcntl
import importlib.util
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import suppress
from pathlib import Path


TRIAL = (
    Path(__file__).resolve().parents[1]
    / "dot_codex/skills/test-value-audit/scripts/trial.py"
)

CARGO = """
import fcntl
import json
import os
import subprocess
import sys
from pathlib import Path

assert sys.argv[1] == "test", sys.argv
with open(os.environ["TRIAL_CALLS"], "a") as calls:
    print(json.dumps({
        "value": Path("value.rs").read_text().strip(),
        "cwd": str(Path.cwd()),
        "args": sys.argv[2:],
        "git_env": [k for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE") if k in os.environ],
    }), file=calls)

if "TRIAL_LOCK" in os.environ:
    lock = Path(os.environ["TRIAL_LOCK"])
    with lock.open("w") as stream:
        fcntl.flock(stream, fcntl.LOCK_SH)
        child = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(40)"],
            pass_fds=(stream.fileno(),),
        )
        pending = lock.with_suffix(".pending")
        pending.write_text(str(os.getpgrp()))
        pending.replace(lock.with_suffix(".ready"))
        sys.exit(child.wait())

print("test result: ok. 2 passed; 0 failed;")
"""


class TrialOutputTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("trial", TRIAL)
        cls.trial = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.trial)
        cls.cargo_runner = cls.trial.load_runner("cargo")

    def test_quiet_output_records_failed_test_name(self):
        output = """
running 2 tests
. 1/2
checks::expects_42 --- FAILED

failures:

---- checks::expects_42 stdout ----

thread 'checks::expects_42' (123) panicked at src/lib.rs:8:19:
assertion failed

failures:
    checks::expects_42

test result: FAILED. 1 passed; 1 failed; 0 ignored; 0 measured; 0 filtered out
"""
        with tempfile.TemporaryDirectory() as temp:
            log = Path(temp) / "mutant.log"
            log.write_text(output)
            result = self.cargo_runner.parse(log, 101)
        self.assertEqual(result["status"], "tests-failed")
        self.assertEqual(result["failures"], ["checks::expects_42"])

    def test_doctest_compilation_error_is_inconclusive(self):
        output = """
test result: ok. 2 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out

   Doc-tests fixture

running 1 test
test src/lib.rs - (line 1) ... FAILED

failures:

---- src/lib.rs - (line 1) stdout ----
error[E0603]: function answer is private
Couldn't compile the test.

failures:
    src/lib.rs - (line 1)
test result: FAILED. 0 passed; 1 failed; 0 ignored; 0 measured; 0 filtered out
error: doctest failed
"""
        with tempfile.TemporaryDirectory() as temp:
            log = Path(temp) / "mutant.log"
            log.write_text(output)
            result = self.cargo_runner.parse(log, 101)
        self.assertEqual(result["status"], "inconclusive")

    def test_success_with_expected_panic_is_reused_after_json_round_trip(self):
        output = """
test expected_panic - should panic ... ok

successes:

---- expected_panic stdout ----

thread 'expected_panic' (123) panicked at src/lib.rs:12:23:
expected

successes:
    expected_panic

test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out
"""
        with tempfile.TemporaryDirectory() as temp:
            prior = Path(temp) / "prior"
            prior.mkdir()
            log = prior / "baseline.log"
            log.write_text(output)
            result = self.cargo_runner.parse(log, 0)
            result["log_sha256"] = self.trial.digest_file(log)
            conditions = {"command": ["cargo", "test"], "commit": "fixture"}
            (prior / "result.json").write_text(
                json.dumps({"execution_conditions": conditions, "baseline": result})
            )
            destination = prior.parent / log.name
            reused = self.trial.PreviousBatch(
                prior, conditions, self.cargo_runner
            ).copy_success(None, destination)
            self.assertIsNotNone(reused)
            self.assertEqual(reused["reused_from"], str(log))
            self.assertEqual(destination.read_bytes(), log.read_bytes())


class TrialCliTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()
        self.repo = self.temp / "repo"
        self.repo.mkdir()
        home = self.temp / "home"
        home.mkdir()
        tools = self.temp / "bin"
        tools.mkdir()
        cargo = tools / "cargo"
        cargo.write_text(f"#!{sys.executable}\n{CARGO}")
        cargo.chmod(0o755)
        self.calls = self.temp / "calls.jsonl"
        self.env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith(("GIT_", "CARGO_", "RUSTC", "RUSTUP_"))
        }
        self.env.update(
            HOME=str(home),
            GIT_CONFIG_NOSYSTEM="1",
            PATH=f"{tools}{os.pathsep}{os.environ.get('PATH', os.defpath)}",
            TMPDIR=str(self.temp),
            TRIAL_CALLS=str(self.calls),
        )

        self.git("init", "-q", "--initial-branch=trial-fixture")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.manifest = self.repo / "Cargo.toml"
        self.manifest.write_text('[package]\nname = "fixture"\nversion = "0.1.0"\n')
        external = self.temp / "outside.toml"
        external.write_text(self.manifest.read_text())
        (self.repo / "external.toml").symlink_to(external)
        (self.repo / "value.rs").write_text("42\n")
        (self.repo / "test.rs").write_text("fn check() {}\n")
        self.git("add", ".")
        self.git("commit", "-qm", "initial")
        self.base = self.git("rev-parse", "HEAD").strip()
        self.production = self.patch("value.rs", "41\n")
        self.test_patch = self.patch("test.rs", "#[test]\nfn check() {}\n")

    def git(self, *args):
        return subprocess.check_output(
            ["git", *args], cwd=self.repo, env=self.env, text=True
        )

    def patch(self, name, changed):
        file = self.repo / name
        original = file.read_text()
        file.write_text(changed)
        patch = self.temp / f"{name}.diff"
        patch.write_text(self.git("diff", "--", name))
        file.write_text(original)
        return patch

    def command(self, name, flags=(), *, focused=False):
        args = []
        if focused:
            options = self.temp / "focused.json"
            options.write_text(json.dumps(flags))
            args = ["--tests", str(self.test_patch), "--focused-args", str(options)]
            flags = ()
        return [
            sys.executable,
            str(TRIAL),
            "--mutation",
            str(self.production),
            "--out",
            str(self.temp / name),
            "--ref",
            self.base,
            "--timeout",
            "20",
            *args,
            "--",
            *flags,
        ]

    def run_trial(self, name, flags=(), *, focused=False, env=None, expected=0):
        proc = subprocess.run(
            self.command(name, flags, focused=focused),
            cwd=self.repo,
            env=self.env | (env or {}),
            capture_output=True,
            text=True,
            timeout=25,
        )
        self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
        return proc

    def cargo_calls(self):
        return [json.loads(line) for line in self.calls.read_text().splitlines()]

    def test_rejects_absolute_outward_and_symlinked_manifests(self):
        flags_to_reject = (
            ("--manifest-path", str(self.manifest)),
            ("--manifest-path=../../outside.toml",),
            ("--manifest-path", "external.toml"),
        )
        for index, flags in enumerate(flags_to_reject):
            for focused in (False, True):
                with self.subTest(flags=flags, focused=focused):
                    name = f"rejected-{index}-{focused}"
                    proc = self.run_trial(name, flags, focused=focused, expected=2)
                    report = self.temp / name / "result.json"
                    diagnostic = proc.stderr
                    if report.exists():
                        diagnostic += json.loads(report.read_text()).get("error", "")
                    self.assertIn("manifest", diagnostic)
                    self.assertFalse(self.calls.exists())

    def test_accepts_relative_manifests_for_regular_and_focused_commands(self):
        normal = ("--manifest-path", "./Cargo.toml")
        focused = ("--manifest-path=Cargo.toml",)
        self.run_trial("relative", normal)
        self.run_trial("relative-focused", focused, focused=True)
        calls = self.cargo_calls()
        self.assertEqual([call["value"] for call in calls], ["42", "41", "42", "41"])
        for call, expected in zip(calls, (normal, normal, focused, focused)):
            self.assertEqual(call["args"][-len(expected) :], list(expected))
            self.assertNotEqual(Path(call["cwd"]), self.repo)

    def test_local_git_environment_leaves_source_head_and_index_untouched(self):
        marker = self.repo / "marker"
        marker.write_text("new commit\n")
        self.git("add", "marker")
        self.git("commit", "-qm", "later than trial ref")
        marker.write_text("staged user edit\n")
        self.git("add", "marker")
        git_dir = self.repo / ".git"
        head = (git_dir / "HEAD").read_bytes()
        index = (git_dir / "index").read_bytes()
        self.run_trial(
            "git-env",
            env={
                "GIT_DIR": str(git_dir),
                "GIT_WORK_TREE": str(self.repo),
                "GIT_INDEX_FILE": str(git_dir / "index"),
            },
        )
        self.assertEqual((git_dir / "HEAD").read_bytes(), head)
        self.assertEqual((git_dir / "index").read_bytes(), index)
        self.assertEqual(marker.read_text(), "staged user edit\n")
        self.assertEqual([call["value"] for call in self.cargo_calls()], ["42", "41"])
        self.assertTrue(all(not call["git_env"] for call in self.cargo_calls()))

    def test_sigterm_stops_cargo_and_its_test_child(self):
        lock = self.temp / "test.lock"
        ready = lock.with_suffix(".ready")
        proc = subprocess.Popen(
            self.command("term"),
            cwd=self.repo,
            env=self.env | {"TRIAL_LOCK": str(lock)},
            stdout=subprocess.DEVNULL,
            start_new_session=True,
        )

        def lock_released():
            with lock.open("r") as stream:
                try:
                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return False
            return True

        try:
            deadline = time.monotonic() + 10
            while (
                not ready.exists()
                and proc.poll() is None
                and time.monotonic() < deadline
            ):
                time.sleep(0.01)
            self.assertTrue(ready.exists(), "cargo did not start a test subprocess")
            self.assertFalse(lock_released(), "child exited before SIGTERM")
            proc.terminate()
            proc.wait(timeout=10)
            deadline = time.monotonic() + 3
            while not lock_released() and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertTrue(lock_released(), "cargo or its test subprocess survived")
        finally:
            if ready.exists() and not lock_released():
                with suppress(ProcessLookupError):
                    os.killpg(int(ready.read_text()), signal.SIGKILL)
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
