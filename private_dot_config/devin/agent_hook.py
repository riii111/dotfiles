import json
import os
import re
import subprocess
import sys
from pathlib import Path

HOME = Path.home()


def agent_hooks(event, *args):
    result = subprocess.run(
        [HOME / ".nix-profile/bin/agent-hooks", *args],
        input=json.dumps(event),
        text=True,
        stdout=subprocess.PIPE,
        check=True,
    )
    return json.loads(result.stdout or "{}")


def prefix_decision(command):
    # execpolicy は argv を受け取るため、シェルによる解釈が必要な入力は承認しない。
    if not re.fullmatch(r"[a-zA-Z0-9_./:@%+,= -]+", command) or not command.strip():
        return None
    rules = HOME / ".codex/rules"
    result = subprocess.run(
        [
            "codex",
            "execpolicy",
            "check",
            "-r",
            rules / "default.rules",
            "-r",
            rules / "command-constraints.rules",
            "--",
            *command.split(),
        ],
        text=True,
        stdout=subprocess.PIPE,
        check=True,
    )
    return json.loads(result.stdout).get("decision")


def handle(event):
    name = event["hook_event_name"]
    if event["tool_name"] == "exec":
        event["tool_name"] = "Bash"
    event["cwd"] = event.get("cwd") or os.getcwd()
    if name == "PreToolUse":
        result = agent_hooks(event, "pre-tool-use", "--codex")
        verdict = result.get("hookSpecificOutput", {})
        if verdict.get("permissionDecision") in ("deny", "ask"):
            return {"decision": "block", "reason": verdict["permissionDecisionReason"]}
    elif name == "PermissionRequest":
        result = agent_hooks(event, "permission-request")
        verdict = result.get("hookSpecificOutput", {}).get("decision", {})
        if verdict.get("behavior") == "deny":
            return {"decision": "block", "reason": verdict["message"]}
        policy = prefix_decision(event["tool_input"]["command"])
        if policy == "forbidden":
            return {"decision": "block", "reason": "Codex execpolicy"}
        if policy == "allow" or (not policy and verdict.get("behavior") == "allow"):
            return {"decision": "approve"}
    elif name == "PostToolUse":
        response = event["tool_response"]
        if response["success"]:
            event["tool_response"] = response["output"]
            # Devin のセッション ID を Codex の通知先として登録しない。
            event.pop("session_id", None)
            os.environ.pop("CODEX_THREAD_ID", None)
            return agent_hooks(event, "watch-created-pr")


if __name__ == "__main__":
    output = handle(json.load(sys.stdin))
    if output:
        print(json.dumps(output))
