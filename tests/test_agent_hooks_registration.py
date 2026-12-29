import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EVENTS = (
    "PreToolUse",
    "PostToolUse",
    "UserPromptSubmit",
    "PermissionRequest",
    "PermissionDenied",
)


def render_template(state, data, path):
    return subprocess.check_output(
        [
            "chezmoi",
            "--config",
            ROOT / f"tests/chezmoi/{data}.toml",
            "--source",
            ROOT,
            "--persistent-state",
            Path(state) / "state.boltdb",
            "execute-template",
            "--file",
            ROOT / path,
        ],
        cwd=ROOT,
        text=True,
    )


def render(state, data, path):
    return json.loads(render_template(state, data, path))


def commands(config):
    """Maps each event to (matcher, if, command name) rows, with the install folder dropped."""
    table = {}
    for event in EVENTS:
        for group in config["hooks"].get(event, []):
            for hook in group["hooks"]:
                if hook["type"] != "command":
                    continue
                table.setdefault(event, []).append(
                    (
                        group.get("matcher"),
                        hook.get("if"),
                        hook["command"].rsplit("/", 1)[-1],
                    )
                )
    return table


@unittest.skipUnless(shutil.which("chezmoi"), "chezmoi is not installed")
class AgentHooksRegistrationTest(unittest.TestCase):
    def test_rendered_configs_register_the_hooks(self):
        combined = "^(Bash|mcp__.*)$"
        expected = {
            ("personal", "dot_claude/settings.json.tmpl"): {
                "PreToolUse": [
                    (combined, None, "agent-hooks pre-tool-use --steer-tools")
                ],
                "PostToolUse": [
                    (
                        "Bash",
                        "Bash(git worktree add *)",
                        "agent-hooks worktree-post-add",
                    ),
                    # One pattern per hook, so `git -C DIR worktree add` needs its own.
                    (
                        "Bash",
                        "Bash(git -C * worktree add *)",
                        "agent-hooks worktree-post-add",
                    ),
                ],
                "UserPromptSubmit": [(None, None, "agent-hooks reply-reminder")],
                "PermissionRequest": [
                    ("Bash", None, "agent-hooks autonomy-permission"),
                    ("*", None, "agent-hooks permission-log"),
                ],
                "PermissionDenied": [("*", None, "agent-hooks permission-log")],
            },
            ("work", "dot_claude/settings.json.tmpl"): {
                "PreToolUse": [
                    (
                        combined,
                        None,
                        "agent-hooks pre-tool-use --steer-tools"
                        " --require-draft --deny-force-push",
                    )
                ],
            },
            ("personal", "dot_codex/hooks.json.tmpl"): {
                "PostToolUse": [
                    (
                        "^Bash$",
                        None,
                        "agent-hooks watch-created-pr || echo "
                        """'{"systemMessage":"PR監視フックを起動できません。agent-hooks を更新してください。"}'""",
                    )
                ],
                "PreToolUse": [(combined, None, "agent-hooks pre-tool-use --codex")],
                "PermissionRequest": [
                    ("^Bash$", None, "agent-hooks permission-request")
                ],
            },
        }
        with tempfile.TemporaryDirectory() as state:
            for (data, path), events in expected.items():
                table = commands(render(state, data, path))
                for event, rows in events.items():
                    with self.subTest(data=data, path=path, event=event):
                        self.assertEqual(table.get(event), rows)
                if path.startswith("dot_codex"):
                    # Codex has no reply reminder, comment review or permission log.
                    self.assertEqual(
                        set(table), {"PreToolUse", "PostToolUse", "PermissionRequest"}
                    )

    def test_devin_keeps_user_settings_and_registers_hooks_once(self):
        with tempfile.TemporaryDirectory() as state:
            script = render_template(
                state,
                "personal",
                "private_dot_config/devin/modify_private_config.json.tmpl",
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

        self.assertIn("Read(.env)", result["permissions"]["ask"])
        self.assertIn("Exec(git tag --delete)", result["permissions"]["ask"])
        self.assertIn("Exec(gh pr review)", result["permissions"].get("deny", []))

        command = '"$HOME/.nix-profile/bin/agent-hooks" devin'
        self.assertIn(custom, result["hooks"]["PreToolUse"])
        for event, matcher, expected in [
            ("PreToolUse", "^(exec|mcp__.*)$", command + " || exit 2"),
            ("PostToolUse", "^exec$", command),
            ("PermissionRequest", "^exec$", command),
        ]:
            with self.subTest(event=event):
                group = result["hooks"][event][-1]
                self.assertEqual(group["matcher"], matcher)
                self.assertEqual(group["hooks"][0]["command"], expected)

    def test_claude_autonomy_send_bypasses_sandbox_only(self):
        with tempfile.TemporaryDirectory() as state:
            config = render(state, "personal", "dot_claude/settings.json.tmpl")
        excluded = config["sandbox"]["excludedCommands"]
        self.assertIn("harnexus autonomy send --request *", excluded)
        self.assertIn("harnexus autonomy status *", excluded)
        self.assertNotIn("harnexus autonomy stop *", excluded)
        self.assertNotIn("harnexus autonomy *", excluded)
        self.assertFalse(
            any(
                "harnexus autonomy send" in rule
                for rule in config["permissions"]["allow"]
            )
        )

    @unittest.skipUnless(shutil.which("agent-hooks"), "requires the full test shell")
    def test_created_pr_watch(self):
        pr = "https://github.com/example/project/pull/17"
        hint = f"hint: text\n    gh event listen --resource {pr}\n  - item"
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            config = render(home, "personal", "dot_codex/hooks.json.tmpl")
            hook = config["hooks"]["PostToolUse"][0]["hooks"][0]["command"]
            binary = home / ".nix-profile/bin/agent-hooks"
            binary.parent.mkdir(parents=True)
            binary.symlink_to(shutil.which("agent-hooks"))
            cli = home / ".local/bin/harnexus-crew"
            cli.parent.mkdir(parents=True)
            cli.write_text(
                '#!/bin/sh\nprintf "%s\\n" "$CODEX_THREAD_ID" "$@" >> "$HOME/call"\n'
                'printf "%s" "$REPLY_JSON"\nprintf "%s" "$ERR" >&2\nexit "$STATUS"\n'
            )
            cli.chmod(0o755)
            log = home / "call"

            def run(
                command="gh pr create",
                response=pr,
                thread="",
                reply="{}",
                status=0,
                err="",
            ):
                log.write_text("")
                event = dict(
                    session_id="worker",
                    tool_input=dict(command=command),
                    tool_response=response,
                )
                result = subprocess.run(
                    ["sh", "-c", hook],
                    env=dict(
                        os.environ,
                        HOME=folder,
                        CODEX_THREAD_ID=thread,
                        REPLY_JSON=reply,
                        STATUS=str(status),
                        ERR=err,
                    ),
                    input=json.dumps(event),
                    text=True,
                    capture_output=True,
                    check=True,
                )
                return log.read_text().splitlines(), json.loads(result.stdout or "null")

            call = ["worker", "watch", "--link", pr]
            for output in (pr, f"{hint}\n{pr}", f"{pr}\n{hint}"):
                self.assertEqual(
                    run("gh pr create --draft --title 'feat: a;b'", output),
                    (call, None),
                )
            for command in (
                "gh pr view",
                "gh pr create || echo fallback",
                "gh pr create --web",
                "gh pr create --dry-run",
            ):
                self.assertEqual(run(command), ([], None))
            for output in (f"already exists\n{pr}", f"{pr}\n{pr}"):
                self.assertEqual(run(response=output), ([], None))
            self.assertEqual(
                run(thread="env", reply='{"warning":"not linked"}'),
                (["env", "watch", "--link", pr], {"systemMessage": "not linked"}),
            )
            for reply, status in (("invalid JSON", 0), ("[]", 0), ("{}", 1)):
                args, message = run(reply=reply, status=status)
                self.assertEqual(args, call)
                self.assertIn(pr, message["systemMessage"])
            self.assertIn("failed", run(status=1, err="failed")[1]["systemMessage"])
            binary.unlink()
            self.assertIn("agent-hooks", run()[1]["systemMessage"])


if __name__ == "__main__":
    unittest.main()
