"""Check the exceptional case of an explicitly unscheduled local assignment."""

import argparse
from pathlib import Path


def check(root: Path, unscheduled: bool) -> str:
    if not unscheduled:
        return "review: no explicit exclusion from scheduled dispatch"
    try:
        entries = {entry.name for entry in root.iterdir()}
        if entries.intersection({"config.yaml", ".lock"}):
            return "review: inspect dispatch configuration or active run"
        records = False
        for name in ("items", "requests"):
            if name in entries:
                path = root / name
                if path.is_symlink():
                    return f"review: unexpected symlink in {name}"
                if next(path.iterdir(), None) is not None:
                    records = True
    except OSError as error:
        return f"review: {error}"
    return "inspect-records" if records else "clear"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unscheduled", action="store_true")
    result = check(Path.home() / "agent-desk", parser.parse_args().unscheduled)
    print(result)
    raise SystemExit(result != "clear")
