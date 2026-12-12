#!/usr/bin/env python3

import argparse
import datetime
import fcntl
import json
import os
import sys
from pathlib import Path


FIELDS = ("case_id", "incident_id", "at", "cause", "action", "status", "evidence")


def validate(row):
    if not isinstance(row, dict) or set(row) != set(FIELDS):
        raise ValueError("expected exactly the agent-rework fields")
    if any(
        not isinstance(row[field], str) or not row[field].strip() for field in FIELDS
    ):
        raise ValueError("fields must be non-empty strings")
    try:
        parsed = datetime.datetime.strptime(row["at"], "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as error:
        raise ValueError("at must be a UTC timestamp to the second") from error
    if parsed.strftime("%Y-%m-%dT%H:%M:%SZ") != row["at"]:
        raise ValueError("at must be a UTC timestamp to the second")
    if row["status"] not in ("resolved", "unresolved"):
        raise ValueError("invalid status")
    return row


def record(path, observation):
    row = validate(observation)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    with os.fdopen(fd, "r+", encoding="utf-8") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        rows = [validate(json.loads(line)) for line in stream if line.strip()]
        seen = {}
        for old in rows:
            key = (old["case_id"], old["incident_id"], old["at"])
            if key in seen and seen[key] != old:
                raise ValueError("existing history contains conflicting observations")
            seen[key] = old
        matching = [
            old
            for old in rows
            if (old["case_id"], old["incident_id"])
            == (row["case_id"], row["incident_id"])
        ]
        if row in matching:
            return "unchanged"
        if matching:
            latest = max(matching, key=lambda old: old["at"])
            if row["at"] <= latest["at"]:
                raise ValueError("observation conflicts with existing history")
            if all(
                row[field] == latest[field]
                for field in ("cause", "action", "status", "evidence")
            ):
                return "unchanged"
        stream.seek(0, os.SEEK_END)
        if stream.tell():
            stream.seek(stream.tell() - 1)
            if stream.read(1) != "\n":
                raise ValueError("input does not end with a newline")
        stream.seek(0, os.SEEK_END)
        stream.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
        return "recorded"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, type=Path)
    args = parser.parse_args()
    try:
        print(record(args.input, json.load(sys.stdin)))
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"record-rework: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
