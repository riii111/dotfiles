"""Deliver one reserved consultation through the existing Harnexus bridge."""

import json
import re
import subprocess


def call(tool, arguments):
    try:
        result = subprocess.run(
            ["harnexus", "call"],
            input=json.dumps({"tool": tool, "arguments": arguments}),
            capture_output=True,
            text=True,
            timeout=65,
        )
        data = json.loads(result.stdout)
        return data if isinstance(data, dict) else {"outcome": "unknown"}
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return {"outcome": "unknown"}


def contents(data):
    result = data.get("result")
    if (
        data.get("outcome") != "done"
        or not isinstance(result, dict)
        or result.get("isError")
    ):
        return None
    blocks = result.get("content")
    if not isinstance(blocks, list):
        return None
    for block in blocks:
        if isinstance(block, dict) and block.get("type") == "text":
            try:
                value = json.loads(block.get("text", ""))
            except (TypeError, ValueError):
                continue
            if isinstance(value, dict):
                return value
    return None


def thread_matches(value, worker):
    return bool(
        value
        and isinstance(value.get("thread"), dict)
        and value["thread"].get("id") == worker
    )


def send(worker, prompt):
    response = call("send_to_ordinary_thread", {"threadId": worker, "prompt": prompt})
    outcome = response.get("outcome")
    if outcome in ("not_sent", "invalid", "unsupported"):
        return "not_sent", None
    value = contents(response)
    if (
        value
        and value.get("threadId") == worker
        and isinstance(value.get("turnId"), str)
        and value["turnId"]
    ):
        return "sent", value["turnId"]
    return "unknown", None


def prompt(ident, item, head, body, mode, pr=None, base=None):
    return (
        "[朝報の相談 "
        + ident
        + "]\n対象: "
        + item
        + ("\nPR: " + pr if pr else "")
        + ("\n比較元: " + base if base else "")
        + ("\n対象版: " + head if head else "")
        + "\n種類: "
        + mode
        + "\n\n"
        + body
        + "\n\nこの相談からGitHubへの投稿やマージの許可を推測しないでください。"
        + "方針が変わった場合や合意が他のPRに影響する場合は、対象PR・決定・影響を元の正規の統括役に報告し、会話全文は転送しないでください。"
        + "報告を届けられなかった場合は最終回答で明示してください。"
        + "\n\n本人が決める具体的な問いが残る場合は、最終回答に「朝報の確認事項: 」から始まる1行で示してください。"
    )


def decision(text):
    matches = re.findall(
        r"^朝報の確認事項[:：][ \t]*(\S[^\r\n]{0,159})[ \t]*$", text, re.MULTILINE
    )
    return matches[0].strip() if len(matches) == 1 else None


def position(worker):
    value = contents(
        call(
            "read_thread",
            {
                "threadId": worker,
                "turnLimit": 1,
                "itemLimit": 1,
                "includeOutputs": False,
            },
        )
    )
    if not thread_matches(value, worker):
        raise ValueError("担当の送信前の位置を確認できません")
    turns = value.get("turns")
    if not isinstance(turns, list):
        raise ValueError("担当の送信前の位置を確認できません")
    if not turns:
        return "__empty__"
    if not isinstance(turns[0], dict):
        raise ValueError("担当の送信前の位置を確認できません")
    turn = turns[0].get("id")
    if not isinstance(turn, str) or not turn:
        raise ValueError("担当の送信前の位置を確認できません")
    return turn


def older_items(worker, turn_id, cursor):
    value = contents(
        call(
            "read_thread",
            {
                "threadId": worker,
                "itemCursor": cursor,
                "itemLimit": 100,
                "includeOutputs": False,
                "maxOutputCharsPerItem": 20000,
            },
        )
    )
    if (
        not value
        or value.get("threadId") != worker
        or value.get("turnId") != turn_id
        or not isinstance(value.get("items"), list)
        or any(not isinstance(item, dict) for item in value["items"])
        or value.get("nextItemCursor") == cursor
    ):
        return None
    return value


def find_delivery(worker, baseline, expected):
    if not baseline:
        return None
    cursor = None
    seen = set()
    matches = []
    found_boundary = baseline == "__empty__"
    while True:
        args = {
            "threadId": worker,
            "turnLimit": 10,
            "itemLimit": 100,
            "includeOutputs": False,
            "maxOutputCharsPerItem": 20000,
        }
        if cursor:
            args["cursor"] = cursor
        value = contents(call("read_thread", args))
        if not thread_matches(value, worker):
            return None
        turns = value.get("turns")
        if not isinstance(turns, list):
            return None
        for turn in turns:
            if not isinstance(turn, dict):
                return None
            ident = turn.get("id")
            if ident == baseline:
                found_boundary = True
                break
            if not isinstance(ident, str) or not ident:
                return None
            item_seen = set()
            while True:
                items = turn.get("items", [])
                if not isinstance(items, list) or any(
                    not isinstance(item, dict) for item in items
                ):
                    return None
                for item in items:
                    if item.get("type") != "userMessage":
                        continue
                    content = item.get("content", [])
                    if isinstance(content, list) and any(
                        isinstance(part, dict)
                        and part.get("type") == "text"
                        and isinstance(part.get("text"), str)
                        and expected in part["text"]
                        for part in content
                    ):
                        matches.append(ident)
                item_cursor = turn.get("nextItemCursor")
                if not item_cursor:
                    break
                if item_cursor in item_seen:
                    return None
                item_seen.add(item_cursor)
                older = older_items(worker, ident, item_cursor)
                if not older:
                    return None
                turn = older
        if found_boundary and baseline != "__empty__":
            break
        page = value.get("page") or {}
        if not isinstance(page, dict):
            return None
        cursor = page.get("nextCursor") if page.get("hasMore") else None
        if not cursor:
            break
        if cursor in seen:
            return None
        seen.add(cursor)
    return matches[0] if found_boundary and len(matches) == 1 else None


def observe_turn(worker, turn_id, expected):
    cursor = None
    seen = set()
    while True:
        args = {
            "threadId": worker,
            "turnLimit": 10,
            "includeOutputs": False,
            "itemLimit": 100,
            "maxOutputCharsPerItem": 20000,
        }
        if cursor:
            args["cursor"] = cursor
        value = contents(call("read_thread", args))
        if not thread_matches(value, worker):
            return "unavailable", None
        turns = value.get("turns")
        if not isinstance(turns, list):
            return "unavailable", None
        for turn in turns:
            if not isinstance(turn, dict):
                return "unavailable", None
            if turn.get("id") != turn_id:
                continue
            if turn.get("status") in ("failed", "interrupted", "cancelled"):
                return (
                    "stopped",
                    "担当の応答が完了しませんでした。元のチャットを確認してください。",
                )
            if turn.get("status") != "completed":
                return "pending", None
            item_seen = set()
            answer_text = None
            received = False
            while True:
                items = turn.get("items", [])
                if not isinstance(items, list) or any(
                    not isinstance(item, dict) for item in items
                ):
                    return "unavailable", None
                answers = [
                    item.get("text")
                    for item in items
                    if item.get("type") == "agentMessage"
                    and item.get("phase") == "final_answer"
                ]
                if answer_text is None and answers and isinstance(answers[-1], str):
                    answer_text = answers[-1]
                for item in items:
                    content = (
                        item.get("content", [])
                        if item.get("type") == "userMessage"
                        else []
                    )
                    if isinstance(content, list) and any(
                        isinstance(part, dict)
                        and part.get("type") == "text"
                        and isinstance(part.get("text"), str)
                        and expected in part["text"]
                        for part in content
                    ):
                        received = True
                if received and answer_text:
                    return "answered", answer_text
                item_cursor = turn.get("nextItemCursor")
                if not item_cursor:
                    if not received:
                        return (
                            "stopped",
                            "この依頼の受領を確認できません。元のチャットを確認してください。",
                        )
                    return (
                        "stopped",
                        "完了した応答に最終回答が見つかりません。元のチャットを確認してください。",
                    )
                if item_cursor in item_seen:
                    return "unavailable", None
                item_seen.add(item_cursor)
                older = older_items(worker, turn_id, item_cursor)
                if not older:
                    return "unavailable", None
                turn = older
        page = value.get("page") or {}
        if not isinstance(page, dict):
            return "unavailable", None
        next_cursor = page.get("nextCursor") if page.get("hasMore") else None
        if not next_cursor:
            return "unavailable", None
        if next_cursor in seen:
            return "unavailable", None
        seen.add(next_cursor)
        cursor = next_cursor
