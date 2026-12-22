"""Deliver one reserved consultation through the existing Harnexus bridge."""

import json
import re
import subprocess


class ReadUnavailable(ValueError):
    pass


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
        + (
            "\n質問には回答し、明確な修正依頼は許可範囲で実施してください。変更意図が曖昧な場合は着手前に確認してください。本人の判断が必要なら「朝報の確認事項（判断）: 」、操作が必要なら「朝報の確認事項（操作）: 」で1行にしてください。いずれもなければ「朝報の確認事項（なし）」と1行で書いてください。"
            if mode == "相談"
            else ""
        )
        + (
            ""
            if mode == "相談"
            else "\n\n本人が決める具体的な問いが残る場合は、最終回答に「朝報の確認事項: 」から始まる1行で示してください。"
        )
        + "\n最後に次の1行をそのまま添えてください。\n朝報の依頼番号: "
        + ident
    )


def question_state(text):
    matches = re.findall(
        r"^朝報の確認事項(?:（(判断|操作|なし)）)?(?:[:：][ \t]*(\S[^\r\n]{0,159})[ \t]*)?$",
        text,
        re.MULTILINE,
    )
    if len(matches) != 1:
        return False, None, None
    kind, body = matches[0]
    if kind == "なし" and not body:
        return True, None, None
    if kind == "なし" or not body:
        return False, None, None
    return True, body.strip(), {"判断": "decision", "操作": "action"}.get(kind)


def decision_data(text):
    _, body, kind = question_state(text)
    return body, kind


def decision(text):
    return decision_data(text)[0]


def receipt_state(text, ident):
    lines = text.rstrip().splitlines()
    markers = [
        line.strip() for line in lines if re.search(r"朝報の依頼番号\s*[:：]", line)
    ]
    if not markers:
        return "absent"
    if len(markers) == 1 and lines[-1].strip() == "朝報の依頼番号: " + ident:
        return "matching"
    return "conflict"


def has_receipt(text, ident):
    return receipt_state(text, ident) == "matching"


def clean_receipt(text, ident):
    if not has_receipt(text, ident):
        return text
    return "\n".join(text.rstrip().splitlines()[:-1]).rstrip() or text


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
        raise ReadUnavailable("会話の項目を取得できません")
    return value


def created_turn(worker, expected):
    cursor = None
    seen = set()
    oldest = None
    while len(seen) < 50:
        args = {
            "threadId": worker,
            "turnLimit": 10,
            "itemLimit": 1,
            "includeOutputs": False,
            "maxOutputCharsPerItem": 20000,
        }
        if cursor:
            args["cursor"] = cursor
        value = contents(call("read_thread", args))
        if not thread_matches(value, worker) or not isinstance(
            value["thread"].get("preview"), str
        ):
            raise ReadUnavailable("レビューの会話を取得できません")
        if expected not in value["thread"]["preview"]:
            return None
        turns, page = value.get("turns"), value.get("page")
        if (
            not isinstance(turns, list)
            or not isinstance(page, dict)
            or page.get("order") != "newest_first"
            or any(
                not isinstance(turn, dict)
                or not isinstance(turn.get("id"), str)
                or not turn["id"]
                for turn in turns
            )
        ):
            raise ReadUnavailable("レビューのターンを取得できません")
        if turns:
            oldest = turns[-1]["id"]
        if not page.get("hasMore"):
            return oldest
        cursor = page.get("nextCursor")
        if not isinstance(cursor, str) or not cursor or cursor in seen:
            raise ReadUnavailable("レビューのターンを取得できません")
        seen.add(cursor)
    raise ReadUnavailable("レビューの履歴が長すぎます")


def find_delivery(worker, baseline, expected):
    if not baseline:
        return None
    cursor = None
    seen = set()
    matches = []
    found_boundary = baseline == "__empty__"
    pages = 0
    while True:
        pages += 1
        if pages > 50:
            raise ReadUnavailable("会話の履歴が長すぎます")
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
            raise ReadUnavailable("会話を取得できません")
        turns = value.get("turns")
        if not isinstance(turns, list):
            raise ReadUnavailable("会話のターンを取得できません")
        for turn in turns:
            if not isinstance(turn, dict):
                raise ReadUnavailable("会話のターンを取得できません")
            ident = turn.get("id")
            if ident == baseline:
                found_boundary = True
                break
            if not isinstance(ident, str) or not ident:
                raise ReadUnavailable("会話のターンを取得できません")
            item_seen = set()
            while True:
                items = turn.get("items", [])
                if not isinstance(items, list) or any(
                    not isinstance(item, dict) for item in items
                ):
                    raise ReadUnavailable("会話の項目を取得できません")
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
                    raise ReadUnavailable("会話の項目を取得できません")
                item_seen.add(item_cursor)
                if len(item_seen) > 50:
                    raise ReadUnavailable("会話の項目が多すぎます")
                older = older_items(worker, ident, item_cursor)
                turn = older
        if found_boundary and baseline != "__empty__":
            break
        page = value.get("page")
        if not isinstance(page, dict) or not isinstance(page.get("hasMore"), bool):
            raise ReadUnavailable("会話のページを取得できません")
        cursor = page.get("nextCursor") if page.get("hasMore") else None
        if page.get("hasMore") and not cursor:
            raise ReadUnavailable("会話のページを取得できません")
        if not cursor:
            break
        if cursor in seen:
            raise ReadUnavailable("会話のページを取得できません")
        seen.add(cursor)
    return matches[0] if found_boundary and len(matches) == 1 else None


def find_receipt(worker, baseline, ident):
    if not baseline:
        return None
    cursor = None
    seen = set()
    boundary = baseline == "__empty__"
    matches = []
    for _ in range(50):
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
        if not thread_matches(value, worker) or not isinstance(
            value.get("turns"), list
        ):
            return None
        reached = False
        for turn in value["turns"]:
            if (
                not isinstance(turn, dict)
                or not isinstance(turn.get("id"), str)
                or not turn["id"]
            ):
                return None
            turn_id = turn["id"]
            reached = turn_id == baseline
            if turn.get("status") == "completed":
                item_seen = set()
                while True:
                    items = turn.get("items", [])
                    if not isinstance(items, list) or any(
                        not isinstance(item, dict) for item in items
                    ):
                        return None
                    for item in items:
                        text = item.get("text")
                        if (
                            item.get("type") == "agentMessage"
                            and item.get("phase") == "final_answer"
                            and isinstance(text, str)
                            and has_receipt(text, ident)
                        ):
                            matches.append((turn_id, text))
                    next_item = turn.get("nextItemCursor")
                    if not next_item:
                        break
                    if next_item in item_seen or len(item_seen) >= 50:
                        return None
                    item_seen.add(next_item)
                    turn = older_items(worker, turn_id, next_item)
                    if not turn:
                        return None
            if reached:
                boundary = True
                break
        if reached:
            break
        page = value.get("page")
        if not isinstance(page, dict) or not isinstance(page.get("hasMore"), bool):
            return None
        if not page.get("hasMore"):
            break
        cursor = page.get("nextCursor")
        if not isinstance(cursor, str) or not cursor or cursor in seen:
            return None
        seen.add(cursor)
    else:
        return None
    return matches[0] if boundary and len(matches) == 1 else None


def observe_turn(worker, turn_id):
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
            if turn.get("status") == "inProgress":
                return "pending", None
            if turn.get("status") != "completed":
                return "not_confirmed", None
            item_seen = set()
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
                if answers and isinstance(answers[-1], str) and answers[-1].strip():
                    return "answered", answers[-1]
                item_cursor = turn.get("nextItemCursor")
                if not item_cursor:
                    return (
                        "stopped",
                        "完了した応答に最終回答が見つかりません。元のチャットを確認してください。",
                    )
                if item_cursor in item_seen:
                    return "unavailable", None
                item_seen.add(item_cursor)
                try:
                    older = older_items(worker, turn_id, item_cursor)
                except ReadUnavailable:
                    return "unavailable", None
                turn = older
        page = value.get("page")
        if not isinstance(page, dict) or not isinstance(page.get("hasMore"), bool):
            return "unavailable", None
        next_cursor = page.get("nextCursor") if page.get("hasMore") else None
        if page.get("hasMore") and not next_cursor:
            return "unavailable", None
        if not next_cursor:
            return "not_found", None
        if next_cursor in seen:
            return "unavailable", None
        seen.add(next_cursor)
        cursor = next_cursor
