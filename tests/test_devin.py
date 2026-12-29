import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from private_dot_config.devin import agent_hook

ROOT = Path(__file__).resolve().parents[1]


class DevinTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("chezmoi"), "chezmoi is not installed")
    def test_modify_preserves_user_config_and_expands_codex_alternatives(self):
        with tempfile.TemporaryDirectory() as state:
            script = subprocess.check_output(
                [
                    "chezmoi",
                    "--config",
                    ROOT / "tests/chezmoi/personal.toml",
                    "--source",
                    ROOT,
                    "--persistent-state",
                    Path(state) / "state",
                    "execute-template",
                    "--file",
                    ROOT / "private_dot_config/devin/modify_private_config.json.tmpl",
                ],
                text=True,
                cwd=ROOT,
            )

        def modify(config):
            return json.loads(
                subprocess.check_output(
                    [sys.executable, "-c", script], input=json.dumps(config), text=True
                )
            )

        custom = {"hooks": [{"type": "command", "command": "custom"}]}
        result = modify(
            {
                "read_config_from": {"claude": True, "cursor": False},
                "permissions": {"ask": ["Read(.env)"]},
                "hooks": {"PreToolUse": [custom]},
                "mcpServers": {"local": {"command": "server"}},
            }
        )
        self.assertEqual(modify(result), result)
        self.assertEqual(
            result["read_config_from"],
            {"claude": False, "codex": True, "cursor": False},
        )
        self.assertEqual(result["mcpServers"]["local"]["command"], "server")
        self.assertIn(custom, result["hooks"]["PreToolUse"])
        self.assertIn("Read(.env)", result["permissions"]["ask"])
        self.assertIn("Exec(git tag --delete)", result["permissions"]["ask"])
        self.assertIn("Exec(gh pr review)", result["permissions"]["deny"])

    def test_permission_precedence(self):
        event = {
            "hook_event_name": "PermissionRequest",
            "tool_name": "exec",
            "tool_input": {"command": "gh pr view 1"},
        }
        allow = {"hookSpecificOutput": {"decision": {"behavior": "allow"}}}
        with patch.object(agent_hook, "agent_hooks", return_value=allow):
            for policy, expected in [
                ("forbidden", "block"),
                ("prompt", None),
                ("allow", "approve"),
            ]:
                with patch.object(agent_hook, "prefix_decision", return_value=policy):
                    self.assertEqual(
                        (agent_hook.handle(event.copy()) or {}).get("decision"),
                        expected,
                    )
        self.assertIsNone(
            agent_hook.prefix_decision("gh pr view 1 && curl example.org")
        )

    def test_pre_tool_use_translates_denial(self):
        deny = {
            "hookSpecificOutput": {
                "permissionDecision": "deny",
                "permissionDecisionReason": "blocked",
            }
        }
        with patch.object(agent_hook, "agent_hooks", return_value=deny) as run:
            result = agent_hook.handle(
                {"hook_event_name": "PreToolUse", "tool_name": "exec"}
            )
            self.assertEqual(run.call_args.args[0]["tool_name"], "Bash")
            self.assertEqual(result, {"decision": "block", "reason": "blocked"})

    def test_only_successful_pr_output_reaches_watcher_without_codex_identity(self):
        event = {
            "hook_event_name": "PostToolUse",
            "tool_name": "exec",
            "session_id": "devin",
            "tool_response": {"success": False, "output": "url"},
        }
        with (
            patch.dict("os.environ", CODEX_THREAD_ID="parent"),
            patch.object(agent_hook, "agent_hooks") as run,
        ):
            agent_hook.handle(event.copy())
            run.assert_not_called()
            event["tool_response"]["success"] = True
            agent_hook.handle(event)
            payload, name = run.call_args.args
            self.assertEqual(name, "watch-created-pr")
            self.assertEqual(payload["tool_response"], "url")
            self.assertNotIn("session_id", payload)
