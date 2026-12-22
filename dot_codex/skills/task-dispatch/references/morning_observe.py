"""Resolve report items against the ledger, Crew and current GitHub data."""

import datetime as dt
import json
import os
import re
import subprocess
from pathlib import Path

import morning_delivery

KEY = re.compile(
    r"(?:gh:[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+#[1-9][0-9]*|manual:[a-z0-9-]+)\Z", re.ASCII
)
PR = re.compile(
    r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/pull/[1-9][0-9]*\Z", re.ASCII
)
SHA = re.compile(r"[0-9a-f]{40}\Z", re.ASCII)


class ReviewUnavailable(ValueError):
    def __init__(self, reviewer=None):
        self.reviewer = reviewer
        super().__init__("レビュー工程を取得できません")


def command(args, timeout=30):
    result = subprocess.run(
        args, capture_output=True, text=True, timeout=timeout, check=True
    )
    data = json.loads(result.stdout)
    if not isinstance(data, dict) or data.get("errors"):
        raise ValueError("照会結果が不完全")
    return data


def validate_report(report):
    if not isinstance(report, dict) or not isinstance(report.get("items"), list):
        raise ValueError("報告対象が不正")
    if (
        not isinstance(report.get("reportThread"), str)
        or not report["reportThread"].strip()
    ):
        raise ValueError("報告スレッドが不明")
    seen = set()
    for item in report["items"]:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("key"), str)
            or not KEY.fullmatch(item["key"])
            or item["key"] in seen
        ):
            raise ValueError("項目の識別子が不正か重複")
        seen.add(item["key"])
        for field in ("group", "title", "summary"):
            if not isinstance(item.get(field), str) or not item[field].strip():
                raise ValueError("報告の必須項目が空")
        for field in (
            "question",
            "detail",
            "workerTurn",
            "workerThread",
            "questionKind",
            "questionReason",
        ):
            if field in item and not isinstance(item[field], str):
                raise ValueError("報告項目が不正")
        if item.get("questionKind") not in (None, "decision", "action"):
            raise ValueError("確認事項の種別が不正")
        if not isinstance(item.get("dependencies", []), list):
            raise ValueError("依存関係が不正")
    for item in report["items"]:
        if any(
            not isinstance(dep, str) or dep not in seen or dep == item["key"]
            for dep in item.get("dependencies", [])
        ):
            raise ValueError("依存先が報告対象にない")
    graph = report.get("prGraph")
    if graph is not None:
        if not isinstance(graph, list):
            raise ValueError("PRの関係図が不正")
        urls = set()
        for entry in graph:
            if (
                not isinstance(entry, dict)
                or not isinstance(entry.get("url"), str)
                or not PR.fullmatch(entry["url"])
                or entry["url"].lower() in urls
            ):
                raise ValueError("PRの関係図のURLが不正か重複")
            urls.add(entry["url"].lower())
        for entry in graph:
            deps = entry.get("dependsOn", [])
            stage = entry.get("stage")
            if not isinstance(deps, list) or any(
                not isinstance(dep, str)
                or dep.lower() not in urls
                or dep.lower() == entry["url"].lower()
                for dep in deps
            ):
                raise ValueError("PRの依存先が不正")
            if stage is not None and (
                not isinstance(stage, dict)
                or not isinstance(stage.get("head"), str)
                or not SHA.fullmatch(stage["head"])
                or not isinstance(stage.get("label"), str)
                or not stage["label"].strip()
            ):
                raise ValueError("PRの反映工程が不正")
    return report


def item_file(desk, key):
    if not KEY.fullmatch(key):
        raise ValueError("不正な項目")
    return Path(desk) / "items" / (re.sub(r"[^A-Za-z0-9.-]", "_", key) + ".yaml")


def ledger(desk, key):
    path = item_file(desk, key)
    data = command(["yq", "-o=json", ".", str(path)])
    if data.get("key") != key:
        raise ValueError("台帳の識別子が一致しない")
    pr = data.get("pr") or ""
    if not isinstance(pr, str) or (pr and not PR.fullmatch(pr)):
        raise ValueError("台帳のPR URLが不正")
    return data, path


def task_matches(key, task, refs):
    expected = key[3:] if key.startswith("gh:") else key.replace(":", "/")
    if task == expected:
        return True
    if key.startswith("gh:"):
        repo, _, number = key[3:].partition("#")
        return (
            task == number
            and isinstance(refs, list)
            and f"https://github.com/{repo}/issues/{number}" in refs
        )
    return False


def owner(desk, key, entry, path):
    worker = entry.get("worker_thread") or ""
    if not isinstance(worker, str) or not worker:
        return {"sendable": False, "reason": "担当が未確定"}
    request = Path(desk) / "requests" / (path.stem + ".json")
    request_data = json.loads(request.read_text())
    if not isinstance(request_data, dict) or not task_matches(
        key, request_data.get("taskId"), request_data.get("documentRefs")
    ):
        raise ValueError("起動依頼が台帳と一致しない")
    if key.startswith("gh:"):
        issue = "https://github.com/" + key[3:].replace("#", "/issues/")
        if issue not in request_data.get("documentRefs", []):
            raise ValueError("起動依頼のIssueが一致しない")
    state = command(["harnexus-crew", "state", "--request", str(request)])
    if (
        state.get("kind") != "launch"
        or state.get("taskId") != request_data["taskId"]
        or state.get("workerThreadId") != worker
        or state.get("pending") is not None
        or state.get("pendingThreadId") is not None
    ):
        raise ValueError("担当の起動記録を照合できない")
    result = {"thread": worker, "sendable": not bool(state.get("autonomyGeneration"))}
    if not result["sendable"]:
        result["reason"] = "自律委任の担当は元のチャットで相談"
    value = morning_delivery.contents(
        morning_delivery.call(
            "read_thread",
            {
                "threadId": worker,
                "turnLimit": 2,
                "itemLimit": 100,
                "includeOutputs": False,
                "maxOutputCharsPerItem": 20000,
            },
        )
    )
    if (
        not value
        or not isinstance(value.get("thread"), dict)
        or value["thread"].get("id") != worker
    ):
        raise ValueError("担当のチャットを確認できない")
    thread = value["thread"]
    if not isinstance(thread, dict) or not isinstance(thread.get("status"), dict):
        raise ValueError("担当の状態を確認できない")
    result["title"] = thread.get("title") or "担当"
    result["status"] = thread.get("status", {}).get("type", "unknown")
    turns = value.get("turns")
    if not isinstance(turns, list):
        raise ValueError("担当のターンを確認できない")
    if turns:
        turn = turns[0]
        if not isinstance(turn, dict):
            raise ValueError("担当のターンを確認できない")
        result["turn"] = turn.get("status", "unknown")
        result["turnId"] = turn.get("id")
        result["cwd"] = thread.get("cwd")
        result["createdAt"] = thread.get("createdAt")
        result["launchTarget"] = request_data.get("completionTarget")
        result["launchKind"] = (
            "research"
            if any(
                isinstance(ref, str)
                and ref.endswith("/task-worker/references/research.md")
                for ref in request_data.get("documentRefs", [])
            )
            else "implementation"
        )
        result["continuationCount"] = sum(
            1
            for attempt in entry.get("attempts", [])
            if isinstance(attempt, dict) and attempt.get("result") == "continue_sent"
        )
        result["hasContinuation"] = result["continuationCount"] > 0
        if result["hasContinuation"]:
            result["turnScope"] = continuation_scope(worker, turn)
        result["turnStartedAt"] = turn.get("startedAt")
        result["reportAt"] = turn.get("completedAt") or turn.get("startedAt")
        message = latest_message(worker, turn)
        if message:
            result["report"] = message
        page = value.get("page") or {}
        if len(turns) > 1 and page.get("order") == "newest_first":
            previous = turns[1]
            if (
                isinstance(previous, dict)
                and previous.get("status") == "completed"
                and previous.get("id")
                and previous.get("id") != turn.get("id")
            ):
                previous_report = latest_message(worker, previous)
                if previous_report:
                    result["previousTurn"] = {
                        "id": previous["id"],
                        "startedAt": previous.get("startedAt"),
                        "completedAt": previous.get("completedAt"),
                        "report": previous_report,
                    }
    return result


def continuation_scope(thread, turn):
    ident, seen = turn.get("id"), set()
    while True:
        items = turn.get("items", [])
        if not isinstance(items, list):
            return None
        messages = []
        for item in items:
            if not isinstance(item, dict) or item.get("type") != "userMessage":
                continue
            content = item.get("content")
            if isinstance(content, list):
                messages.extend(
                    part.get("text")
                    for part in content
                    if isinstance(part, dict)
                    and part.get("type") == "text"
                    and isinstance(part.get("text"), str)
                )
        if messages:
            body = "\n".join(messages)
            targets = re.findall(
                r"^進めてよい範囲:[ \t]*(implementation|draft_pr)[ \t]*$",
                body,
                re.MULTILINE,
            )
            kinds = re.findall(
                r"^朝報の作業種別:[ \t]*(implementation|research)[ \t]*$",
                body,
                re.MULTILINE,
            )
            return (
                {"target": targets[0], "kind": kinds[0]}
                if len(targets) == len(kinds) == 1
                else None
            )
        cursor = turn.get("nextItemCursor")
        if not cursor:
            return None
        if not isinstance(ident, str) or cursor in seen:
            return None
        seen.add(cursor)
        turn = morning_delivery.older_items(thread, ident, cursor)
        if not turn:
            return None


def latest_message(thread, turn):
    wanted = "final_answer" if turn.get("status") == "completed" else "commentary"
    ident = turn.get("id")
    seen = set()
    while True:
        items = turn.get("items", [])
        if not isinstance(items, list):
            raise ValueError("担当の報告を確認できない")
        messages = [
            item.get("text")
            for item in items
            if isinstance(item, dict)
            and item.get("type") == "agentMessage"
            and item.get("phase") == wanted
            and isinstance(item.get("text"), str)
            and item["text"].strip()
        ]
        if messages:
            return messages[-1]
        cursor = turn.get("nextItemCursor")
        if not cursor:
            return None
        if cursor in seen or not isinstance(ident, str):
            raise ValueError("担当の報告を確認できない")
        seen.add(cursor)
        turn = morning_delivery.older_items(thread, ident, cursor)
        if not turn:
            raise ValueError("担当の報告を確認できない")


def completion_scope(entry, worker, manual=None):
    kind = entry.get("kind", "implementation")
    target = entry.get("completion_target", "draft_pr")
    if kind != "implementation" or target not in ("implementation", "draft_pr"):
        return None
    if (
        worker.get("launchKind", "implementation") == kind
        and worker.get("launchTarget", worker.get("completionTarget")) == target
        and not worker.get("hasContinuation")
    ):
        return target
    turn_scope = worker.get("turnScope")
    if (
        isinstance(turn_scope, dict)
        and turn_scope.get("kind") == kind
        and turn_scope.get("target") == target
    ):
        return target
    scope = (manual or {}).get("scope")
    if (
        isinstance(scope, dict)
        and scope.get("kind") == kind
        and scope.get("target") == target
        and isinstance(scope.get("evidence"), str)
        and scope["evidence"].strip()
    ):
        return target
    return None


def completion_evidence(entry, key, worker, commit):
    if (
        worker.get("completionTarget") != "implementation"
        or entry.get("kind", "implementation") != "implementation"
    ):
        return None
    cwd, created, started, finished = (
        worker.get("cwd"),
        worker.get("createdAt"),
        worker.get("turnStartedAt"),
        worker.get("reportAt"),
    )
    if (
        not isinstance(cwd, str)
        or not isinstance(commit, str)
        or not SHA.fullmatch(commit)
        or any(
            isinstance(value, bool) or not isinstance(value, (int, float))
            for value in (created, started, finished)
        )
    ):
        return None
    path = Path(cwd).resolve()
    root = (Path.home() / ".codex" / "worktrees").resolve()
    if root not in path.parents or not (path / ".git").is_file():
        return None
    repo = entry.get("implementation_repo") or (
        key[3:].partition("#")[0] if key.startswith("gh:") else ""
    )
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        return None
    env = {
        **os.environ,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_OPTIONAL_LOCKS": "0",
    }

    def git(*args):
        return subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-C", str(path), *args],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
            env=env,
        ).stdout.rstrip("\n")

    try:
        origin = git("remote", "get-url", "origin")
        allowed = (
            f"https://github.com/{repo}",
            f"https://github.com/{repo}.git",
            f"git@github.com:{repo}",
            f"git@github.com:{repo}.git",
            f"ssh://git@github.com/{repo}",
            f"ssh://git@github.com/{repo}.git",
        )
        if (
            origin not in allowed
            or Path(git("rev-parse", "--show-toplevel")).resolve() != path
        ):
            return None
        if git("rev-parse", "HEAD") != commit or git(
            "status", "--porcelain", "--untracked-files=normal"
        ):
            return None
        branch = git("branch", "--show-current")
        lines = git(
            "reflog", "show", "--date=unix", "--format=%H%x09%gD%x09%gs", "HEAD"
        ).splitlines()
        rows = [line.split("\t", 2) for line in reversed(lines)]
        if not branch or not rows or any(len(row) != 3 for row in rows):
            return None
        base, selector, initial_message = rows[0]
        time_match = re.fullmatch(r"HEAD@\{([0-9]+)\}", selector)
        if (
            not SHA.fullmatch(base)
            or initial_message
            or not time_match
            or abs(int(time_match.group(1)) - created) > 300
            or base == commit
        ):
            return None
        switches = [row for row in rows[1:] if row[2].startswith("checkout:")]
        if (
            len(switches) != 1
            or switches[0][0] != base
            or switches[0][2] != f"checkout: moving from {base} to {branch}"
        ):
            return None
        matching_commits = [
            row for row in rows[1:] if row[0] == commit and row[2].startswith("commit")
        ]
        if not matching_commits:
            return None
        commit_time = re.fullmatch(r"HEAD@\{([0-9]+)\}", matching_commits[-1][1])
        if (
            not commit_time
            or not started - 1 <= int(commit_time.group(1)) <= finished + 1
        ):
            return None
        git("merge-base", "--is-ancestor", base, commit)
    except (OSError, subprocess.SubprocessError):
        return None
    return {
        "checkout": str(path),
        "commit": commit,
        "base": base,
        "source": "worktree-reflog",
        "worker": worker.get("thread"),
        "turn": worker.get("turnId"),
        "turnStartedAt": started,
        "reportAt": finished,
        "continuationCount": worker.get("continuationCount", 0),
    }


def valid_questions(questions):
    if not isinstance(questions, list) or len(questions) > 50:
        return False
    ids = set()
    for q in questions:
        if not isinstance(q, dict):
            return False
        ident, kind, body = q.get("id"), q.get("kind"), q.get("text")
        if (
            not isinstance(ident, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", ident)
            or ident in ids
            or kind not in ("decision", "action")
            or not isinstance(body, str)
            or not body.strip()
            or len(body) > 2000
            or not isinstance(q.get("reason", ""), str)
            or len(q.get("reason", "")) > 4000
            or not isinstance(q.get("notify"), bool)
            or (kind == "decision" and not q["notify"])
            or q.get("recipient", "unknown") not in ("person", "coordinator", "unknown")
        ):
            return False
        ids.add(ident)
        options = q.get("options", [])
        if (
            not isinstance(options, list)
            or len(options) > 20
            or (kind == "action" and options)
        ):
            return False
        labels = set()
        for option in options:
            if (
                not isinstance(option, dict)
                or set(option) - {"text", "kind", "recommended", "reason"}
                or not isinstance(option.get("text"), str)
                or not option["text"].strip()
                or option["text"].strip() in ("__other__", "__hold__")
                or len(option["text"]) > 1000
                or option["text"].strip() in labels
                or option.get("kind", "choice") not in ("choice", "hold")
                or not isinstance(option.get("recommended", False), bool)
                or not isinstance(option.get("reason", ""), str)
                or len(option.get("reason", "")) > 2000
            ):
                return False
            labels.add(option["text"].strip())
    return True


def legacy_question(body, kind, reason=""):
    return {
        "id": "legacy",
        "kind": kind or "decision",
        "text": body,
        "reason": reason,
        "options": [],
        "notify": True,
        "recipient": "unknown",
    }


def result_record(report):
    if not isinstance(report, str):
        return None
    lines = re.findall(r"^朝報結果: ([^\r\n]+)$", report, re.MULTILINE)
    if len(lines) != 1:
        return None
    try:
        value = json.loads(lines[0])
    except ValueError:
        return None
    if not isinstance(value, dict) or value.get("outcome") not in (
        None,
        "completed",
        "stopped",
        "unknown",
    ):
        return None
    if not any(
        field in value for field in ("outcome", "question", "questions", "scope")
    ):
        return None
    if (
        "question" in value
        and value["question"] is not None
        and (not isinstance(value["question"], str) or not value["question"].strip())
    ):
        return None
    scope = value.get("scope")
    if scope is not None and (
        not isinstance(scope, dict)
        or scope.get("kind") not in ("research", "implementation")
        or scope.get("target") not in ("implementation", "draft_pr")
        or not isinstance(scope.get("evidence"), str)
        or not scope["evidence"].strip()
    ):
        return None
    if value.get("questionKind") not in (None, "decision", "action"):
        return None
    if "questions" in value and not valid_questions(value["questions"]):
        return None
    tests = value.get("tests")
    if tests is not None and (
        not isinstance(tests, dict)
        or tests.get("status") not in ("passed", "failed", "not_run")
        or not isinstance(tests.get("evidence"), str)
        or not tests["evidence"].strip()
    ):
        return None
    if value.get("outcome") == "stopped" and (
        not isinstance(value.get("reason"), str) or not value["reason"].strip()
    ):
        return None
    return value


def assess(entry, key, worker, record, previous=None):
    if (
        worker.get("turn") != "completed"
        or worker.get("status") in ("active", "inProgress")
        or not worker.get("turnId")
        or not isinstance(record, dict)
    ):
        return None
    question = (
        {"question": record["question"], "questionKind": record.get("questionKind")}
        if "question" in record
        else {}
    )
    if entry.get("pr") and record.get("outcome") != "stopped":
        return question
    if record.get("outcome") in (None, "unknown"):
        return {
            "completion": "unknown",
            "completionReason": "到達点を確認できません",
            **question,
        }
    if record.get("outcome") == "stopped":
        return {
            "completion": "stopped",
            "completionReason": record["reason"],
            **question,
        }
    proof = completion_evidence(entry, key, worker, record.get("commit"))
    previous_turn = worker.get("previousTurn") or {}
    previous_report = previous_turn.get("report") or ""
    commit = record.get("commit")
    if (
        not proof
        and isinstance(commit, str)
        and SHA.fullmatch(commit)
        and any(
            commit.startswith(part)
            for part in re.findall(
                r"(?<![0-9a-fA-F])[0-9a-f]{7,40}(?![0-9a-fA-F])", previous_report
            )
        )
    ):
        proof = completion_evidence(
            entry,
            key,
            {
                **worker,
                "turnId": previous_turn.get("id"),
                "turnStartedAt": previous_turn.get("startedAt"),
                "reportAt": previous_turn.get("completedAt"),
            },
            commit,
        )
    prior = (previous or {}).get("evidence") or {}
    if not proof and (
        prior.get("worker") == worker.get("thread")
        and prior.get("commit") == record.get("commit")
        and isinstance(worker.get("cwd"), str)
        and prior.get("checkout") == str(Path(worker["cwd"]).resolve())
        and worker.get("completionTarget") == "implementation"
    ):
        proof_worker = {
            **worker,
            "turnId": prior.get("turn"),
            "turnStartedAt": prior.get("turnStartedAt"),
            "reportAt": prior.get("reportAt"),
        }
        proof = completion_evidence(entry, key, proof_worker, record.get("commit"))
    if not proof:
        return {
            "completion": "unknown",
            "completionReason": "コミットの到達を照合できません",
            **question,
        }
    tests = record.get("tests") or {}
    if tests.get("status") != "passed":
        return {
            "completion": "unknown",
            "completionReason": "コミット済み・テスト結果の根拠を確認できません",
            "evidence": proof,
            **question,
        }
    return {
        "completion": "verified",
        "completionReason": "コミット確認済み " + proof["commit"][:12],
        "evidence": proof,
        "testEvidence": tests["evidence"],
        **question,
    }


def crew_states():
    return command(["harnexus-crew", "state"])


def review_evidence(states, key, worker, pr):
    matches = []
    directories = {
        Path(path).parent
        for path in states
        if isinstance(path, str)
        and Path(path).name in ("state.json", "pending.json")
        and Path(path).parent.parent.name == "review"
    }
    for directory in directories:
        record = states.get(str(directory / "state.json")) or {}
        pending = states.get(str(directory / "pending.json"))
        if not isinstance(record, dict) or (
            pending is not None and not isinstance(pending, dict)
        ):
            continue
        candidate = (
            pending.get("candidate") if pending is not None else record.get("candidate")
        )
        if not isinstance(candidate, dict):
            continue
        if (
            not task_matches(
                key, candidate.get("taskId"), candidate.get("documentRefs")
            )
            or candidate.get("workerChatId") != worker
            or candidate.get("head") != pr["head"]
            or candidate.get("prUrl") not in (None, pr["url"])
        ):
            continue
        reviewer = record.get("reviewer")
        base = candidate.get("base")
        if isinstance(base, str) and SHA.fullmatch(base):
            matches.append((record, reviewer, pending, base))
    if not matches:
        return {"stage": "レビュー未確認"}
    if len(matches) != 1:
        return {"stage": "レビュー担当を特定できません"}
    record, reviewer, pending, base = matches[0]
    if pending is not None:
        if pending.get("status") == "refused":
            answer = pending.get("answer") or {}
            reason = (
                "レビュー担当のモデルが一致しません"
                if isinstance(answer, dict)
                and answer.get("outcome") == "model_mismatch"
                else "レビュー依頼が拒否されました"
            )
            return {"stage": reason, "status": "failed"}
        return {"stage": "レビュー依頼の送達を確認中"}
    sent = record.get("sent")
    if not isinstance(sent, dict):
        return {"stage": "レビュー依頼の送達未確認"}
    prompt = sent.get("prompt")
    if (
        not isinstance(prompt, str)
        or not prompt
        or len(prompt) > 19000
        or any(value not in prompt for value in (worker, base, pr["head"]))
    ):
        return {"stage": "レビュー依頼の対象版未確認"}
    answer = sent.get("answer")
    if isinstance(answer, dict) and answer.get("outcome") in (
        "not_sent",
        "invalid",
        "unsupported",
    ):
        return {"stage": "レビュー依頼に失敗しました", "status": "failed"}
    if not isinstance(answer, dict) or answer.get("outcome") != "done":
        return {"stage": "レビュー依頼の送達未確認"}
    result = answer.get("result")
    if isinstance(result, dict) and result.get("isError"):
        return {"stage": "レビュー依頼に失敗しました", "status": "failed"}
    if not isinstance(result, dict) or not isinstance(reviewer, str) or not reviewer:
        return {"stage": "レビュー依頼の送達未確認"}
    acknowledged = answer.get("threadId") == reviewer
    structured = result.get("structuredContent")
    if not isinstance(structured, dict):
        structured = {}
    if structured.get("threadId") == reviewer:
        acknowledged = True
    parsed = morning_delivery.contents({"outcome": "done", "result": result})
    if parsed and parsed.get("threadId") == reviewer:
        acknowledged = True
    if (
        sent.get("tool") not in ("create_thread", "send_message_to_thread")
        or not acknowledged
    ):
        return {"stage": "レビュー依頼の送達未確認"}
    tool = sent.get("tool")
    correlated_input = False
    try:
        if tool == "create_thread":
            turn = morning_delivery.created_turn(reviewer, prompt)
            correlated_input = bool(turn)
        else:
            acknowledged_turn = (parsed or {}).get("turnId") or structured.get("turnId")
            if not isinstance(acknowledged_turn, str) or not acknowledged_turn:
                acknowledged_turn = None
            received_turn = morning_delivery.find_delivery(
                reviewer, "__empty__", prompt
            )
            if (
                received_turn
                and acknowledged_turn
                and received_turn != acknowledged_turn
            ):
                return {"stage": "レビュー依頼の対応先が一致しません"}
            correlated_input = bool(received_turn)
            turn = received_turn or acknowledged_turn
    except morning_delivery.ReadUnavailable as exc:
        raise ReviewUnavailable(reviewer) from exc
    if not turn:
        return {"stage": "レビュー依頼の受領未確認"}
    status, text = morning_delivery.observe_turn(reviewer, turn)
    if status == "unavailable":
        raise ReviewUnavailable(reviewer)
    stage = "レビュー状態未確認"
    review_status = "unknown"
    if status == "pending" and correlated_input:
        stage = "独立レビュー中 · 次はレビュー担当"
        review_status = "waiting"
    elif status == "pending":
        stage = "レビュー依頼送信済み · 工程未確認"
    elif (
        status == "answered"
        and correlated_input
        and text
        and base in text
        and pr["head"] in text
    ):
        stage = "レビュー回答あり · 受理未確認"
        review_status = "answered"
    return {
        "stage": stage,
        "status": review_status,
        "reviewer": reviewer,
        "base": base,
        "head": pr["head"],
    }


def review_verdict(states, key, worker, pr, review, metrics_path=None):
    if review.get("status") != "answered":
        return "unknown"
    repo_match = re.fullmatch(
        r"https://github\.com/([^/]+/[^/]+)/pull/[1-9][0-9]*", pr["url"]
    )
    if not repo_match:
        return "unknown"
    candidates = []
    for path, record in states.items():
        if (
            not isinstance(path, str)
            or not path.endswith("/state.json")
            or not isinstance(record, dict)
        ):
            continue
        candidate = record.get("candidate") or {}
        if (
            task_matches(key, candidate.get("taskId"), candidate.get("documentRefs"))
            and candidate.get("workerChatId") == worker
            and candidate.get("head") == pr["head"]
            and candidate.get("base") == review.get("base")
            and record.get("reviewer") == review.get("reviewer")
            and candidate.get("prUrl") in (None, pr["url"])
        ):
            candidates.append((path, candidate))
    if len(candidates) != 1:
        return "unknown"
    path, candidate = candidates[0]
    expected_task = candidate["taskId"]
    refs = candidate.get("documentRefs")
    if not isinstance(refs, list) or not refs or not isinstance(refs[0], str):
        return "unknown"
    if metrics_path is None:
        metrics_path = (
            Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
            / "review-metrics"
            / "reviews.jsonl"
        )
    try:
        entries = [
            json.loads(line)
            for line in Path(metrics_path).read_text().splitlines()
            if line.strip()
        ]
    except (OSError, ValueError, TypeError):
        return "unknown"
    matches = [
        e
        for e in entries
        if isinstance(e, dict)
        and e.get("repo") == repo_match[1]
        and e.get("manager") == refs[0]
        and e.get("task") == expected_task
    ]
    if not matches or any(
        type(e.get("at")) not in (int, float) or e["at"] <= 0 for e in matches
    ):
        return "unknown"
    matches.sort(key=lambda e: e["at"])
    latest = matches[-1]
    if (
        (len(matches) > 1 and matches[-2]["at"] == latest["at"])
        or any(
            latest.get(field) != expected
            for field, expected in (
                ("head", pr["head"]),
                ("base", review.get("base")),
                ("reviewer", review.get("reviewer")),
            )
        )
        or not isinstance(latest.get("source"), str)
        or not latest["source"].strip()
    ):
        return "unknown"
    if latest.get("verdict") != "lgtm":
        return "changes" if latest.get("verdict") == "changes" else "unknown"
    findings = states.get(str(Path(path).with_name("findings.json")), [])
    if not isinstance(findings, list):
        return "unknown"
    latest_findings = {}
    for finding in findings:
        if (
            not isinstance(finding, dict)
            or finding.get("taskId") != expected_task
            or finding.get("worker") != worker
            or finding.get("reviewer") != review.get("reviewer")
            or not isinstance(finding.get("finding"), str)
        ):
            return "unknown"
        try:
            timestamp = dt.datetime.fromisoformat(finding["at"].replace("Z", "+00:00"))
            if timestamp.tzinfo is None:
                return "unknown"
        except (KeyError, TypeError, ValueError, AttributeError):
            return "unknown"
        ident = finding["finding"]
        if ident not in latest_findings or latest_findings[ident][0] < timestamp:
            latest_findings[ident] = (timestamp, finding)
        elif latest_findings[ident][0] == timestamp:
            return "unknown"
    if any(
        f.get("decision") != "rejected"
        and (f.get("decision") != "accepted" or f.get("resolution") != "resolved")
        for _, f in latest_findings.values()
    ):
        return "changes"
    return "passed"


def local_review_target(entry, key, worker):
    cwd = worker.get("cwd")
    repo = entry.get("implementation_repo") or (
        key[3:].partition("#")[0] if key.startswith("gh:") else ""
    )
    if not isinstance(cwd, str) or not re.fullmatch(
        r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo
    ):
        return None
    path = Path(cwd).resolve()
    if (Path.home() / ".codex" / "worktrees").resolve() not in path.parents or not (
        path / ".git"
    ).is_file():
        return None
    env = {
        **os.environ,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_OPTIONAL_LOCKS": "0",
    }

    def git(*args):
        return subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-C", str(path), *args],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
            env=env,
        ).stdout.strip()

    try:
        origin = git("remote", "get-url", "origin")
        if (
            origin
            not in (
                f"https://github.com/{repo}",
                f"https://github.com/{repo}.git",
                f"git@github.com:{repo}",
                f"git@github.com:{repo}.git",
                f"ssh://git@github.com/{repo}",
                f"ssh://git@github.com/{repo}.git",
            )
            or Path(git("rev-parse", "--show-toplevel")).resolve() != path
        ):
            return None
        head = git("rev-parse", "HEAD")
        if not SHA.fullmatch(head) or git(
            "status", "--porcelain", "--untracked-files=no"
        ):
            return None
        return {"url": None, "head": head}
    except (OSError, subprocess.SubprocessError):
        return None


def assess_draft(worker, record, pr, review):
    if worker.get("turn") != "completed" or worker.get("status") in (
        "active",
        "inProgress",
    ):
        return {}
    if not record or record.get("outcome") is None:
        return {"completionReason": "担当の完了報告を確認できません"}
    timeout = record.get("outcome") == "stopped" and bool(
        re.search(
            r"(?:CI.*(?:期限|タイムアウト|timeout)|(?:期限|タイムアウト|timeout).*CI)",
            record.get("reason", ""),
            re.IGNORECASE,
        )
    )
    if record.get("outcome") == "stopped" and not timeout:
        return {"completion": "stopped", "completionReason": record["reason"]}
    if worker.get("completionTarget") != "draft_pr":
        return {
            "completion": "unknown",
            "completionReason": "Draftまでの到達目標を確認できません",
        }
    if pr.get("ciState") == "failure":
        return {"completion": "stopped", "completionReason": pr.get("ci") or "CI失敗"}
    if pr.get("ciState") == "pending":
        return {
            "completion": "unknown",
            "completionReason": "CI待ち",
            "draftPhase": "ci_pending",
        }
    if pr.get("ciState") != "success" or pr.get("ciError") or pr.get("ciStale"):
        return {"completion": "unknown", "completionReason": "必須CIを確認できません"}
    if record.get("outcome") != "completed" and not timeout:
        return {
            "completion": "unknown",
            "completionReason": "担当の完了報告を確認できません",
        }
    tests = record.get("tests") or {}
    if (
        record.get("commit") != pr.get("head")
        or tests.get("status") != "passed"
        or not tests.get("evidence")
    ):
        return {
            "completion": "unknown",
            "completionReason": "現行headの検証結果を確認できません",
        }
    if review.get("verdict") == "changes":
        return {
            "completion": "unknown",
            "completionReason": "独立レビューの指摘が未解決です",
        }
    if review.get("verdict") != "passed":
        return {
            "completion": "unknown",
            "completionReason": "現行headの独立レビュー承認を確認できません",
        }
    if pr.get("unresolvedThreads") is None:
        return {"completion": "unknown", "completionReason": "PRの指摘を確認できません"}
    if pr["unresolvedThreads"]:
        return {"completion": "unknown", "completionReason": "PRの指摘が未解決です"}
    return {
        "completion": "verified",
        "completionReason": "Draft PRの到達を確認",
        "testEvidence": tests["evidence"],
        "evidence": {"head": pr["head"], "worker": worker.get("thread")},
    }


def pr_snapshot_once(pr):
    first = command(["gh-loupe", "pr", "overview", pr])
    data = first["data"]
    pull = data["pullRequest"]
    head = pull.get("headRefOid")
    base = pull.get("baseRefOid")
    if (
        pull.get("url") != pr
        or not isinstance(head, str)
        or not SHA.fullmatch(head)
        or not isinstance(base, str)
        or not SHA.fullmatch(base)
        or pull.get("state") not in ("OPEN", "CLOSED", "MERGED")
        or not isinstance(pull.get("isDraft"), bool)
    ):
        raise ValueError("PRの対象版を確認できない")
    ci_error = None
    try:
        checks = command(["gh-loupe", "pr", "checks", pr])
        required = command(["gh-loupe", "pr", "checks", pr, "--required"])
        rows = checks["data"]["checks"]
        required_rows = required["data"]["checks"]
        if (
            not isinstance(rows, list)
            or not isinstance(required_rows, list)
            or any(not isinstance(row, dict) for row in rows + required_rows)
        ):
            raise ValueError("CIを確認できない")
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        checks = required = None
        ci_error = "CI詳細を取得できません"
    try:
        threads = command(["gh-loupe", "pr", "review-threads", pr])["data"][
            "reviewThreads"
        ]
        if not isinstance(threads, list):
            raise ValueError("指摘を確認できない")
        unresolved = len(threads)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        unresolved = None
    last = command(["gh-loupe", "pr", "overview", pr])
    latest = last["data"]["pullRequest"]
    if (
        latest.get("headRefOid") != head
        or latest.get("baseRefOid") != base
        or latest.get("state") != pull.get("state")
        or latest.get("isDraft") != pull.get("isDraft")
        or latest.get("reviewDecision") != pull.get("reviewDecision")
        or latest.get("mergeStateStatus") != pull.get("mergeStateStatus")
    ):
        raise ValueError("確認中にPRが更新された")
    if last["data"].get("checks") != data.get("checks"):
        ci_error = "確認中にCIが更新されました"
    if ci_error:
        return {
            "url": pr,
            "head": head,
            "base": base,
            "state": latest.get("state"),
            "draft": latest.get("isDraft"),
            "merge": latest.get("mergeStateStatus"),
            "reviewDecision": latest.get("reviewDecision"),
            "ci": "CI未取得",
            "ciState": "unknown",
            "unresolvedThreads": unresolved,
            "ciError": ci_error,
            "checked": last.get("observedAt"),
        }
    count = last["data"]["checks"].get("required")
    states = {row.get("state") for row in rows}
    labels = []
    if any(
        row.get("bucket") == "fail" and row.get("state") != "CANCELLED" for row in rows
    ):
        labels.append("CI失敗")
    if "CANCELLED" in states:
        labels.append("CIキャンセル")
    if "IN_PROGRESS" in states:
        labels.append("CI実行中")
    if states.intersection({"QUEUED", "WAITING", "PENDING", "REQUESTED"}):
        labels.append("CI実行待ち")
    if any(
        row.get("bucket") not in ("pass", "fail", "pending", "cancel", "skipping")
        for row in rows
    ):
        labels.append("CI未確認")
    buckets = {row.get("bucket") for row in required_rows}
    if type(count) is not int or count < 1 or len(required_rows) != count:
        ci_state, required_label = "unknown", "必須CI未確認"
    elif buckets & {"fail", "cancel"}:
        ci_state, required_label = "failure", "必須CI失敗"
    elif "pending" in buckets:
        ci_state, required_label = "pending", "必須CI実行中"
    elif buckets <= {"pass", "skipping"}:
        ci_state = "success"
        required_label = (
            "必須CI完了（スキップあり）" if "skipping" in buckets else "必須CI通過"
        )
    else:
        ci_state, required_label = "unknown", "必須CI未確認"
    labels.append(required_label)
    return {
        "url": pr,
        "head": head,
        "base": base,
        "state": latest.get("state"),
        "draft": latest.get("isDraft"),
        "merge": latest.get("mergeStateStatus"),
        "reviewDecision": latest.get("reviewDecision"),
        "ci": "・".join(labels),
        "ciState": ci_state,
        "unresolvedThreads": unresolved,
        "checked": last.get("observedAt"),
        "ciChecked": checks.get("observedAt"),
    }


def pr_snapshot(pr):
    for attempt in range(2):
        try:
            return pr_snapshot_once(pr)
        except ValueError as exc:
            if str(exc) != "確認中にPRが更新された":
                raise
            if attempt:
                latest = command(["gh-loupe", "pr", "overview", pr])
                pull = latest["data"]["pullRequest"]
                head = pull.get("headRefOid")
                base = pull.get("baseRefOid")
                if (
                    pull.get("url") != pr
                    or not isinstance(head, str)
                    or not SHA.fullmatch(head)
                    or not isinstance(base, str)
                    or not SHA.fullmatch(base)
                    or pull.get("state") not in ("OPEN", "CLOSED", "MERGED")
                    or not isinstance(pull.get("isDraft"), bool)
                ):
                    raise ValueError("PRの対象版を確認できない")
                return {
                    "url": pr,
                    "head": head,
                    "base": base,
                    "state": pull["state"],
                    "draft": pull["isDraft"],
                    "merge": pull.get("mergeStateStatus"),
                    "reviewDecision": pull.get("reviewDecision"),
                    "ci": "CI未取得",
                    "ciState": "unknown",
                    "unresolvedThreads": None,
                    "ciError": "確認中にPRが更新されました",
                    "checked": latest.get("observedAt"),
                }


def graph_branches(pr, snapshot):
    fields = "url,title,headRefOid,baseRefOid,state,isDraft,mergeStateStatus,reviewDecision,baseRefName,headRefName,headRepository"
    data = command(["gh", "pr", "view", pr, "--json", fields])
    repo = re.fullmatch(r"https://github\.com/([^/]+/[^/]+)/pull/[1-9][0-9]*", pr)
    head_repo = data.get("headRepository")
    if (
        not repo
        or data.get("url", "").lower() != pr.lower()
        or any(
            data.get(remote) != snapshot.get(local)
            for remote, local in (
                ("headRefOid", "head"),
                ("baseRefOid", "base"),
                ("state", "state"),
                ("isDraft", "draft"),
                ("mergeStateStatus", "merge"),
            )
        )
        or (data.get("reviewDecision") or None)
        != (snapshot.get("reviewDecision") or None)
        or not isinstance(data.get("baseRefName"), str)
        or not data["baseRefName"]
        or not isinstance(data.get("headRefName"), str)
        or not data["headRefName"]
        or not isinstance(head_repo, dict)
        or not isinstance(head_repo.get("nameWithOwner"), str)
    ):
        raise ValueError("PRのブランチを確認できない")
    return {
        "title": data.get("title")
        if isinstance(data.get("title"), str) and data["title"].strip()
        else None,
        "baseName": data["baseRefName"],
        "headName": data["headRefName"],
        "baseRepository": repo.group(1).lower(),
        "headRepository": head_repo["nameWithOwner"].lower(),
    }


def keep_previous_review(previous, current, reviewer=None):
    old_worker, new_worker = previous.get("worker") or {}, current.get("worker") or {}
    old_pr, new_pr = previous.get("pr") or {}, current.get("pr") or {}
    review = previous.get("review") or {}
    if (
        not old_worker.get("thread")
        or old_worker.get("thread") != new_worker.get("thread")
        or not old_pr.get("url")
        or any(
            old_pr.get(field) != new_pr.get(field) for field in ("url", "base", "head")
        )
        or (reviewer is not None and review.get("reviewer") != reviewer)
    ):
        return
    current["review"] = previous.get("review")
    current["reviewChecked"] = previous.get("reviewChecked")


def observe(desk, item, previous=None, reviews=None, assessments=None):
    entry, path = ledger(desk, item["key"])
    pr = entry.get("pr") or ""
    previous = previous or {}
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    unassigned = None
    if not entry.get("worker_thread") and entry.get("status") == "needs_decision":
        attempts = [a for a in entry.get("attempts", []) if isinstance(a, dict)]
        failures = [a for a in attempts if a.get("result") == "failed"]
        statuses = [a for a in attempts if a.get("result") == "status"]
        pending_launch = bool(
            statuses
            and statuses[-1].get("note") == "running→needs_decision: 起動結果不明"
        )
        next_action = entry.get("next_action")
        if (
            (
                pending_launch
                or (failures and str(failures[-1].get("note", "")).startswith("起動"))
            )
            and isinstance(next_action, str)
            and "App" in next_action
            and "確認" in next_action
        ):
            unassigned = next_action
        elif (
            item.get("questionKind") == "action"
            and item.get("question")
            and item.get("question") == entry.get("question")
        ):
            unassigned = item["question"]
    result = {
        "unassignedAction": unassigned,
        "status": entry.get("status", "unknown"),
        "next": entry.get("next_action", ""),
        "pr": None,
        "prUrl": pr or None,
        "prRequired": entry.get("kind", "implementation") == "implementation"
        and entry.get("completion_target", "draft_pr") == "draft_pr",
        "checked": now,
    }
    try:
        result["worker"] = owner(desk, item["key"], entry, path)
        result["workerChecked"] = dt.datetime.now(dt.timezone.utc).isoformat()
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        old_worker = previous.get("worker") or {}
        same_worker = bool(old_worker.get("thread")) and old_worker.get(
            "thread"
        ) == entry.get("worker_thread")
        result["worker"] = dict(old_worker) if same_worker else {}
        result["worker"].update(sendable=False, reason="担当を取得できません")
        result["workerChecked"] = previous.get("workerChecked") if same_worker else None
        result["workerError"] = "担当を取得できません"
    if pr:
        try:
            result["pr"] = pr_snapshot(pr)
            current = result["pr"]
            old = previous.get("pr") or {}
            if (
                current.get("ciError")
                and old.get("ciChecked")
                and old.get("ci")
                and all(
                    current.get(field) == old.get(field)
                    for field in ("url", "base", "head")
                )
            ):
                current["ci"] = old["ci"]
                current["ciChecked"] = old["ciChecked"]
                current["ciStale"] = True
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
            old = previous.get("pr")
            result["pr"] = old if old and old.get("url") == pr else None
            result["prError"] = "PRまたはCIを取得できません"
    worker = result.get("worker") or {}
    record = None
    if not result.get("workerError"):
        record = result_record(worker.get("report"))
        manual = None
        for candidate in assessments or []:
            if candidate.get("worker") == worker.get("thread") and candidate.get(
                "turn"
            ) == worker.get("turnId"):
                manual = result_record("朝報結果: " + candidate.get("data", ""))
                if manual:
                    record = result_record(
                        "朝報結果: "
                        + json.dumps({**(record or {}), **manual}, ensure_ascii=False)
                    )
        worker["completionTarget"] = completion_scope(entry, worker, manual)
        assessment = assess(entry, item["key"], worker, record, previous)
        if assessment:
            result.update(assessment)
        elif worker.get("turn") == "completed":
            result["completionReason"] = "到達点と問いの有無を確認できません"
        if record and "questions" in record:
            result["questions"] = record["questions"]
            result["question"] = None
        elif record and record.get("question"):
            result["questions"] = [
                legacy_question(record["question"], record.get("questionKind"))
            ]
        if not pr and (not record or record.get("outcome") is None):
            prior = previous.get("evidence") or {}
            if (
                previous.get("completion") == "verified"
                and previous.get("testEvidence")
                and prior.get("worker") == worker.get("thread")
                and isinstance(worker.get("cwd"), str)
                and prior.get("checkout") == str(Path(worker["cwd"]).resolve())
                and type(prior.get("continuationCount")) is int
                and prior["continuationCount"] == worker.get("continuationCount", 0)
                and entry.get("kind", "implementation") == "implementation"
                and entry.get("completion_target", "draft_pr") == "implementation"
            ):
                proof_worker = {
                    **worker,
                    "turnId": prior.get("turn"),
                    "turnStartedAt": prior.get("turnStartedAt"),
                    "reportAt": prior.get("reportAt"),
                    "completionTarget": "implementation",
                }
                proof = completion_evidence(
                    entry, item["key"], proof_worker, prior.get("commit")
                )
                if proof:
                    result.update(
                        completion="verified",
                        completionReason="コミット確認済み " + proof["commit"][:12],
                        evidence=proof,
                        testEvidence=previous["testEvidence"],
                    )
        if (
            not record
            and worker.get("turn") == "completed"
            and worker.get("status") not in ("active", "inProgress")
        ):
            known, question, kind = morning_delivery.question_state(
                worker.get("report") or ""
            )
            if known:
                result.update(question=question, questionKind=kind)
        if "questions" not in result:
            legacy = result.get("question")
            if (
                not legacy
                and "question" not in result
                and (
                    item.get("workerThread") == worker.get("thread")
                    and item.get("workerTurn") == worker.get("turnId")
                )
            ):
                legacy = item.get("question")
            if legacy:
                result["questions"] = [
                    legacy_question(
                        legacy,
                        result.get("questionKind") or item.get("questionKind"),
                        item.get("questionReason", ""),
                    )
                ]
    if result.get("workerError") or result.get("prError"):
        keep_previous_review(previous, result)
        result["reviewError"] = (
            "担当または対象版が未確認のためレビュー工程を再確認できません"
        )
    elif worker.get("thread") and not result.get("prError"):
        try:
            if reviews is None:
                raise ReviewUnavailable()
            target = result.get("pr") or (
                local_review_target(entry, item["key"], worker) if not pr else None
            )
            if target:
                result["review"] = review_evidence(
                    reviews, item["key"], worker["thread"], target
                )
                if result.get("pr"):
                    result["review"]["verdict"] = review_verdict(
                        reviews,
                        item["key"],
                        worker["thread"],
                        result["pr"],
                        result["review"],
                    )
                result["reviewChecked"] = dt.datetime.now(dt.timezone.utc).isoformat()
        except (
            OSError,
            subprocess.SubprocessError,
            ValueError,
            KeyError,
            TypeError,
        ) as exc:
            reviewer = exc.reviewer if isinstance(exc, ReviewUnavailable) else None
            keep_previous_review(previous, result, reviewer)
            result["reviewError"] = "レビュー工程を取得できません"
    if (
        record
        and record.get("outcome") == "stopped"
        and re.search(
            r"レビュー(?:の)?依頼.*(?:失敗|拒否|未送信)", record.get("reason", "")
        )
        and (result.get("review") or {}).get("status") != "waiting"
    ):
        result["review"] = {"status": "failed", "stage": record["reason"]}
        result.pop("reviewError", None)
    if (
        entry.get("kind", "implementation") == "implementation"
        and entry.get("completion_target", "draft_pr") == "draft_pr"
        and (result.get("pr") or {}).get("state") == "OPEN"
        and not result.get("workerError")
        and not result.get("prError")
    ):
        review = {} if result.get("reviewError") else result.get("review") or {}
        result.update(assess_draft(worker, record, result["pr"], review))
    return result
