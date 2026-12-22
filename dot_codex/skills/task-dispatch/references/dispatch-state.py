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


RESEARCH = Path(__file__).resolve().parents[2] / "task-worker/references/research.md"
KIND_MARKER = re.compile(r"(?:^|\s)種類=(\S+)")
REPO = r"[\w.-]+/[\w.-]+"


def task_id(key):
    if re.fullmatch(rf"gh:{REPO}#[1-9]\d*", key):
        return key[3:]
    if re.fullmatch(r"manual:[a-z0-9-]+", key):
        return key.replace(":", "/")
    raise ValueError("invalid item key")


def launch_request(item, facts, memo):
    task = task_id(item["key"])
    refs = []
    if "#" in task:
        refs.append("https://github.com/" + task.replace("#", "/issues/"))
    if facts["umbrella"] != "":
        parent = task_id("gh:" + facts["umbrella"])
        if parent != task:
            refs.append("https://github.com/" + parent.replace("#", "/issues/"))

    target = item.get("completion_target", "draft_pr")
    kind = item.get("kind", "implementation")
    if kind not in {"implementation", "research"} or target not in {
        "draft_pr",
        "implementation",
    }:
        raise ValueError("invalid kind or completion target")
    data = {
        "taskId": task,
        "projectId": facts["project_id"],
        "displayName": facts["display_name"],
        "completionTarget": "implementation" if kind == "research" else target,
    }
    note = next(
        r.get("note", "") for r in reversed(history(item)) if r["result"] == "planned"
    )
    stack = re.findall(r"(?:^|\s)積み先=(\S*)", note)
    handoff = facts.get("handoff") is True
    if handoff:
        if (
            stack
            or "引き継ぎ" not in note
            or not re.fullmatch(
                rf"https://github.com/{REPO}/pull/[1-9]\d*", item.get("pr", "")
            )
        ):
            raise ValueError("invalid handoff")
        refs.append(item["pr"])
    elif stack:
        repo = item.get("implementation_repo") or task.rpartition("#")[0]
        number = stack[0].removeprefix("#")
        if (
            len(stack) != 1
            or not re.fullmatch(REPO, repo)
            or not re.fullmatch("[1-9][0-9]*", number)
        ):
            raise ValueError("ambiguous stacking target")
        refs.append(f"https://github.com/{repo}/pull/{number}")
    if stack or handoff:
        data["startingBranch"] = facts["starting_branch"]
    elif "starting_branch" in facts:
        raise ValueError("unexpected starting branch")
    if memo.is_file():
        refs.append(str(memo))
    if not refs:
        raise ValueError("missing task reference")
    refs.append(str(Path(__file__).resolve().with_name("morning-result.md")))
    if kind == "research":
        refs.append(str(RESEARCH))
    if any(
        not isinstance(v, str) or not v.strip() or "\n" in v or "\r" in v
        for v in data.values()
    ):
        raise ValueError("invalid launch field")
    return {**data, "documentRefs": refs}


def previous_kind(item, path):
    failed = False
    batch = None
    for row in reversed(history(item)):
        if row["result"] == "launched":
            break
        if row["result"] != "continue_sent":
            # 旧記録は失敗の種別がないため、送達を確認できないものは除く。
            failed = row["result"] == "failed" and not row.get("note", "").startswith(
                ("照合", "起動")
            )
            batch = None
            continue
        # 同時刻に記録した複数の理由は1通なので、失敗は先頭の種類変更にも効く。
        if batch is not None and batch != row["date"]:
            failed = False
        batch = row["date"]
        marker = KIND_MARKER.search(row.get("note", ""))
        if marker and not failed:
            return marker.group(1)
    try:
        source = path.read_text()
    except FileNotFoundError:
        # 台帳外で起動したworkerには依頼ファイルがない。
        return "implementation"
    request = json.loads(source)
    refs = request["documentRefs"]
    if (
        request["taskId"] != task_id(item["key"])
        or not isinstance(refs, list)
        or not refs
        or not all(isinstance(ref, str) and ref for ref in refs)
    ):
        raise Unavailable("cannot identify launch request")
    return (
        "research"
        if any(ref.endswith("/task-worker/references/research.md") for ref in refs)
        else "implementation"
    )


def continue_decision(item, facts, last_kind):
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
    if kind not in {"implementation", "research"} or last_kind not in {
        "implementation",
        "research",
    }:
        raise ValueError("invalid kind")
    rows = history(item)
    launch = max(
        (i for i, r in enumerate(rows) if r["result"] == "launched"), default=-1
    )
    sent = [(i, r) for i, r in enumerate(rows) if r["result"] == "continue_sent"]
    markers = [(i, KIND_MARKER.search(r.get("note", ""))) for i, r in sent]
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


def run(item, request, last_kind):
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
        return continue_decision(item, facts, last_kind)
    if op == "continue":
        result = continue_decision(item, facts, last_kind)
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
        decisions = [continue_decision(item, entry, last_kind) for entry in reasons]
        if any(decision != "send" for decision in decisions):
            return decisions
        pairs = [(entry["reason"], entry["ref"]) for entry in reasons]
        if len(set(pairs)) != len(pairs):
            raise ValueError("duplicate continuation reason")
        for index, entry in enumerate(reasons):
            note = f"{entry['reason']} ref={entry['ref']}"
            if index == 0 and last_kind != item.get("kind", "implementation"):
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
        attempt(item, now, "failed", "起動：サンドボックス外の実行が未承認")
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
    root = args.item.absolute().parent.parent
    path = root / "requests" / (args.item.stem + ".json")
    response = {}
    op = request["operation"]
    facts = request.get("facts", {})
    if op in {"preview_continue", "continue", "prepare_continue"}:
        reasons = facts["reasons"] if op == "prepare_continue" else [facts]
        if any(r.get("turn") == "finished" for r in reasons):
            response["last_kind"] = previous_kind(item, path)
    result = run(item, request, response.get("last_kind"))
    if item == previous:
        if request["operation"] == "reconcile" and result == "changed":
            result = "unchanged"
        print(json.dumps({"result": result, **response}, ensure_ascii=False))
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
    if op == "prepare_launch":
        memo = root / "decisions" / (args.item.stem + ".md")
        legacy = memo.with_name(args.item.name + ".md")
        if legacy.is_file():
            if memo.is_file():
                raise ValueError("ambiguous decision memo")
            memo = legacy
        data = launch_request(item, facts, memo)
        path.parent.mkdir(exist_ok=True)
        atomic_write(path, json.dumps(data, ensure_ascii=False).encode(), 0o600)
        response["request"] = str(path)
    atomic_write(args.item, output, args.item.stat().st_mode & 0o777)
    print(json.dumps({"result": result, **response}, ensure_ascii=False))


def atomic_write(path, output, mode):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".dispatch-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(output)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(name, mode)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


if __name__ == "__main__":
    try:
        main()
    except (
        ValueError,
        TypeError,
        KeyError,
        OSError,
        subprocess.CalledProcessError,
    ) as exc:
        print(f"dispatch-state: {exc}", file=sys.stderr)
        sys.exit(1)
