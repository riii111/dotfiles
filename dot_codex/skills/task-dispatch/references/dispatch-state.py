"""Apply observed dispatch facts to one ledger item; never contact external services."""

import argparse
import copy
import datetime as dt
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path


class Unavailable(ValueError):
    pass


def timestamp(value):
    result = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.utcoffset() is None:
        raise ValueError("timestamp must have an offset")
    return result


def attempt(item, now, result, note=None):
    row = {"date": now, "result": result}
    if note:
        row["note"] = note
    item.setdefault("attempts", []).append(row)


def status(item, target, now, reason):
    old = item["status"]
    if old != target:
        item["status"] = target
        attempt(item, now, "status", f"{old}→{target}: {reason}")


def required(facts, key, allowed):
    value = facts.get(key)
    if value not in allowed:
        raise Unavailable(f"{key} is unavailable or invalid")
    return value


def reconcile(item, facts, now):
    current = item["status"]
    if current == "done":
        return "unchanged"
    issue = required(facts, "issue", {"open", "closed", "none"})
    # PR discovery is supplied only after both source and implementation repositories
    # were checked, and after excluding PRs archived from a manual handoff.
    if current in {"running", "needs_decision"} and not item.get("pr"):
        found = facts.get("discovered_pr")
        if not isinstance(found, str):
            raise Unavailable("PR discovery is unavailable")
        if found:
            item["pr"] = found
    if issue == "closed":
        status(item, "done", now, "Issue close")
        return "changed"
    pr = required(facts, "pr", {"open", "closed", "merged", "none"})
    if bool(item.get("pr")) != (pr != "none"):
        raise Unavailable("PR observation does not match ledger")
    if pr == "merged":
        status(item, "done", now, "PR merge")
    elif current in {"running", "review_ready"} and pr == "closed":
        status(item, "needs_decision", now, "PR close")
    elif current in {"running", "needs_decision"} and pr == "open":
        status(item, "review_ready", now, f"PR {item['pr']}")
    elif current == "running" and not item.get("worker_thread"):
        state = required(facts, "launch_state", {"launched", "pending", "absent"})
        if state == "launched":
            thread = facts.get("worker_thread")
            if not isinstance(thread, str) or not thread:
                raise Unavailable("worker thread is unavailable")
            item["worker_thread"] = thread
            attempt(item, now, "launched", thread)
        elif state == "pending":
            item["next_action"] = "Appで起動結果を確認する"
            status(item, "needs_decision", now, "起動結果不明")
        else:
            status(item, "ready", now, "起動記録なし")
    elif current == "running":
        turn = required(
            facts,
            "turn",
            {
                "active",
                "research",
                "question",
                "implementation",
                "notification",
                "stopped",
            },
        )
        if turn in {"research", "question", "implementation", "notification"}:
            if turn == "research" and item.get("kind", "implementation") != "research":
                raise ValueError("research result for implementation item")
            if (
                turn == "implementation"
                and item.get("completion_target") != "implementation"
            ):
                raise ValueError("implementation completion target required")
            detail = facts.get("detail")
            if not isinstance(detail, str) or not detail.strip() or "\n" in detail:
                raise Unavailable("decision detail is unavailable")
            item["question" if turn == "question" else "next_action"] = detail
            status(item, "needs_decision", now, turn)
        elif turn == "stopped":
            return "stopped"
    elif current == "needs_decision" and item.get("worker_thread"):
        resumed = required(facts, "resumed", {"yes", "no"})
        if resumed == "yes":
            status(item, "running", now, "本人の回答で再開")
    return "changed"


def history(item):
    rows = item.get("attempts", [])
    if not isinstance(rows, list):
        raise ValueError("invalid attempts")
    return rows


def approvals(item):
    planned = False
    approved = False
    for row in history(item):
        result = row["result"]
        if result == "planned":
            planned = True
        elif result in {"launch_requested", "plan_cancelled", "failed"}:
            planned = False
        if result == "approved":
            approved = True
        elif result == "approval_revoked":
            approved = False
        elif result == "status":
            note = row.get("note", "")
            match = re.match(r"[^→]+→([^:：]+)[:：]", note)
            if not match:
                raise Unavailable("cannot interpret status history")
            if match[1].strip() != "ready":
                approved = False
    return {"unused_plan": planned, "approved": approved}


def continue_decision(item, facts):
    reason = required(facts, "reason", {"resume", "stopped"})
    ref = facts.get("ref")
    if not isinstance(ref, str) or any(c.isspace() for c in ref):
        raise ValueError("ref must be a string without whitespace")
    turn = required(facts, "turn", {"active", "finished"})
    if turn == "active":
        return "wait"
    limit = facts.get("max_continues")
    if type(limit) is not int or limit < 0:
        raise ValueError("invalid max_continues")
    kind = item.get("kind", "implementation")
    last_kind = required(facts, "last_kind", {"implementation", "research"})
    if kind not in {"implementation", "research"}:
        raise ValueError("invalid kind")
    rows = history(item)
    launch = max(
        (i for i, r in enumerate(rows) if r["result"] == "launched"), default=-1
    )
    sent = [(i, r) for i, r in enumerate(rows) if r["result"] == "continue_sent"]
    markers = [
        (i, re.search(r"(?:^|\s)種類=(\S+)", r.get("note", ""))) for i, r in sent
    ]
    markers = [(i, match.group(1)) for i, match in markers if match]
    boundary, recorded_kind = markers[-1] if markers else (-1, None)
    # A failed delivery may leave last_kind unchanged even though the send was recorded.
    if last_kind != kind and not (boundary > launch and recorded_kind == kind):
        relevant = []
    else:
        relevant = [(i, r) for i, r in sent if i >= boundary]

    def parse(row):
        m = re.match(r"^(resume|stopped) ref=(\S*)(?:\s|$)", row.get("note", ""))
        if not m:
            raise Unavailable("cannot interpret continue history")
        return m.group(1), m.group(2)

    matches = [(i, r) for i, r in relevant if parse(r) == (reason, ref)]
    if matches:
        ended = timestamp(facts["turn_ended_at"])
        sent_at = timestamp(matches[-1][1]["date"])
        return "no_progress" if ended > sent_at else "confirm_delivery"
    if sum(1 for i, r in relevant if i > launch and parse(r)[0] == reason) >= limit:
        return "limit"
    return "send"


def run(item, request):
    now = request["now"]
    timestamp(now)
    op = request["operation"]
    facts = request.get("facts", {})
    if op == "reconcile":
        return reconcile(item, facts, now)
    if op == "approval":
        return approvals(item)
    if op == "handoff":
        requested = required(
            facts, "request", {"explicit", "automatic", "cancelled", "unknown"}
        )
        current = required(
            facts, "current", {"blocked", "active", "resolved", "unknown"}
        )
        included = facts.get("included_today")
        if type(included) is not bool:
            raise Unavailable("today's report membership is unavailable")
        if (
            included
            or requested in {"automatic", "cancelled"}
            or current in {"active", "resolved"}
        ):
            return {"include": False}
        actor = facts.get("actor")
        action = facts.get("action")
        if any(
            not isinstance(value, str) or not value.strip() or "\n" in value
            for value in (actor, action)
        ):
            raise Unavailable("handoff actor and action are unavailable")
        return {
            "include": True,
            "uncertain": requested == "unknown" or current == "unknown",
            "actor": actor,
            "action": action,
        }
    if op == "preview_continue":
        return continue_decision(item, facts)
    if op == "continue":
        result = continue_decision(item, facts)
        if result in {"no_progress", "confirm_delivery", "limit"}:
            detail = facts.get("detail")
            if not isinstance(detail, str) or not detail.strip() or "\n" in detail:
                raise Unavailable("next action is unavailable")
            item["next_action"] = detail
            status(item, "needs_decision", now, result)
        return result
    if op == "prepare_continue":
        if facts.get("autonomy_clear") is not True or facts.get("eligible") is not True:
            raise Unavailable("continuation eligibility or autonomy lookup unavailable")
        reasons = facts.get("reasons")
        if not isinstance(reasons, list) or not reasons:
            raise ValueError("continuation reasons required")
        if len({entry.get("last_kind") for entry in reasons}) != 1:
            raise ValueError("inconsistent last kind")
        decisions = [continue_decision(item, entry) for entry in reasons]
        if any(decision != "send" for decision in decisions):
            return decisions
        pairs = [(entry["reason"], entry["ref"]) for entry in reasons]
        if len(set(pairs)) != len(pairs):
            raise ValueError("duplicate continuation reason")
        for index, entry in enumerate(reasons):
            note = f"{entry['reason']} ref={entry['ref']}"
            if index == 0 and entry["last_kind"] != item.get("kind", "implementation"):
                note += f" 種類={item.get('kind', 'implementation')}"
            attempt(item, now, "continue_sent", note)
        return decisions
    if op == "exclude":
        if facts.get("delegated") is not True:
            raise Unavailable("delegation must be confirmed")
        state = approvals(item)
        if state["unused_plan"]:
            attempt(item, now, "plan_cancelled", "自律委任")
        if state["approved"]:
            attempt(item, now, "approval_revoked", "自律委任")
        return state
    if op == "prepare_launch":
        if (
            facts.get("autonomy_clear") is not True
            or facts.get("checks_passed") is not True
        ):
            raise Unavailable("launch checks or autonomy lookup unavailable")
        if not all(approvals(item).values()):
            raise ValueError("unused plan and valid approval required")
        handoff = facts.get("handoff") is True
        if item["status"] != ("review_ready" if handoff else "ready") or item.get(
            "worker_thread"
        ):
            raise ValueError("item cannot be launched")
        item["status"] = "running"
        attempt(item, now, "launch_requested")
        return "prepared"
    if op == "launch_denied":
        rows = history(item)
        if (
            item["status"] != "running"
            or item.get("worker_thread")
            or not rows
            or rows[-1]["result"] != "launch_requested"
            or rows[-1]["date"] != facts["requested_at"]
        ):
            raise ValueError("no matching launch request")
        # Crewに起動記録がないと次の照合でreadyに戻るため、本人の確認を待つ。
        attempt(item, now, "failed", "サンドボックス外の起動が未承認")
        item["next_action"] = "Appで起動結果と承認状況を確認する"
        # 返事なしの自動承認は朝の報告に載らないため、次の予定で聞く。
        approval = next((r for r in reversed(rows) if r["result"] == "approved"), {})
        if approval.get("note") == "返事なし":
            item["question"] = (
                "起動が未承認です。Appで未起動と承認状況を確認後、改めて起動を依頼しますか？"
                " 未確認なら保留を推奨します。"
            )
        status(item, "needs_decision", now, "起動未承認")
        return "needs_decision"
    raise ValueError("unknown operation")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("item", type=Path)
    args = parser.parse_args()
    request = json.load(sys.stdin)
    original = args.item.read_bytes()
    item = json.loads(
        subprocess.run(
            ["yq", "-o=json", ".", str(args.item)], check=True, capture_output=True
        ).stdout
    )
    if not isinstance(item, dict) or not isinstance(item.get("status"), str):
        raise ValueError("invalid item")
    previous = copy.deepcopy(item)
    result = run(item, request)
    if item == previous:
        if request["operation"] == "reconcile" and result == "changed":
            result = "unchanged"
        print(json.dumps({"result": result}, ensure_ascii=False))
        return
    output = subprocess.run(
        ["yq", "-p=json", "-o=yaml", "."],
        input=json.dumps(item, ensure_ascii=False).encode(),
        check=True,
        capture_output=True,
    ).stdout
    if args.item.read_bytes() != original:
        raise ValueError("item changed while processing")
    if (
        json.loads(
            subprocess.run(
                ["yq", "-p=yaml", "-o=json", "."],
                input=output,
                check=True,
                capture_output=True,
            ).stdout
        )
        != item
    ):
        raise ValueError("item conversion changed values")
    fd, name = tempfile.mkstemp(dir=args.item.parent, prefix=".dispatch-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(output)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(name, args.item.stat().st_mode & 0o777)
        os.replace(name, args.item)
    finally:
        if os.path.exists(name):
            os.unlink(name)
    print(json.dumps({"result": result}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as exc:
        print(f"dispatch-state: {exc}", file=sys.stderr)
        sys.exit(1)
