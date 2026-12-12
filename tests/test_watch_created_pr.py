import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


HOOK = (
    Path(__file__).resolve().parents[1]
    / "dot_codex/hooks/executable_watch-created-pr.py"
)
PR = "https://github.com/example/project/pull/17"


class CreatedPrTest(unittest.TestCase):
    def run_hook(self, command, response, cli_output="{}", exit_code=0):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            cli = home / ".local/bin/harnexus-crew"
            cli.parent.mkdir(parents=True)
            cli.write_text(
                '#!/bin/sh\nprintf "%s\\n" "$CODEX_THREAD_ID" "$@" > "$HOME/call"\n'
                + f"printf '%s\\n' '{cli_output}'\nexit {exit_code}\n"
            )
            cli.chmod(0o755)
            event = {
                "session_id": "worker",
                "tool_input": {"command": command},
                "tool_response": response,
            }
            result = subprocess.run(
                [sys.executable, HOOK],
                input=json.dumps(event),
                text=True,
                capture_output=True,
                check=True,
                env={**os.environ, "HOME": folder, "CODEX_THREAD_ID": ""},
            )
            call = home / "call"
            return call.read_text().splitlines() if call.exists() else [], result.stdout

    def test_created_pr_is_linked_to_the_worker(self):
        hint = (
            "hint: if you need to wait for this pull request to be reviewed\n    gh event listen --resource "
            + PR
        )
        for output in (PR, PR + "\n" + hint, hint + "\n" + PR):
            with self.subTest(output=output):
                self.assertEqual(
                    self.run_hook("gh pr create --draft", output),
                    (["worker", "watch", "--link", PR], ""),
                )

    def test_existing_pr_and_other_commands_do_not_claim_a_chat(self):
        for command, response in [
            ("gh pr create", "a pull request already exists:\n" + PR),
            ("gh pr view", PR),
            ("gh pr create || echo fallback", PR),
        ]:
            with self.subTest(command=command):
                self.assertEqual(self.run_hook(command, response), ([], ""))

    def test_warning_is_returned_to_the_session(self):
        call, output = self.run_hook(
            "gh pr create --draft", PR, cli_output='{"warning":"not linked"}'
        )
        self.assertEqual(call, ["worker", "watch", "--link", PR])
        self.assertEqual(json.loads(output), {"systemMessage": "not linked"})

    def test_failed_registration_is_reported(self):
        for cli_output, exit_code in [("invalid JSON", 0), ("{}", 1)]:
            with self.subTest(cli_output=cli_output, exit_code=exit_code):
                _, output = self.run_hook("gh pr create", PR, cli_output, exit_code)
                self.assertIn(PR, json.loads(output)["systemMessage"])
