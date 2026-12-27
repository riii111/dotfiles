#!/usr/bin/env -S python3 -I
"""Check one command against the installed Cloud policy without executing it."""

import json
import shlex
import subprocess
import sys
from pathlib import Path


def main(args):
    if not args:
        sys.exit("usage: check PROGRAM [ARG ...]")
    root = Path(__file__).resolve().parent
    policy = subprocess.check_output(
        ["codex", "execpolicy", "check", "--rules", root / "command-constraints.rules", "--", *args],
        text=True,
    )
    response = subprocess.check_output(
        [root / "hooks/agent-hooks", "pre-tool-use", "--codex"],
        input=json.dumps(
            {
                "hook_event_name": "PreToolUse",
                "cwd": str(Path.cwd()),
                "tool_name": "Bash",
                "tool_input": {"command": shlex.join(args)},
            }
        ),
        text=True,
    )
    rule = json.loads(policy).get("decision")
    hook = json.loads(response or "{}").get("hookSpecificOutput", {})
    decision = hook.get("permissionDecision")
    print(f"rules: {rule or 'unmatched'}, hook: {decision or 'unmatched'}")
    if reason := hook.get("permissionDecisionReason"):
        print(reason)
    if rule == "forbidden" or decision == "deny":
        sys.exit(2)
    if rule not in (None, "allow") or decision not in (None, "allow"):
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1:])
