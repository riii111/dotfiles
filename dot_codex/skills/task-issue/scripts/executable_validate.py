#!/usr/bin/env python3
import argparse
import json
import re
import sys
from pathlib import Path


PARENT_ONLY = re.compile(
    r"(?i)^(?:(?:親|parent)\s*[:：]?\s*)?"
    r"(?:#[0-9]+|[\w.-]+/[\w.-]+#[0-9]+|"
    r"https://github\.com/[\w.-]+/[\w.-]+/issues/[0-9]+|"
    r"\[[^\]]+\]\(https://github\.com/[\w.-]+/[\w.-]+/issues/[0-9]+\))$"
)
EXPECTED = re.compile(r"^([\w.-]+/[\w.-]+)#([1-9][0-9]*)$")


def check_draft(title, body):
    first = next((line.strip() for line in body.splitlines() if line.strip()), "")
    first = re.sub(r"^#{1,6}\s+", "", first).strip()
    first = first.replace("**", "").strip()
    if first == title.strip() and first:
        print("warning: 本文の冒頭が題名の反復です", file=sys.stderr)
    if PARENT_ONLY.fullmatch(first):
        print("warning: 本文の冒頭が親参照だけです", file=sys.stderr)


def check_parent(data, expected):
    if not isinstance(data, dict) or data.get("schemaVersion") != 1:
        raise ValueError("unsupported relations response")
    payload = data.get("data")
    if not isinstance(payload, dict) or "parent" not in payload:
        raise ValueError("missing parent in relations response")
    parent = payload["parent"]
    if parent is not None:
        if not isinstance(parent, dict):
            raise ValueError("invalid parent")
        repo, number = parent.get("repository"), parent.get("number")
        if not isinstance(repo, str) or type(number) is not int or number < 1:
            raise ValueError("invalid parent identity")
        actual = f"{repo}#{number}"
    else:
        actual = "none"
    if actual.lower() != expected.lower():
        raise ValueError(f"parent mismatch: expected {expected}, got {actual}")
    print(f"parent verified: {actual}")


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    draft = commands.add_parser("draft")
    draft.add_argument("--title", required=True)
    draft.add_argument("--body-file", required=True)
    parent = commands.add_parser("parent")
    parent.add_argument("--relations-file", required=True)
    parent.add_argument("--expected-parent", required=True)
    args = parser.parse_args()
    try:
        if args.command == "draft":
            check_draft(args.title, Path(args.body_file).read_text(encoding="utf-8"))
        else:
            if args.expected_parent != "none" and not EXPECTED.fullmatch(
                args.expected_parent
            ):
                raise ValueError("expected parent must be OWNER/REPO#NUMBER or none")
            check_parent(
                json.loads(Path(args.relations_file).read_text(encoding="utf-8")),
                args.expected_parent,
            )
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
