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
        return "prompt"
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
        if not response["success"]:
            return
        command = event["tool_input"]["command"].split()
        if command[:3] != ["gh", "pr", "create"] or "--dry-run" in command:
            return
        # pr-wake は Devin に通知できないため、作成したセッションに確認を促す。
        if re.search(
            r"^https://github\.com/[\w.-]+/[\w.-]+/pull/[0-9]+$",
            response["output"],
            re.M,
        ):
            return {
                "hookSpecificOutput": {
                    "hookEventName": name,
                    "additionalContext": "Devin には pr-wake の通知が届きません。作成した PR の CI とレビュー指摘を gh-loupe で確認してください。",
                }
            }


if __name__ == "__main__":
    output = handle(json.load(sys.stdin))
    if output:
        print(json.dumps(output))
