"""Validate purpose selections against the eligible, priority-ordered candidates."""

import json
import sys


def select(data):
    candidates = data["candidates"]
    limit = data["limit"]
    if not isinstance(candidates, list) or type(limit) is not int or limit < 0:
        raise ValueError("invalid candidates or limit")
    keys = set()
    purposes = set()
    for candidate in candidates:
        key = candidate["key"]
        purpose = candidate["purpose"]
        if not isinstance(key, str) or not key or key in keys:
            raise ValueError("invalid or duplicate key")
        if not isinstance(purpose, str) or not purpose:
            raise ValueError("invalid purpose")
        keys.add(key)
        purposes.add(purpose)

    selection = data.get("selection")
    if selection is None:
        selected = []
        for candidate in candidates:
            if (
                len(selected) == limit
                or candidate["purpose"] != candidates[0]["purpose"]
            ):
                break
            selected.append(candidate)
    else:
        groups = selection.get("purposes", [])
        items = selection.get("keys", [])
        count = selection.get("count")
        if not isinstance(groups, list) or not isinstance(items, list):
            raise ValueError("invalid selection")
        if any(not isinstance(x, str) for x in groups + items):
            raise ValueError("invalid selection")
        if len(groups) != len(set(groups)) or len(items) != len(set(items)):
            raise ValueError("duplicate selection")
        if (
            not (groups or items)
            or not set(groups) <= purposes
            or not set(items) <= keys
        ):
            raise ValueError("unknown or empty selection")
        if type(count) is not int or count < 0:
            raise ValueError("selection count required")
        selected = [
            c for c in candidates if c["purpose"] in groups or c["key"] in items
        ]
        if len(selected) != count:
            raise ValueError("selection count mismatch")
        if count > limit:
            raise ValueError("selection exceeds limit")
    return {"selected": [c["key"] for c in selected]}


def main():
    try:
        result = select(json.load(sys.stdin))
    except (ValueError, KeyError, TypeError) as exc:
        print(f"dispatch-purpose: {exc}", file=sys.stderr)
        sys.exit(1)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
