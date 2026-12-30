#!/usr/bin/env python3
"""Keep a local hypothesis ledger and record up to three proposals per category per ISO week."""

import argparse
import datetime
import json
import os
import re
import sys
import tempfile
from collections import Counter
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
    if candidate.get("category", "product") not in ("product", "harness"):
        raise ValueError("invalid category")
    if "assessment" in candidate and not text(candidate["assessment"]):
        raise ValueError("assessment must be nonempty text")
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


def check_limits(ids, candidates):
    counts = Counter(candidates[key].get("category", "product") for key in ids)
    if any(count > 3 for count in counts.values()):
        raise ValueError("at most three proposals per category per week")


def validate_status(status):
    if not isinstance(status, dict):
        raise ValueError("expected status by workflow ID")
    for key, item in status.items():
        if (
            not text(key)
            or not isinstance(item, dict)
            or not all(
                text(item.get(field))
                for field in ("revision", "operation", "assessment", "source")
            )
        ):
            raise ValueError(
                "status needs ID, revision, operation, assessment and source"
            )


def status_changes(data, current):
    validate_status(current)
    previous = data.setdefault("status", {})
    changes = {}
    for key, item in current.items():
        prior = previous.get(key, {})
        if any(
            prior.get(field) != item[field]
            for field in ("revision", "operation", "assessment")
        ):
            changes[key] = item
    previous.update(current)
    return changes


def load(path):
    if not path.exists():
        return {"candidates": {}, "weeks": {}, "reported": {}}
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
            or len(set(ids)) != len(ids)
            or any(i not in data["candidates"] for i in ids)
        ):
            raise ValueError("invalid proposal history")
        check_limits(ids, data["candidates"])
    # 旧台帳には提案時の評価がないため、既出の候補は初回提案済みとして扱う。
    history = {key for ids in data["weeks"].values() for key in ids}
    if "reported" not in data:
        data["reported"] = {key: {"assessment": "initial"} for key in sorted(history)}
    reported = data["reported"]
    if (
        not isinstance(reported, dict)
        or set(reported) != history
        or any(
            not isinstance(item, dict) or not text(item.get("assessment"))
            for item in reported.values()
        )
    ):
        raise ValueError("invalid reported assessments")
    validate_status(data.get("status", {}))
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


def propose(data, week, ids):
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate proposal id")
    candidates = data["candidates"]
    prior = data["weeks"].get(week, [])
    reported = data["reported"]
    updates = []
    for key in ids:
        candidate = candidates.get(key)
        if candidate is None or candidate["check"] != "clear":
            raise ValueError(f"{key}: not cleared by duplicate check")
        evidence = candidate["evidence"]
        if not evidence or (
            candidate["origin"] != "owner"
            and len({item["occurrence"] for item in evidence}) < 2
        ):
            raise ValueError(f"{key}: insufficient independent evidence")
        assessment = candidate.get("assessment", "initial")
        if reported.get(key, {}).get("assessment") == assessment:
            continue
        updates.append(candidate)
        reported[key] = {"assessment": assessment, "evidence": evidence}
    combined = prior + [item["id"] for item in updates if item["id"] not in prior]
    check_limits(combined, candidates)
    data["weeks"][week] = combined
    return updates


def main():
    parser = argparse.ArgumentParser(
        description="Local ledger. Optional category (product by default, or harness) and stable assessment key (default initial). put reads one JSON object on stdin: id, hypothesis, falsification, origin (owner/logs), check (unknown/clear/duplicate/resolved/rejected), evidence [{occurrence, source}]; additional decision and cost fields are retained. show prints the ledger. propose returns only new or changed assessments, up to three distinct IDs per category per ISO week."
    )
    parser.add_argument("--ledger", required=True, type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("put")
    commands.add_parser("show")
    proposal = commands.add_parser("propose")
    proposal.add_argument("--week", required=True, type=week_key)
    proposal.add_argument(
        "--with-status",
        action="store_true",
        help="Read workflow status by ID (revision, operation, assessment, source) from stdin and return status changes and proposals together.",
    )
    proposal.add_argument("ids", nargs="*")
    args = parser.parse_args()
    try:
        data = load(args.ledger)
        if args.command == "put":
            candidate = json.load(sys.stdin)
            validate(candidate)
            previous = data["candidates"].get(candidate["id"])
            if previous and previous.get("category", "product") != candidate.get(
                "category", "product"
            ):
                raise ValueError("category cannot change")
            data["candidates"][candidate["id"]] = candidate
            save(args.ledger, data)
        elif args.command == "propose":
            updates = propose(data, args.week, args.ids)
            if args.with_status:
                updates = {
                    "status": status_changes(data, json.load(sys.stdin)),
                    "proposals": updates,
                }
            save(args.ledger, data)
            print(json.dumps(updates, ensure_ascii=False))
        else:
            print(json.dumps(data, ensure_ascii=False, indent=2))
    except (OSError, ValueError, TypeError, argparse.ArgumentTypeError) as exc:
        parser.exit(2, f"ledger: {exc}\n")


if __name__ == "__main__":
    main()
