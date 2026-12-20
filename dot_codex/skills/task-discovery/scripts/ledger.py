#!/usr/bin/env python3
"""Keep a local hypothesis ledger and record at most three proposals per ISO week."""

import argparse
import datetime
import json
import os
import re
import tempfile
from pathlib import Path


def text(value):
    return isinstance(value, str) and bool(value.strip())


def validate(candidate):
    if not isinstance(candidate, dict):
        raise ValueError("candidate must be an object")
    for key in ("id", "hypothesis", "falsification"):
        if not text(candidate.get(key)):
            raise ValueError(f"{key} must be nonempty text")
    if candidate.get("origin") not in ("owner", "logs"):
        raise ValueError("origin must be owner or logs")
    if candidate.get("check") not in (
        "unknown",
        "clear",
        "duplicate",
        "resolved",
        "rejected",
    ):
        raise ValueError("invalid check")
    evidence = candidate.get("evidence")
    if not isinstance(evidence, list):
        raise ValueError("evidence must be a list")
    for item in evidence:
        if not isinstance(item, dict) or not all(
            text(item.get(k)) for k in ("occurrence", "source")
        ):
            raise ValueError("evidence needs occurrence and source")


def week_key(value):
    try:
        if re.fullmatch(r"[0-9]{4}-W[0-9]{2}", value) is None:
            raise ValueError
        year, week = value.split("-W")
        datetime.date.fromisocalendar(int(year), int(week), 1)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "week must be an ISO week, e.g. 2026-W51"
        ) from exc
    return value


def load(path):
    if not path.exists():
        return {"candidates": {}, "weeks": {}}
    data = json.loads(path.read_text())
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("candidates"), dict)
        or not isinstance(data.get("weeks"), dict)
    ):
        raise ValueError("invalid ledger")
    for key, candidate in data["candidates"].items():
        validate(candidate)
        if key != candidate["id"]:
            raise ValueError("candidate id mismatch")
    for week, ids in data["weeks"].items():
        week_key(week)
        if (
            not isinstance(ids, list)
            or len(ids) > 3
            or len(set(ids)) != len(ids)
            or any(i not in data["candidates"] for i in ids)
        ):
            raise ValueError("invalid proposal history")
    return data


def save(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".ledger-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as out:
            json.dump(data, out, ensure_ascii=False, indent=2)
            out.write("\n")
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def main():
    parser = argparse.ArgumentParser(
        description="Local ledger. put reads one JSON object on stdin: id, hypothesis, falsification, origin (owner/logs), check (unknown/clear/duplicate/resolved/rejected), evidence [{occurrence, source}]; additional decision and cost fields are retained. show prints the ledger. propose records IDs for an ISO week; reusing an ID does not consume another slot."
    )
    parser.add_argument("--ledger", required=True, type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("put")
    commands.add_parser("show")
    proposal = commands.add_parser("propose")
    proposal.add_argument("--week", required=True, type=week_key)
    proposal.add_argument("ids", nargs="*")
    args = parser.parse_args()
    try:
        data = load(args.ledger)
        if args.command == "put":
            import sys

            candidate = json.load(sys.stdin)
            validate(candidate)
            data["candidates"][candidate["id"]] = candidate
            save(args.ledger, data)
        elif args.command == "propose":
            if len(set(args.ids)) != len(args.ids):
                raise ValueError("duplicate proposal id")
            prior = data["weeks"].get(args.week, [])
            combined = prior + [key for key in args.ids if key not in prior]
            if len(combined) > 3:
                raise ValueError("at most three proposals per week")
            for key in args.ids:
                candidate = data["candidates"].get(key)
                if candidate is None or candidate["check"] != "clear":
                    raise ValueError(f"{key}: not cleared by duplicate check")
                evidence = candidate["evidence"]
                if not evidence or (
                    candidate["origin"] != "owner"
                    and len({item["occurrence"] for item in evidence}) < 2
                ):
                    raise ValueError(f"{key}: insufficient independent evidence")
            data["weeks"][args.week] = combined
            save(args.ledger, data)
            print(
                json.dumps(
                    [data["candidates"][key] for key in args.ids], ensure_ascii=False
                )
            )
        else:
            print(json.dumps(data, ensure_ascii=False, indent=2))
    except (OSError, ValueError, TypeError, argparse.ArgumentTypeError) as exc:
        parser.exit(2, f"ledger: {exc}\n")


if __name__ == "__main__":
    main()
