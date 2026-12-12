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
        for name in ("items", "requests"):
            if name in entries:
                path = root / name
                if path.is_symlink() or next(path.iterdir(), None) is not None:
                    return f"review: inspect dispatch {name}"
    except OSError as error:
        return f"review: {error}"
    return "clear"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unscheduled", action="store_true")
    result = check(Path.home() / "agent-desk", parser.parse_args().unscheduled)
    print(result)
    raise SystemExit(result != "clear")
