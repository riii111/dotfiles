#!/usr/bin/env python3
import json
import re
import sys


def created_pr(event):
    command = event.get("tool_input", {}).get("command", "")
    if not re.match(r"^\s*gh\s+pr\s+create(?:\s|$)", command):
        return None
    import shlex

    try:
        words = shlex.shlex(command, posix=True, punctuation_chars=";&|")
        words.whitespace_split = True
        if any(
            word in {"--dry-run", "--web", "-w"} or re.fullmatch(r"[;&|]+", word)
            for word in words
        ):
            return None
    except ValueError:
        return None
    # gh may print its event-listen hint before or after the created URL on the combined stream.
    output = event.get("tool_response")
    if isinstance(output, str):
        urls = []
        for line in output.strip().splitlines():
            if re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+/pull/[1-9]\d*", line):
                urls.append(line)
            elif line and not line.startswith(
                ("hint:", "    gh event listen ", "  - ")
            ):
                return None
        if len(urls) == 1:
            return urls[0]
    return None


def main():
    event = json.load(sys.stdin)
    url = created_pr(event)
    if not url:
        return
    import os
    import subprocess
    from pathlib import Path

    env = os.environ.copy()
    if not env.get("CODEX_THREAD_ID") and event.get("session_id"):
        env["CODEX_THREAD_ID"] = event["session_id"]
    try:
        result = subprocess.run(
            [Path.home() / ".local/bin/harnexus-crew", "watch", "--link", url],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        warning = json.loads(result.stdout).get("warning")
    except (OSError, subprocess.CalledProcessError, ValueError) as exc:
        warning = f"{url} の監視登録を確認できませんでした: {getattr(exc, 'stderr', '') or exc}"
    if warning:
        print(json.dumps({"systemMessage": warning}))


if __name__ == "__main__":
    main()
