import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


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
        previous = {
            "matcher": "^exec$",
            "hooks": [
                {
                    "type": "command",
                    "timeout": 5,
                    "command": '"$HOME/.nix-profile/bin/python3" -I "$HOME/.config/devin/agent_hook.py"',
                }
            ],
        }
        result = modify(
            {
                "read_config_from": {"claude": True, "cursor": False},
                "permissions": {"ask": ["Read(.env)"]},
                "hooks": {"PreToolUse": [custom], "PermissionRequest": [previous]},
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

        self.assertNotIn(previous, result["hooks"]["PermissionRequest"])
        for event in ("PreToolUse", "PostToolUse", "PermissionRequest"):
            self.assertIn(
                'agent-hooks" devin', result["hooks"][event][-1]["hooks"][0]["command"]
            )
