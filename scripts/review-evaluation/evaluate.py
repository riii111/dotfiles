#!/usr/bin/env python3
"""Prepare blind review trials and summarize independently assigned scores."""

import argparse
import json
import itertools
import math
import random
import re
import secrets
import subprocess
import sys
from pathlib import Path


def read(path):
    return json.loads(Path(path).read_text())


def write(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def prepare(args):
    case = read(args.case)
    if args.rounds < 6 or args.rounds % 6:
        raise ValueError("rounds must be a positive multiple of six")
    for name in ("base", "head"):
        sha = case[name]
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise ValueError(f"{name} must be a full SHA")
        subprocess.run(
            ["git", "-C", args.repo, "cat-file", "-e", sha + "^{commit}"], check=True
        )
    subprocess.run(
        [
            "git",
            "-C",
            args.repo,
            "merge-base",
            "--is-ancestor",
            case["base"],
            case["head"],
        ],
        check=True,
    )
    diff = subprocess.check_output(
        [
            "git",
            "-C",
            args.repo,
            "diff",
            case["base"],
            case["head"],
            "--",
            *case["paths"],
        ],
        text=True,
    )
    if not diff:
        raise ValueError("selected diff is empty")
    out = Path(args.output)
    out.mkdir(mode=0o700)
    (out / "diff.patch").write_text(diff)
    rng = random.Random(args.seed)
    orders = list(itertools.permutations("ABD")) * (args.rounds // 6)
    rng.shuffle(orders)
    trials = []
    for round_number, order in enumerate(orders, 1):
        for position, condition in enumerate(order, 1):
            trials.append(
                {
                    "id": secrets.token_hex(12),
                    "round": round_number,
                    "position": position,
                    "condition": condition,
                }
            )
    write(
        out / "private-plan.json",
        {
            "case": case["id"],
            "base": case["base"],
            "head": case["head"],
            "model": args.model,
            "budget": args.budget,
            "seed": args.seed,
            "trials": trials,
        },
    )
    write(
        out / "private-metrics.json",
        [
            {
                "id": trial["id"],
                "reviewers": [
                    {"seconds": None, "tokens": None}
                    for _ in range(2 if trial["condition"] == "D" else 1)
                ],
            }
            for trial in trials
        ],
    )
    print(f"Prepared {len(trials)} trials in {out}")


def blind(args):
    plan = read(args.plan)
    out = Path(args.output)
    out.mkdir(mode=0o700)
    order = list(plan["trials"])
    random.SystemRandom().shuffle(order)
    for trial in order:
        source = Path(args.answers) / (trial["id"] + ".txt")
        (out / source.name).write_text(source.read_text())
    write(
        out / "score-template.json",
        [
            {
                "id": trial["id"],
                "improvement": None,
                "bug": None,
                "false_positives": None,
                "repeat_after_fix": None,
            }
            for trial in order
        ],
    )


def summarize(args):
    grouped = {condition: [] for condition in "ABD"}
    cases = {condition: set() for condition in "ABD"}
    details = []
    settings = None
    for plan_path, scores_path, metrics_path in args.input:
        plan = read(plan_path)
        current_settings = (plan["model"], plan["budget"])
        if settings is not None and settings != current_settings:
            raise ValueError("all plans must use the same model and budget")
        settings = current_settings
        scores = read(scores_path)
        metrics = read(metrics_path)
        by_id = {score["id"]: score for score in scores}
        measurements = {item["id"]: item for item in metrics}
        trial_ids = {trial["id"] for trial in plan["trials"]}
        if len(by_id) != len(scores) or set(by_id) != trial_ids:
            raise ValueError("scores must contain every trial ID exactly once")
        if len(measurements) != len(metrics) or set(measurements) != trial_ids:
            raise ValueError("metrics must contain every trial ID exactly once")
        for trial in plan["trials"]:
            reviewers = measurements[trial["id"]]["reviewers"]
            if len(reviewers) != (2 if trial["condition"] == "D" else 1):
                raise ValueError("D needs two reviewer measurements; A and B need one")
            for key in ("seconds", "tokens"):
                values = [reviewer[key] for reviewer in reviewers]
                if any(
                    value is not None
                    and (
                        type(value) not in (int, float)
                        or not math.isfinite(value)
                        or value < 0
                    )
                    for value in values
                ):
                    raise ValueError(f"{key} must be a nonnegative number or null")
                by_id[trial["id"]][key] = None if None in values else sum(values)
        if plan["case"] in {item["case"] for item in details}:
            raise ValueError("combine repeated runs for a case before summarizing")
        details.append(
            {
                "case": plan["case"],
                "base": plan["base"],
                "head": plan["head"],
                "results": results(plan["trials"], by_id),
            }
        )
        for trial in plan["trials"]:
            grouped[trial["condition"]].append(by_id[trial["id"]])
            cases[trial["condition"]].add(plan["case"])
    totals = summarize_rows(grouped, cases)
    print(
        json.dumps(
            {"cases": details, "totals": totals},
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
        )
    )


def results(trials, by_id):
    grouped = {
        condition: [
            by_id[trial["id"]] for trial in trials if trial["condition"] == condition
        ]
        for condition in "ABD"
    }
    return summarize_rows(
        grouped,
        {condition: {1} if rows else set() for condition, rows in grouped.items()},
    )


def summarize_rows(grouped, cases):
    output = []
    for condition in "ABD":
        rows = grouped[condition]
        entry = {
            "condition": condition,
            "cases": len(cases[condition]),
            "trials": len(rows),
        }
        for key in ("improvement", "bug"):
            values = [row[key] for row in rows]
            if any(value is not None and type(value) is not bool for value in values):
                raise ValueError(f"{key} must be true, false or null")
            entry[key] = {
                "detected": values.count(True),
                "measured": sum(value is not None for value in values),
            }
        for key in ("false_positives", "repeat_after_fix", "seconds", "tokens"):
            values = [row[key] for row in rows]
            if any(
                value is not None
                and (
                    type(value) not in (int, float)
                    or not math.isfinite(value)
                    or value < 0
                )
                for value in values
            ):
                raise ValueError(f"{key} must be a nonnegative number or null")
            known = [value for value in values if value is not None]
            entry[key] = {
                "total": sum(known) if known else None,
                "measured": len(known),
            }
        entry["both_detected"] = sum(
            row["improvement"] is True and row["bug"] is True for row in rows
        )
        entry["improvement_with_bug_missed"] = sum(
            row["improvement"] is True and row["bug"] is False for row in rows
        )
        output.append(entry)
    return output


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(required=True)
    command = commands.add_parser("prepare")
    for option in ("case", "repo", "output", "model", "budget"):
        command.add_argument("--" + option, required=True)
    command.add_argument("--rounds", type=int, required=True)
    command.add_argument("--seed", type=int, required=True)
    command.set_defaults(run=prepare)
    command = commands.add_parser("blind")
    for option in ("plan", "answers", "output"):
        command.add_argument("--" + option, required=True)
    command.set_defaults(run=blind)
    command = commands.add_parser("summarize")
    command.add_argument(
        "--input",
        nargs=3,
        action="append",
        metavar=("PLAN", "SCORES", "METRICS"),
        required=True,
    )
    command.set_defaults(run=summarize)
    args = parser.parse_args()
    try:
        args.run(args)
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as error:
        print(f"review-evaluation: {error}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
