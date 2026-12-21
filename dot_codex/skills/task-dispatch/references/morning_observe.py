"""Resolve report items against the ledger, Crew and current GitHub data."""

import datetime as dt
import json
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
        for field in ("question", "detail"):
            if field in item and not isinstance(item[field], str):
                raise ValueError("報告項目が不正")
        if not isinstance(item.get("dependencies", []), list):
            raise ValueError("依存関係が不正")
    for item in report["items"]:
        if any(
            not isinstance(dep, str) or dep not in seen or dep == item["key"]
            for dep in item.get("dependencies", [])
        ):
            raise ValueError("依存先が報告対象にない")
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


def owner(desk, key, entry, path):
    worker = entry.get("worker_thread") or ""
    if not isinstance(worker, str) or not worker:
        return {"sendable": False, "reason": "担当が未確定"}
    request = Path(desk) / "requests" / (path.stem + ".json")
    request_data = json.loads(request.read_text())
    expected_task = key[3:] if key.startswith("gh:") else key.replace(":", "/")
    if (
        not isinstance(request_data, dict)
        or request_data.get("taskId") != expected_task
    ):
        raise ValueError("起動依頼が台帳と一致しない")
    if key.startswith("gh:"):
        issue = "https://github.com/" + key[3:].replace("#", "/issues/")
        if issue not in request_data.get("documentRefs", []):
            raise ValueError("起動依頼のIssueが一致しない")
    state = command(["harnexus-crew", "state", "--request", str(request)])
    if (
        state.get("kind") != "launch"
        or state.get("taskId") != expected_task
        or state.get("workerThreadId") != worker
        or state.get("pending") is not None
        or state.get("pendingThreadId") is not None
    ):
        return {"sendable": False, "reason": "担当の起動記録を照合できない"}
    result = {"thread": worker, "sendable": not bool(state.get("autonomyGeneration"))}
    if not result["sendable"]:
        result["reason"] = "自律委任の担当は元のチャットで相談"
    value = morning_delivery.contents(
        morning_delivery.call(
            "read_thread", {"threadId": worker, "includeTurns": False}
        )
    )
    if not value or value.get("thread", {}).get("id") != worker:
        result.update(sendable=False, reason="担当のチャットを確認できない")
        return result
    thread = value["thread"]
    result["title"] = thread.get("title") or "担当"
    result["status"] = thread.get("status", {}).get("type", "unknown")
    return result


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
    last = command(["gh-loupe", "pr", "overview", pr])
    latest = last["data"]["pullRequest"]
    if (
        latest.get("headRefOid") != head
        or latest.get("baseRefOid") != base
        or latest.get("state") != pull.get("state")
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
            "ci": "CI未取得",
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
    if not labels:
        if not isinstance(count, int) or count < 1 or len(required_rows) != count:
            labels.append("必須CI未確認")
        elif any(row.get("bucket") != "pass" for row in required_rows):
            labels.append("必須CI未完了")
        else:
            labels.append("必須CI通過")
    return {
        "url": pr,
        "head": head,
        "base": base,
        "state": latest.get("state"),
        "draft": latest.get("isDraft"),
        "merge": latest.get("mergeStateStatus"),
        "ci": "・".join(labels),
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
                    "ci": "CI未取得",
                    "ciError": "確認中にPRが更新されました",
                    "checked": latest.get("observedAt"),
                }


def observe(desk, item, previous=None):
    entry, path = ledger(desk, item["key"])
    pr = entry.get("pr") or ""
    previous = previous or {}
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    result = {
        "status": entry.get("status", "unknown"),
        "next": entry.get("next_action", ""),
        "pr": None,
        "checked": now,
    }
    try:
        result["worker"] = owner(desk, item["key"], entry, path)
        result["workerChecked"] = now
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        result["worker"] = dict(previous.get("worker") or {})
        result["worker"].update(sendable=False, reason="担当を取得できません")
        result["workerChecked"] = previous.get("workerChecked")
        result["workerError"] = "担当を取得できません"
    if pr:
        try:
            result["pr"] = pr_snapshot(pr)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
            old = previous.get("pr")
            result["pr"] = old if old and old.get("url") == pr else None
            result["prError"] = "PRまたはCIを取得できません"
    return result
