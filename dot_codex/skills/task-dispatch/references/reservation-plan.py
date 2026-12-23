#!/usr/bin/env python3
"""Build an isolated Desk reservation snapshot from Crew observations."""

import json
import os
import subprocess
import sys


def text(value):
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError("expected a nonempty string")
    return value


def count(value):
    if type(value) is not int or value < 0:
        raise ValueError("expected a nonnegative integer")
    return value


def build(data):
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
        request = {"kind": "candidate", "taskId": task_id, "slotId": slot_id}
        result = subprocess.run(
            ["harnexus-crew", "reservation-observe"],
            input=json.dumps(request),
            text=True,
            capture_output=True,
            check=True,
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
    if len(sys.argv) != 2:
        raise ValueError("usage: reservation-plan.py OUTPUT < INPUT")
    snapshot = build(json.load(sys.stdin))
    encoded = (json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n").encode()
    fd = os.open(sys.argv[1], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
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
