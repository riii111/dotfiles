#!/usr/bin/env python3
"""Build an isolated Desk reservation snapshot from Crew observations."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def text(value):
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError("expected a nonempty string")
    return value


def count(value):
    if type(value) is not int or value < 0:
        raise ValueError("expected a nonnegative integer")
    return value


def build(data, root):
    plan = text(data["planId"])
    revision = text(data["planRevision"])
    slot = data["slot"]
    slot_id = text(slot["id"])
    text(slot["expiresAt"])
    running = count(slot["running"])
    used = count(slot["usedNotRunning"])
    candidates = []
    seen = set()
    common = None
    for source in data["candidates"]:
        key = text(source["key"])
        task_id = text(source["taskId"])
        match = re.fullmatch(
            r"gh:([a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+#[1-9][0-9]*)|manual:([a-z0-9-]+)",
            key,
        )
        if not match or task_id != (match[1] or f"manual/{match[2]}"):
            raise ValueError("key and taskId mismatch")
        request = {"kind": "candidate", "taskId": task_id, "slotId": slot_id}
        result = subprocess.run(
            [str(root / "bin/harnexus-crew"), "reservation-observe"],
            input=json.dumps(request),
            text=True,
            capture_output=True,
            check=True,
            env={
                "PATH": str(root / "bin") + os.pathsep + os.defpath,
                "HOME": str(root),
                "HARNEXUS_STATE_PATH": str(root / "host/threads.json"),
            },
        )
        candidate = json.loads(result.stdout)["candidate"]
        if candidate["taskId"] != task_id or candidate["slotId"] != slot_id:
            raise ValueError("candidate identity mismatch")
        identities = candidate["identities"]
        if not isinstance(identities, list) or not identities or key not in identities:
            raise ValueError("candidate identity unavailable")
        for identity in identities:
            identity = text(identity).lower()
            if identity in seen:
                raise ValueError("overlapping candidate identities")
            seen.add(identity)
        fields = (
            candidate["startsAt"],
            candidate["endsAt"],
            count(candidate["slotLimit"]),
            count(candidate["continuationLimit"]),
        )
        if common is not None and common != fields:
            raise ValueError("candidate slot mismatch")
        common = fields
        candidates.append(
            {
                "key": key,
                "taskId": task_id,
                "identities": identities,
                "task": text(source["task"]),
                "targets": source["targets"],
                "grant": {
                    "purpose": text(source["purpose"]),
                    "scope": text(source["scope"]),
                    "repositories": candidate["repositories"],
                    "issues": candidate["issues"],
                    "operations": candidate["operations"],
                },
            }
        )
    if common is None:
        raise ValueError("no candidates")
    starts, ends, limit, continuations = common
    if limit == 0 or running + used > limit:
        raise ValueError("invalid slot occupancy")
    return {
        "mode": "reservation",
        "planId": plan,
        "planRevision": revision,
        "slot": {
            "id": slot_id,
            "startsAt": starts,
            "endsAt": ends,
            "expiresAt": slot["expiresAt"],
            "limit": limit,
            "maxContinuations": continuations,
            "running": running,
            "usedNotRunning": used,
        },
        "candidates": candidates,
    }


def main():
    if len(sys.argv) != 3:
        raise ValueError("usage: reservation-plan.py STATE_DIR OUTPUT < INPUT")
    root = Path(sys.argv[1]).resolve(strict=True)
    allowed = (Path(tempfile.gettempdir()).resolve(), Path("/private/tmp").resolve())
    if (
        not root.is_dir()
        or not any(root != parent and root.is_relative_to(parent) for parent in allowed)
        or root.stat().st_uid != os.getuid()
        or root.stat().st_mode & 0o077
    ):
        raise ValueError("private temporary directory required")
    output = Path(sys.argv[2]).resolve()
    if not output.is_relative_to(root) or output == root:
        raise ValueError("output must be inside the isolated directory")
    snapshot = build(json.load(sys.stdin), root)
    encoded = (json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n").encode()
    fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as output:
        output.write(encoded)


if __name__ == "__main__":
    try:
        main()
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        subprocess.SubprocessError,
    ) as exc:
        print(f"reservation-plan: {exc}", file=sys.stderr)
        sys.exit(1)
