import argparse
import json
import os
import shlex
import signal
import subprocess
import sys
from pathlib import Path


def rpc(server, request_id, method, params):
    request = {"id": request_id, "method": method, "params": params}
    print(json.dumps(request), file=server.stdin, flush=True)
    for line in server.stdout:
        response = json.loads(line)
        if response.get("id") != request_id or "method" in response:
            continue
        if "error" in response:
            raise RuntimeError(f"{method}: {response['error']}")
        return response["result"]
    raise RuntimeError(f"codex app-server stopped during {method}")


def inventory(server, project, path, hooks):
    result = rpc(server, 2, "hooks/list", {"cwds": [project]})
    (entry,) = result["data"]
    if entry["errors"]:
        raise RuntimeError(f"hooks/list: {entry['errors']}")

    # Never approve project, plugin or unrelated user hooks returned in the same inventory.
    state = {}
    for event, groups in hooks.items():
        group = groups[0]
        handler = group["hooks"][0]
        name = event[0].lower() + event[1:]
        matches = [
            h for h in entry["hooks"]
            if h["source"] == "user" and h["sourcePath"] == str(path)
            and h["eventName"] == name and h["handlerType"] == "command"
            and h["command"] == handler["command"] and h["matcher"] == group["matcher"]
            and h["timeoutSec"] == handler["timeout"] and not h["async"] and h["enabled"]
        ]
        if len(matches) != 1 or not matches[0]["currentHash"]:
            raise RuntimeError(f"expected one enabled {event} command from {path}")
        hook = matches[0]
        state[hook["key"]] = (hook["currentHash"], hook["trustStatus"])
    if len(state) != len(hooks):
        raise RuntimeError("duplicate hook key")
    return state


def configure(path, project, hooks, verify=False):
    with subprocess.Popen(
        ["codex", "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        text=True, env={**os.environ, "CODEX_HOME": str(path.parent)},
    ) as server:
        try:
            rpc(server, 1, "initialize", {
                "clientInfo": {"name": "dotfiles-cloud-setup", "version": "1"},
                "capabilities": {"experimentalApi": True},
            })
            print('{"method":"initialized"}', file=server.stdin, flush=True)
            state = inventory(server, project, path, hooks)
            updates = {
                key: {"trusted_hash": digest}
                for key, (digest, status) in state.items() if status != "trusted"
            }
            if updates:
                if verify:
                    raise RuntimeError("hooks/list did not confirm trusted hooks after restart")
                rpc(server, 3, "config/batchWrite", {
                    "edits": [{"keyPath": "hooks.state", "value": updates, "mergeStrategy": "upsert"}],
                    "reloadUserConfig": True,
                })
        finally:
            server.terminate()
            try:
                server.wait(timeout=3)
            except subprocess.TimeoutExpired:
                server.kill()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("target", type=Path)
    parser.add_argument("--trust-only", action="store_true")
    args = parser.parse_args()
    current = Path.home() / ".local/share/dotfiles-cloud/current"
    path = Path.home().resolve() / ".codex/hooks.json"
    binary = shlex.quote(str(current / "hooks/agent-hooks"))
    hooks = {}
    for event, matcher, command, timeout in (
        ("SessionStart", "^(startup|resume)$", shlex.quote(str(current / "refresh.sh")), 120),
        ("PreToolUse", "^(Bash|mcp__.*)$", f"{binary} pre-tool-use --codex", 30),
        ("PermissionRequest", "^Bash$", f"{binary} permission-request", 5),
    ):
        hooks[event] = [
            {"matcher": matcher, "hooks": [{"type": "command", "command": command, "timeout": timeout}]}
        ]
    settings = {"hooks": hooks}
    if not args.trust_only:
        with args.target.open("x") as output:
            print(json.dumps(settings, indent=2), file=output)
        return

    project = str(args.target.resolve(strict=True))
    if json.loads(path.read_text()) != settings:
        raise RuntimeError(f"{path} differs from the expected Cloud hooks")
    configure(path, project, hooks)
    configure(path, project, hooks, verify=True)
    print("Codex CLI: SessionStart, PreToolUse and PermissionRequest trusted")


def timed_out(signum, frame):
    raise TimeoutError("timed out waiting for codex app-server")


if __name__ == "__main__":
    signal.signal(signal.SIGALRM, timed_out)
    signal.alarm(60)
    try:
        main()
    except (OSError, ValueError, KeyError, RuntimeError) as error:
        sys.exit(f"codex-cloud-setup: {error}")
