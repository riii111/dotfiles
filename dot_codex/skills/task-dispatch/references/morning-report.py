"""Serve a morning report and its consultations on loopback."""

import argparse
import concurrent.futures
import contextlib
import datetime as dt
import fcntl
import json
import os
import re
import secrets
import shlex
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import morning_delivery as delivery
import morning_observe as observe
import morning_store as store

THREAD = re.compile(r"[A-Za-z0-9_-]{1,128}\Z", re.ASCII)
LIMIT = 32768


def report_at(path):
    return observe.validate_report(json.loads(Path(path).read_text()))


def report_thread(report):
    thread = report["reportThread"]
    if not THREAD.fullmatch(thread) or thread != os.environ.get("CODEX_THREAD_ID"):
        raise ValueError("この報告スレッドと一致しません")
    return thread


def database(desk, thread):
    root = Path(desk) / "runs" / "morning"
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    return root / (thread + ".sqlite3")


def request_id(value):
    if not isinstance(value, str):
        raise ValueError("依頼番号が不正")
    parsed = uuid.UUID(value)
    if str(parsed) != value:
        raise ValueError("依頼番号が不正")
    return value


def text(value, maximum=16000):
    if not isinstance(value, str) or len(value) > maximum:
        raise ValueError("入力が不正")
    return value


def should_poll(state, wire_format):
    return state == "sent" or (state == "unknown" and wire_format != "raw")


def reconciliation_target(item, row):
    if not row:
        return None
    observation = json.loads(row["data"])
    worker = observation.get("worker") or {}
    if worker.get("status") in ("active", "inProgress") and not (
        row["error"] or observation.get("workerError")
    ):
        return None
    question_known = "question" in observation or bool(
        item.get("workerThread")
        and item.get("workerTurn")
        and item["workerThread"] == worker.get("thread")
        and item["workerTurn"] == worker.get("turnId")
    )
    if not (
        row["error"]
        or observation.get("workerError")
        or observation.get("completion") == "unknown"
        or (
            worker.get("turn") == "completed"
            and (
                not question_known
                or (not observation.get("pr") and not observation.get("completion"))
            )
        )
    ):
        return None
    return worker.get("thread") or "", worker.get("turnId") or ""


class App:
    def __init__(self, desk, report_path, thread, recover=True):
        self.desk = Path(desk)
        self.report_path = Path(report_path).resolve()
        self.thread = thread
        self.db_path = database(self.desk, thread)
        self.refresh_lock = threading.Lock()
        self.poll_lock = threading.Lock()
        self.polling = set()
        if not recover:
            return
        with self.db() as db:
            db.execute(
                "UPDATE consultations SET state='unknown' WHERE state='reserved'"
            )
            db.execute(
                "UPDATE questions SET dispatch='unknown' WHERE dispatch='reserved'"
            )
            db.execute(
                "UPDATE reconciliation SET state='delivery_unknown', reason='統括役への送達を確認できないため、送達を確認してから照合を再開する' WHERE state='reserved'"
            )
            rows = db.execute(
                "SELECT id, state, wire_format FROM consultations WHERE state IN ('sent', 'unknown')"
            ).fetchall()
        for row in rows:
            if should_poll(row["state"], row["wire_format"]):
                self.start_poll(row["id"])

    @contextlib.contextmanager
    def db(self):
        db = store.connect(self.db_path)
        try:
            with db:
                yield db
        finally:
            db.close()

    def report(self):
        report = report_at(self.report_path)
        if report["reportThread"] != self.thread:
            raise ValueError("報告スレッドが変わりました")
        return report

    def item(self, key):
        matches = [item for item in self.report()["items"] if item["key"] == key]
        if len(matches) != 1:
            raise ValueError("報告対象ではありません")
        return matches[0]

    def state(self):
        report = self.report()
        with self.db() as db:
            snapshots = {
                row["item"]: dict(row) for row in db.execute("SELECT * FROM snapshots")
            }
            drafts = {
                row["item"]: {"body": row["body"], "mode": row["mode"]}
                for row in db.execute("SELECT * FROM drafts")
            }
            consultations = [
                {
                    **dict(row),
                    "decisionKind": delivery.decision_data(row["answer"] or "")[1],
                }
                for row in db.execute("SELECT * FROM consultations ORDER BY created")
            ]
            questions = [
                {
                    **dict(row),
                    "data": json.loads(row["data"]),
                    "draft": json.loads(row["draft"]),
                    "answer": json.loads(row["answer"]) if row["answer"] else None,
                }
                for row in db.execute("SELECT * FROM questions ORDER BY rowid")
            ]
            team = [
                dict(row)
                for row in db.execute(
                    "SELECT * FROM team_requests WHERE report_thread=? ORDER BY created",
                    (self.thread,),
                )
            ]
            settings = {
                row["key"]: json.loads(row["value"])
                for row in db.execute("SELECT * FROM settings")
            }
            handoffs = {
                (row["item"], row["worker"], row["turn"]): dict(row)
                for row in db.execute("SELECT * FROM reconciliation")
            }
        for consultation in consultations:
            if should_poll(consultation["state"], consultation["wire_format"]):
                self.start_poll(consultation["id"])
        items = []
        for source in report["items"]:
            item = dict(source)
            item["reportRecordedAt"] = dt.datetime.fromtimestamp(
                self.report_path.stat().st_mtime, dt.timezone.utc
            ).isoformat()
            snap = snapshots.get(item["key"])
            if snap:
                observation = json.loads(snap["data"])
                worker = observation.get("worker") or {}
                handoff = handoffs.get(
                    (
                        item["key"],
                        worker.get("thread") or "",
                        worker.get("turnId") or "",
                    )
                )
                if handoff and handoff["state"] not in (
                    "resolved",
                    "superseded_unknown",
                ):
                    observation["handoff"] = {
                        "state": handoff["state"],
                        "reason": handoff["reason"],
                    }
                item["observation"] = observation
                item["checked"] = snap["checked"]
                errors = [
                    snap["error"],
                    observation.get("workerError"),
                    observation.get("prError"),
                    observation.get("reviewError"),
                    (observation.get("pr") or {}).get("ciError"),
                ]
                item["error"] = "・".join(x for x in errors if x)
            else:
                item["error"] = "未取得"
            items.append(item)
        return {
            "items": items,
            "drafts": drafts,
            "consultations": consultations,
            "questions": questions,
            "team": team,
            "excluded": settings.get("excluded", []),
            "teamSelected": settings.get("teamSelected", []),
            "dismissedQuestions": settings.get("dismissedQuestions", {}),
            "hideDone": settings.get("hideDone", False),
            "recentMerged": settings.get("recentMerged", []),
            "recentChanges": settings.get("recentChanges", []),
            "prGraph": settings.get("prGraph", []),
            "refreshing": self.refresh_lock.locked(),
        }

    def refresh(self, initial=False):
        if not self.refresh_lock.acquire(blocking=False):
            return
        with self.db() as db:
            store.setting(db, "refreshing", True)
        threading.Thread(target=self._refresh, args=(initial,), daemon=True).start()

    def _refresh(self, initial=False):
        try:
            report = self.report()
            items = report["items"]
            merged = []
            changes = []
            try:
                reviews = observe.crew_states() if items else {}
            except (
                OSError,
                subprocess.SubprocessError,
                ValueError,
                KeyError,
                TypeError,
            ):
                reviews = None

            def one(item):
                key = item["key"]
                with self.db() as db:
                    prior = db.execute(
                        "SELECT data FROM snapshots WHERE item=?", (key,)
                    ).fetchone()
                    assessments = [
                        dict(row)
                        for row in db.execute(
                            "SELECT worker,turn,data FROM assessments WHERE item=?",
                            (key,),
                        )
                    ]
                old = json.loads(prior["data"]) if prior else {}
                try:
                    value = observe.observe(self.desk, item, old, reviews, assessments)
                    old_pr, new_pr = old.get("pr") or {}, value.get("pr") or {}
                    if old:
                        labels = []
                        if (
                            "completion" in old
                            or (old.get("worker") or {}).get("turn") != "completed"
                        ) and old.get("completion") != value.get("completion"):
                            labels.append(
                                {"verified": "到達を確認", "stopped": "停止"}.get(
                                    value.get("completion"), "到達点の確認状況"
                                )
                            )
                        if (
                            (
                                "question" in old
                                or (old.get("worker") or {}).get("turn") != "completed"
                            )
                            and "question" in value
                            and (old.get("question"), old.get("questionKind"))
                            != (value.get("question"), value.get("questionKind"))
                        ):
                            labels.append("確認事項")
                        old_worker, new_worker = (
                            old.get("worker") or {},
                            value.get("worker") or {},
                        )
                        if (
                            new_worker.get("turn") == "completed"
                            and new_worker.get("report")
                            and (
                                old_worker.get("turn") != "completed"
                                or old_worker.get("report") != new_worker.get("report")
                                or (
                                    old_worker.get("turnId")
                                    and new_worker.get("turnId")
                                    and old_worker["turnId"] != new_worker["turnId"]
                                )
                                or (
                                    old_worker.get("reportAt")
                                    and new_worker.get("reportAt")
                                    and old_worker["reportAt"] != new_worker["reportAt"]
                                )
                            )
                        ):
                            labels.append("新しい回答")
                        if labels:
                            changes.append({"key": key, "labels": labels})
                    if (
                        old_pr.get("state")
                        and old_pr["state"] != "MERGED"
                        and new_pr.get("state") == "MERGED"
                    ):
                        merged.append(item["key"])
                    with self.db() as db:
                        store.snapshot(db, key, value, value["checked"])
                except (
                    OSError,
                    subprocess.SubprocessError,
                    ValueError,
                    KeyError,
                    TypeError,
                ):
                    with self.db() as db:
                        store.snapshot_error(db, key, "台帳または担当を取得できません")

            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(one, items))
            self.refresh_pr_graph(report)
            with self.db() as db:
                store.setting(db, "recentMerged", merged)
                store.setting(db, "recentChanges", changes)
            self.reconcile(items, notify=not initial)
            self.dispatch_questions()
        finally:
            with self.db() as db:
                store.setting(db, "refreshing", False)
            self.refresh_lock.release()

    def refresh_pr_graph(self, report):
        with self.db() as db:
            rows = {
                row["item"]: dict(row) for row in db.execute("SELECT * FROM snapshots")
            }
            old = db.execute(
                "SELECT value FROM settings WHERE key='prGraph'"
            ).fetchone()
            previous = (
                {entry["url"].lower(): entry for entry in json.loads(old["value"])}
                if old
                else {}
            )
        by_url = {}
        item_urls = {}
        for item in report["items"]:
            row = rows.get(item["key"])
            observation = json.loads(row["data"]) if row else {}
            url = observation.get("prUrl")
            if url:
                item_urls[item["key"]] = url
                by_url[url.lower()] = (
                    observation.get("pr"),
                    row.get("error") or observation.get("prError"),
                )
        entries = report.get("prGraph")
        if entries is None:
            grouped = {}
            for item in report["items"]:
                url = item_urls.get(item["key"])
                if not url:
                    continue
                entry = grouped.setdefault(url.lower(), {"url": url, "dependsOn": []})
                for dep in item.get("dependencies", []):
                    target = item_urls.get(dep)
                    if (
                        target
                        and target.lower() != url.lower()
                        and target.lower()
                        not in {v.lower() for v in entry["dependsOn"]}
                    ):
                        entry["dependsOn"].append(target)
            entries = list(grouped.values())
        entries = [
            {key: entry[key] for key in ("url", "dependsOn", "stage") if key in entry}
            for entry in entries
        ]
        if len(entries) < 2:
            with self.db() as db:
                store.setting(db, "prGraph", entries)
            return
        result = []
        for entry in entries:
            url = entry["url"]
            value = {**entry}
            try:
                if url.lower() in by_url:
                    snapshot, error = by_url[url.lower()]
                    if error or not snapshot:
                        raise ValueError("PRを更新できません")
                else:
                    snapshot = observe.pr_snapshot(url)
                value["snapshot"] = dict(snapshot)
                try:
                    value["branches"] = observe.graph_branches(url, snapshot)
                    value["title"] = value["branches"].get("title")
                except (
                    OSError,
                    subprocess.SubprocessError,
                    ValueError,
                    KeyError,
                    TypeError,
                ):
                    value["error"] = "PRの現在の対象版を確認できません"
                    if snapshot.get("state") == "MERGED":
                        prior = previous.get(url.lower(), {})
                        if prior.get("snapshot", {}).get(
                            "state"
                        ) == "MERGED" and prior.get("title"):
                            value["title"] = prior["title"]
                            value["titleStale"] = True
                        value["stale"] = True
                    else:
                        value.pop("snapshot", None)
            except (
                OSError,
                subprocess.SubprocessError,
                ValueError,
                KeyError,
                TypeError,
            ):
                value["error"] = "PRの状態を更新できません"
                value.pop("branches", None)
                prior = previous.get(url.lower(), {}).get("snapshot") or {}
                if prior.get("state") == "MERGED":
                    value["snapshot"] = prior
                    value["title"] = previous.get(url.lower(), {}).get("title")
                    value["titleStale"] = bool(value["title"])
                    value["stale"] = True
            result.append(value)
        with self.db() as db:
            store.setting(db, "prGraph", result)

    def reconcile(self, items, notify=True):
        request = str(uuid.uuid4())
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            for item in items:
                row = db.execute(
                    "SELECT data,error FROM snapshots WHERE item=?", (item["key"],)
                ).fetchone()
                target = reconciliation_target(item, row)
                db.execute(
                    "UPDATE reconciliation SET reason=NULL, state=CASE WHEN state IN ('delivery_unknown','reserved','superseded_unknown') THEN 'superseded_unknown' ELSE 'resolved' END WHERE item=? AND (worker != ? OR turn != ? OR ? = 0)",
                    (item["key"], *(target or ("", "")), int(target is not None)),
                )
                if target is None:
                    continue
                db.execute(
                    "INSERT INTO reconciliation VALUES (?, ?, ?, 'pending', NULL, ?) ON CONFLICT(item,worker,turn) DO UPDATE SET state=CASE WHEN state='resolved' THEN 'pending' WHEN state='superseded_unknown' THEN 'delivery_unknown' ELSE state END",
                    (item["key"], *target, request),
                )
            if not notify:
                return
            db.execute(
                "UPDATE reconciliation SET state='reserved', request=? WHERE state='pending'",
                (request,),
            )
            rows = db.execute(
                "SELECT item FROM reconciliation WHERE request=?", (request,)
            ).fetchall()
        if not rows:
            return
        command = (
            "python3 "
            + shlex.quote(str(Path(__file__).resolve()))
            + " --desk "
            + shlex.quote(str(self.desk))
            + " --report "
            + shlex.quote(str(self.report_path))
        )
        prompt = (
            "朝報の自動照合で保留になった案件を統括役として引き取ってください。対象: "
            + ", ".join(row["item"] for row in rows)
            + "\n担当の最新報告、対象コミット、検証結果と依頼範囲を照合し、"
            + "朝報画面の手順に従って reconcile-claim で引き取りを記録し、assess か reconcile-stop で結果を保存してください。"
            + "本人の判断が必要なときだけ具体的な問いを保存し、GitHubへの投稿やマージはしないでください。"
            + "\n対象と状態: "
            + command
            + " reconcile-list"
        )
        outcome, _ = delivery.send(self.thread, prompt)
        with self.db() as db:
            db.execute(
                "UPDATE reconciliation SET state=?, reason=? WHERE request=? AND state='reserved'",
                (
                    "sent" if outcome == "sent" else "delivery_unknown",
                    None
                    if outcome == "sent"
                    else "統括役への送達を確認できないため、送達を確認してから照合を再開する",
                    request,
                ),
            )

    def dispatch_questions(self):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            valid_items = {item["key"] for item in self.report()["items"]}
            rows = []
            for row in db.execute(
                "SELECT q.item,q.worker,q.turn,q.id,q.data,s.data AS snapshot,s.error FROM questions q JOIN snapshots s ON s.item=q.item WHERE q.state='open' AND q.dispatch IS NULL"
            ):
                snapshot = json.loads(row["snapshot"])
                if (
                    row["item"] in valid_items
                    and not row["error"]
                    and not snapshot.get("workerError")
                    and (snapshot.get("worker") or {}).get("thread") == row["worker"]
                    and json.loads(row["data"]).get("recipient", "unknown") != "person"
                ):
                    rows.append(dict(row))
            for row in rows:
                db.execute(
                    "UPDATE questions SET dispatch='reserved' WHERE item=? AND worker=? AND turn=? AND id=? AND dispatch IS NULL",
                    (row["item"], row["worker"], row["turn"], row["id"]),
                )
        if not rows:
            return
        command = (
            "python3 "
            + shlex.quote(str(Path(__file__).resolve()))
            + " --desk "
            + shlex.quote(str(self.desk))
            + " --report "
            + shlex.quote(str(self.report_path))
        )
        prompt = (
            "朝報の確認事項を統括役として振り分けてください。本人の許可や操作が不要な相談は引き取り、担当に回答してください。本人が必要な場合は問いを差し戻してください。\n"
            + command
            + " question-list\n各操作は朝報の手順に従ってください。GitHubへの投稿やマージの許可は推測しないでください。"
        )
        outcome, _ = delivery.send(self.thread, prompt)
        with self.db() as db:
            for row in rows:
                db.execute(
                    "UPDATE questions SET dispatch=? WHERE item=? AND worker=? AND turn=? AND id=? AND dispatch='reserved'",
                    (
                        "sent"
                        if outcome == "sent"
                        else "unknown"
                        if outcome == "unknown"
                        else None,
                        row["item"],
                        row["worker"],
                        row["turn"],
                        row["id"],
                    ),
                )

    def send(self, data, question=None, hold=False, synchronous=False):
        key = text(data.get("item"), 512)
        item = self.item(key)
        ident = request_id(data.get("id"))
        body, mode = text(data.get("body")), data.get("mode")
        displayed = data.get("displayed")
        if not isinstance(displayed, dict):
            raise ValueError("表示中の担当と対象版を確認できません")
        if not body.strip() or mode not in ("質問", "修正依頼", "相談"):
            raise ValueError("相談内容を入力してください")
        with self.db() as db:
            existing = db.execute(
                "SELECT * FROM consultations WHERE id=?", (ident,)
            ).fetchone()
            snap = db.execute("SELECT * FROM snapshots WHERE item=?", (key,)).fetchone()
        if existing:
            original = {
                "worker": existing["worker"],
                "pr": existing["pr"],
                "base": existing["base"],
                "head": existing["head"],
            }
            if (existing["item"], existing["body"], existing["mode"]) != (
                key,
                body,
                mode,
            ) or displayed != original:
                raise ValueError("依頼番号が重複しています")
            if question:
                with self.db() as db:
                    row = db.execute(
                        "SELECT answer FROM questions WHERE item=? AND worker=? AND turn=? AND id=? AND data=?",
                        (key, displayed["worker"], *question),
                    ).fetchone()
                if (
                    not row
                    or not row["answer"]
                    or json.loads(row["answer"]).get("request") != ident
                ):
                    raise ValueError("確認事項が一致しません")
            return {"id": ident, "reused": True}
        if not snap or snap["error"]:
            raise ValueError("更新して担当と対象版を確認してください")
        old = json.loads(snap["data"])
        if old.get("workerError") or old.get("prError"):
            raise ValueError("担当または対象版を取得できません")
        old_worker = old.get("worker") or {}
        old_pr = old.get("pr") or {}
        expected = {
            "worker": old_worker.get("thread"),
            "pr": old_pr.get("url"),
            "base": old_pr.get("base"),
            "head": old_pr.get("head"),
        }
        if displayed != expected:
            raise ValueError(
                "表示後に担当または対象版が変わりました。更新して確認してください"
            )
        entry, path = observe.ledger(self.desk, key)
        worker = observe.owner(self.desk, key, entry, path)
        previous_worker = old.get("worker") or {}
        if not worker.get("sendable") or worker.get("thread") != previous_worker.get(
            "thread"
        ):
            raise ValueError(
                worker.get("reason") or "担当が変わりました。更新してください"
            )
        if question and (
            not worker.get("turnId")
            or worker.get("turnId") != previous_worker.get("turnId")
        ):
            raise ValueError("担当のターンが変わりました。更新してください")
        prior_pr = old.get("pr")
        pr_url = entry.get("pr") or ""
        if pr_url != (prior_pr or {}).get("url", ""):
            raise ValueError("対象PRが変わりました。更新してください")
        current = observe.pr_snapshot(pr_url) if pr_url else None
        if current and (current["head"], current["base"]) != (
            prior_pr["head"],
            prior_pr["base"],
        ):
            raise ValueError("対象版が変わりました。更新して差分を確認してください")
        head = current["head"] if current else None
        base = current["base"] if current else None
        baseline = delivery.position(worker["thread"])
        if question and baseline != worker.get("turnId"):
            raise ValueError("担当のターンが変わりました。更新してください")
        try:
            with self.db() as db:
                db.execute("BEGIN IMMEDIATE")
                duplicate = (
                    None
                    if question
                    else db.execute(
                        "SELECT id FROM consultations WHERE item=? AND worker=? AND head IS ? AND base IS ? AND pr IS ? AND body=? AND state IN ('reserved','unknown','sent','unread','read') ORDER BY created LIMIT 1",
                        (key, worker["thread"], head, base, pr_url or None, body),
                    ).fetchone()
                )
                if duplicate:
                    return {"id": duplicate["id"], "reused": True}
                created = store.reserve(
                    db,
                    ident,
                    key,
                    worker["thread"],
                    head,
                    body,
                    mode,
                    baseline,
                    pr_url or None,
                    base,
                    question,
                    hold,
                    "raw",
                )
        except sqlite3.IntegrityError:
            raise ValueError("同じ担当への相談が未完了です") from None
        if created:
            arguments = (
                ident,
                item,
                worker["thread"],
                head,
                body,
                mode,
                pr_url or None,
                base,
                baseline,
                "raw",
            )
            if synchronous:
                self._send(*arguments)
            else:
                threading.Thread(target=self._send, args=arguments, daemon=True).start()
        return {"id": ident, "reused": not created}

    def _send(
        self,
        ident,
        item,
        worker,
        head,
        body,
        mode,
        pr,
        base,
        baseline,
        wire_format="legacy",
    ):
        context = item["key"]
        prompt = (
            body
            if wire_format == "raw"
            else delivery.prompt(ident, context, head, body, mode, pr, base)
        )
        try:
            outcome, turn = delivery.send(worker, prompt)
        except Exception:
            outcome, turn = "unknown", None
        if outcome == "sent" and turn == baseline:
            outcome = "unknown"
        with self.db() as db:
            store.delivery(db, ident, outcome, turn)
        if should_poll(outcome, wire_format):
            self.start_poll(ident)

    def start_poll(self, ident):
        with self.poll_lock:
            if ident in self.polling:
                return
            self.polling.add(ident)
        threading.Thread(target=self._poll, args=(ident,), daemon=True).start()

    def _poll(self, ident):
        try:
            while True:
                with self.db() as db:
                    row = db.execute(
                        "SELECT * FROM consultations WHERE id=?", (ident,)
                    ).fetchone()
                if not row or not should_poll(row["state"], row["wire_format"]):
                    return
                if row["state"] == "unknown":
                    prompt = delivery.prompt(
                        row["id"],
                        row["item"],
                        row["head"],
                        row["body"],
                        row["mode"],
                        row["pr"],
                        row["base"],
                    )
                    if row["turn"]:
                        status, response = delivery.observe_turn(
                            row["worker"], row["turn"]
                        )
                        if (
                            status == "answered"
                            and response
                            and delivery.receipt_state(response, ident) == "conflict"
                        ):
                            with self.db() as db:
                                store.conflict(db, ident, row["turn"])
                            return
                        if (
                            status == "answered"
                            and response
                            and delivery.has_receipt(response, ident)
                        ):
                            response = delivery.clean_receipt(response, ident)
                            with self.db() as db:
                                store.answer_uncertain_turn(
                                    db,
                                    ident,
                                    row["turn"],
                                    response,
                                    delivery.decision(response),
                                )
                            return
                        time.sleep(15)
                        continue
                    try:
                        receipt = delivery.find_receipt(
                            row["worker"], row["baseline"], ident
                        )
                    except delivery.ReadUnavailable:
                        time.sleep(15)
                        continue
                    if receipt:
                        receipt_turn, response = receipt
                        response = delivery.clean_receipt(response, ident)
                        with self.db() as db:
                            store.answer_uncertain_turn(
                                db,
                                ident,
                                receipt_turn,
                                response,
                                delivery.decision(response),
                            )
                        return
                    try:
                        turn = delivery.find_delivery(
                            row["worker"], row["baseline"], prompt
                        )
                    except delivery.ReadUnavailable:
                        time.sleep(15)
                        continue
                    if turn:
                        with self.db() as db:
                            store.reconciled(db, ident, turn)
                        continue
                    time.sleep(15)
                    continue
                status, answer = delivery.observe_turn(row["worker"], row["turn"])
                if status in ("answered", "stopped") and answer:
                    with self.db() as db:
                        if status == "answered":
                            if (
                                row["wire_format"] != "raw"
                                and delivery.receipt_state(answer, ident) == "conflict"
                            ):
                                store.conflict(db, ident, row["turn"])
                                return
                            if row["wire_format"] != "raw":
                                answer = delivery.clean_receipt(answer, ident)
                            store.answer(
                                db,
                                ident,
                                row["turn"],
                                answer,
                                delivery.decision(answer),
                            )
                        else:
                            store.stopped(db, ident, row["turn"], answer)
                    return
                time.sleep(5 if status == "pending" else 15)
        finally:
            with self.poll_lock:
                self.polling.discard(ident)

    def question_action(self, name, data):
        key = text(data.get("item"), 512)
        self.item(key)
        worker = text(data.get("worker"), 128)
        turn = text(data.get("turn"), 128)
        qid = text(data.get("questionId"), 128)
        with self.db() as db:
            row = db.execute(
                "SELECT * FROM questions WHERE item=? AND worker=? AND turn=? AND id=?",
                (key, worker, turn, qid),
            ).fetchone()
        if not row:
            raise ValueError("確認事項が見つかりません")
        question = json.loads(row["data"])
        if not observe.valid_questions([question]):
            raise ValueError("確認事項の形式を確認してください")
        if name == "question-draft":
            draft = data.get("draft")
            if (
                not isinstance(draft, dict)
                or any(not isinstance(v, str) or len(v) > 4000 for v in draft.values())
                or set(draft) - {"choice", "other"}
            ):
                raise ValueError("下書きが不正です")
            with self.db() as db:
                db.execute(
                    "UPDATE questions SET draft=? WHERE item=? AND worker=? AND turn=? AND id=? AND state='open' AND pending IS NULL",
                    (json.dumps(draft, ensure_ascii=False), key, worker, turn, qid),
                )
            return {}
        if question.get("recipient", "unknown") != "person":
            raise ValueError("回答先を確認してください")
        displayed = data.get("displayed")
        if not isinstance(displayed, dict) or displayed.get("worker") != worker:
            raise ValueError("担当が一致しません")
        snapshot = (
            next(i for i in self.state()["items"] if i["key"] == key).get("observation")
            or {}
        )
        if not data.get("currentTurn") or data["currentTurn"] != (
            snapshot.get("worker") or {}
        ).get("turnId"):
            raise ValueError("担当のターンが変わりました。更新してください")
        if question["kind"] == "action" and not question["notify"]:
            entry, path = observe.ledger(self.desk, key)
            current = observe.owner(self.desk, key, entry, path)
            previous = snapshot.get("worker") or {}
            if (
                current.get("thread") != worker
                or not current.get("turnId")
                or current.get("turnId") != previous.get("turnId")
                or data.get("currentTurn") != current.get("turnId")
            ):
                raise ValueError("担当が変わりました")
            with self.db() as db:
                changed = db.execute(
                    "UPDATE questions SET state='completed', answer=? WHERE item=? AND worker=? AND turn=? AND id=? AND data=? AND state='open' AND pending IS NULL",
                    (
                        json.dumps(
                            {"body": "対応した", "hold": False}, ensure_ascii=False
                        ),
                        key,
                        worker,
                        turn,
                        qid,
                        row["data"],
                    ),
                ).rowcount
            if not changed:
                raise ValueError("確認事項は対応済みです")
            return {}
        choice = text(data.get("choice", ""), 4000).strip()
        other = text(data.get("other", ""), 4000).strip()
        options = question.get("options", [])
        if question["kind"] == "action":
            answer, hold = "対応した", False
        elif choice == "__hold__":
            answer, hold = "保留する", True
        elif choice == "__other__" or not options:
            answer, hold = other, other in ("保留", "保留する")
        else:
            selected = next(
                (option for option in options if option["text"].strip() == choice), None
            )
            if not selected:
                raise ValueError("選択肢が一致しません")
            answer, hold = (
                choice,
                selected.get("kind") == "hold"
                or choice
                in (
                    "保留",
                    "保留する",
                    "一旦保留",
                ),
            )
        if not answer:
            raise ValueError("回答を入力してください")
        body = "対象の問い: " + question["text"] + "\n回答: " + answer
        return self.send(
            {
                "item": key,
                "id": data.get("id"),
                "body": body,
                "mode": "相談",
                "displayed": displayed,
            },
            question=(turn, qid, row["data"]),
            hold=hold,
        )

    def action(self, name, data):
        if name in ("question-draft", "question-answer"):
            return self.question_action(name, data)
        if not isinstance(data, dict):
            raise ValueError("入力が不正")
        if name == "refresh":
            self.refresh()
            return {}
        if name == "draft":
            key = text(data.get("item"), 512)
            if key != "__team__":
                self.item(key)
            with self.db() as db:
                store.save_draft(db, key, text(data.get("body")), data.get("mode"))
            return {}
        if name == "send":
            return self.send(data)
        if name == "dismiss-question":
            item = self.item(text(data.get("item"), 512))
            current = next(i for i in self.state()["items"] if i["key"] == item["key"])
            observation = current.get("observation") or {}
            worker = observation.get("worker") or {}
            initial = (
                item.get("question", "")
                if (
                    item.get("workerThread")
                    and item.get("workerThread") == worker.get("thread")
                    and item.get("workerTurn")
                    and item.get("workerTurn") == worker.get("turnId")
                )
                else ""
            )
            question = observation.get("unassignedAction") or observation.get(
                "question", initial
            )
            if (
                not question
                or question != data.get("question")
                or data.get("worker") != worker.get("thread")
                or data.get("turn") != worker.get("turnId")
            ):
                raise ValueError("確認事項がありません")
            with self.db() as db:
                row = db.execute(
                    "SELECT value FROM settings WHERE key='dismissedQuestions'"
                ).fetchone()
                dismissed = json.loads(row["value"]) if row else {}
                identity = {
                    "question": question,
                    "worker": worker.get("thread"),
                    "turn": worker.get("turnId"),
                }
                if data.get("resolved", True):
                    dismissed[item["key"]] = identity
                else:
                    previous = dismissed.get(item["key"])
                    legacy = (
                        isinstance(previous, str)
                        and previous == question
                        and item.get("workerThread") == worker.get("thread")
                        and item.get("workerTurn") == worker.get("turnId")
                    )
                    if (
                        not worker.get("thread")
                        or not worker.get("turnId")
                        or not (previous == identity or legacy)
                    ):
                        raise ValueError("確認事項が変わりました。更新してください")
                    dismissed.pop(item["key"])
                store.setting(db, "dismissedQuestions", dismissed)
            return {}
        if name in ("mark", "team-mark"):
            ident = request_id(data.get("id"))
            with self.db() as db:
                changed = (
                    store.mark(db, ident, data.get("state"))
                    if name == "mark"
                    else store.team_mark(db, ident, data.get("state"))
                )
            if not changed:
                raise ValueError("状態が変わりました。更新してください")
            return {}
        if name in ("exclude", "team-selection"):
            field = "groups" if name == "exclude" else "items"
            values = data.get(field)
            report = self.report()
            allowed = {
                item["group"] if name == "exclude" else item["key"]
                for item in report["items"]
            }
            if not isinstance(values, list) or any(
                not isinstance(v, str) or v not in allowed for v in values
            ):
                raise ValueError("選択対象が不正")
            if name == "exclude" and not isinstance(data.get("hideDone"), bool):
                raise ValueError("完了項目の設定が不正")
            with self.db() as db:
                if name == "team-selection":
                    db.execute("BEGIN IMMEDIATE")
                    row = db.execute(
                        "SELECT value FROM settings WHERE key='excluded'"
                    ).fetchone()
                    excluded = json.loads(row["value"]) if row else []
                    if any(
                        item["key"] in values and item["group"] in excluded
                        for item in report["items"]
                    ):
                        raise ValueError("除外中の項目は選択できません")
                store.setting(
                    db,
                    "excluded" if name == "exclude" else "teamSelected",
                    list(dict.fromkeys(values)),
                )
                if name == "exclude":
                    store.setting(db, "hideDone", data["hideDone"])
            return {}
        if name == "team":
            ident, body, keys = (
                request_id(data.get("id")),
                text(data.get("body")),
                data.get("items"),
            )
            if not isinstance(keys, list) or not keys or len(set(keys)) != len(keys):
                raise ValueError("相談対象を選択してください")
            targets = []
            with self.db() as db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute(
                    "SELECT value FROM settings WHERE key='excluded'"
                ).fetchone()
                excluded = json.loads(row["value"]) if row else []
                for key in keys:
                    item = self.item(key)
                    if item["group"] in excluded:
                        raise ValueError("除外中の項目は相談できません")
                    row = db.execute(
                        "SELECT data FROM snapshots WHERE item=?", (key,)
                    ).fetchone()
                    value = json.loads(row["data"]) if row else {}
                    targets.append(
                        {"key": key, "title": item["title"], "pr": value.get("pr")}
                    )
                ident, created = store.team_reserve(
                    db, ident, self.thread, targets, body
                )
                db.execute(
                    "DELETE FROM drafts WHERE item='__team__' AND body=?", (body,)
                )
                count = db.execute(
                    "SELECT count(*) FROM team_requests WHERE report_thread=? AND state='waiting'",
                    (self.thread,),
                ).fetchone()[0]
            return {"id": ident, "waiting": count, "reused": not created}
        raise ValueError("不明な操作")


def handler(app, token):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def emit(self, code, value, mime="application/json"):
            raw = (
                value
                if isinstance(value, bytes)
                else json.dumps(value, ensure_ascii=False).encode()
            )
            self.send_response(code)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            )
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if self.headers.get("Host") != self.server.expected_host:
                return self.emit(403, {"error": "アクセスできません"})
            if self.path == token:
                return self.emit(
                    200,
                    Path(__file__).with_name("morning.html").read_bytes(),
                    "text/html",
                )
            if self.path == token + "state":
                try:
                    return self.emit(200, app.state())
                except (OSError, ValueError, sqlite3.Error):
                    return self.emit(503, {"error": "報告を読み取れません"})
            return self.emit(404, {"error": "見つかりません"})

        def do_POST(self):
            origin = "http://" + self.server.expected_host
            if (
                self.headers.get("Host") != self.server.expected_host
                or self.headers.get("Origin") != origin
                or self.headers.get("Content-Type") != "application/json"
                or not self.path.startswith(token)
            ):
                return self.emit(403, {"error": "アクセスできません"})
            try:
                length = int(self.headers.get("Content-Length", "-1"))
                if length < 0 or length > LIMIT:
                    raise ValueError("入力が長すぎます")
                data = json.loads(self.rfile.read(length))
                return self.emit(200, app.action(self.path[len(token) :], data))
            except ValueError as exc:
                return self.emit(409, {"error": str(exc) or "入力を確認してください"})
            except (TypeError, KeyError, sqlite3.Error):
                return self.emit(
                    409,
                    {
                        "error": "操作を完了できません。入力・担当・対象版を確認してください。"
                    },
                )
            except (OSError, subprocess.SubprocessError):
                return self.emit(503, {"error": "担当または対象版を取得できません"})

    return Handler


def serve(desk, report_path):
    report = report_at(report_path)
    thread = report_thread(report)
    path = database(desk, thread)
    lock = path.with_suffix(".lock").open("a+")
    metadata = path.with_suffix(".json")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        previous = json.loads(metadata.read_text())
        if previous.get("report") != str(Path(report_path).resolve()):
            raise ValueError("同じスレッドで別の報告が開いています")
        print(previous["url"], flush=True)
        return
    app = App(desk, report_path, thread)
    token = "/" + secrets.token_urlsafe(24) + "/"
    with ThreadingHTTPServer(("127.0.0.1", 0), handler(app, token)) as server:
        server.expected_host = "127.0.0.1:" + str(server.server_port)
        url = "http://" + server.expected_host + token
        fd = os.open(metadata, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w") as output:
            json.dump(
                {
                    "url": url,
                    "report": str(Path(report_path).resolve()),
                    "pid": os.getpid(),
                },
                output,
            )
        app.refresh(initial=True)
        print(url, flush=True)
        server.serve_forever()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--desk", type=Path, default=Path.home() / "agent-desk")
    parser.add_argument("--report", required=True, type=Path)
    sub = parser.add_subparsers(dest="operation", required=True)
    sub.add_parser("serve")
    sub.add_parser("start")
    read = sub.add_parser("team-read")
    read.add_argument("id", nargs="?")
    reply = sub.add_parser("team-reply")
    reply.add_argument("id")
    worker = sub.add_parser("worker-info")
    worker.add_argument("key")
    assessment = sub.add_parser("assess")
    assessment.add_argument("key")
    assessment.add_argument("worker")
    assessment.add_argument("turn")
    sub.add_parser("reconcile-list")
    stopped = sub.add_parser("reconcile-stop")
    stopped.add_argument("key")
    stopped.add_argument("worker")
    stopped.add_argument("turn")
    stopped.add_argument("reason")
    claim = sub.add_parser("reconcile-claim")
    claim.add_argument("key")
    claim.add_argument("worker")
    claim.add_argument("turn")
    sub.add_parser("question-list")
    for operation in ("question-claim", "question-reply", "question-escalate"):
        question_parser = sub.add_parser(operation)
        question_parser.add_argument("key")
        question_parser.add_argument("worker")
        question_parser.add_argument("turn")
        question_parser.add_argument("id")
    args = parser.parse_args()
    report = report_at(args.report)
    thread = report_thread(report)
    if args.operation == "serve":
        serve(args.desk, args.report)
    elif args.operation == "start":
        command = [
            sys.executable,
            str(Path(__file__).resolve()),
            "--desk",
            str(args.desk),
            "--report",
            str(args.report),
            "serve",
        ]
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            start_new_session=True,
        )
        line = process.stdout.readline().strip()
        if not line.startswith("http://127.0.0.1:"):
            raise ValueError("画面を開始できません")
        print(line)
    elif args.operation == "question-list":
        with contextlib.closing(store.connect(database(args.desk, thread))) as db:
            rows = [
                dict(row)
                for row in db.execute(
                    "SELECT * FROM questions WHERE state IN ('open','claimed') ORDER BY rowid"
                )
            ]
        for row in rows:
            row["data"] = json.loads(row["data"])
            row.pop("draft")
        print(json.dumps(rows, ensure_ascii=False))
    elif args.operation in ("question-claim", "question-reply", "question-escalate"):
        if not any(item["key"] == args.key for item in report["items"]):
            raise ValueError("報告対象ではありません")
        target = (args.key, args.worker, args.turn, args.id)
        with contextlib.closing(store.connect(database(args.desk, thread))) as db, db:
            row = db.execute(
                "SELECT * FROM questions WHERE item=? AND worker=? AND turn=? AND id=?",
                target,
            ).fetchone()
            snapshot = db.execute(
                "SELECT data,error FROM snapshots WHERE item=?", (args.key,)
            ).fetchone()
            if not row or not snapshot or snapshot["error"]:
                raise ValueError("確認事項または担当を確認できません")
            current = json.loads(snapshot["data"])
            if (
                current.get("workerError")
                or (current.get("worker") or {}).get("thread") != args.worker
            ):
                raise ValueError("担当が変わりました")
            question = json.loads(row["data"])
            if question.get("recipient", "unknown") == "person":
                raise ValueError("本人宛ての確認事項です")
            if args.operation == "question-claim":
                changed = db.execute(
                    "UPDATE questions SET state='claimed' WHERE item=? AND worker=? AND turn=? AND id=? AND state='open' AND pending IS NULL",
                    target,
                ).rowcount
                if not changed:
                    raise ValueError("確認事項を引き取れません")
                print(json.dumps({"state": "claimed"}))
            elif args.operation == "question-escalate":
                source = sys.stdin.read(LIMIT + 1)
                proposed = json.loads(source)
                if len(source) > LIMIT or not isinstance(proposed, dict):
                    raise ValueError("差戻しが不正です")
                proposed.update(id=args.id, recipient="person")
                if not observe.valid_questions([proposed]):
                    raise ValueError("差戻しが不正です")
                changed = db.execute(
                    "UPDATE questions SET state='open', data=?, dispatch=NULL, draft='{}' WHERE item=? AND worker=? AND turn=? AND id=? AND state='claimed' AND pending IS NULL",
                    (json.dumps(proposed, ensure_ascii=False), *target),
                ).rowcount
                if not changed:
                    raise ValueError("引き取り済みの確認事項ではありません")
                print(json.dumps({"state": "open"}))
            else:
                if row["state"] != "claimed" or row["pending"]:
                    raise ValueError("引き取り済みの確認事項ではありません")
                body = sys.stdin.read(LIMIT + 1).strip()
                if not body or len(body) > 16000:
                    raise ValueError("回答が不正です")
                pr = current.get("pr") or {}
                displayed = {
                    "worker": args.worker,
                    "pr": pr.get("url"),
                    "base": pr.get("base"),
                    "head": pr.get("head"),
                }
        if args.operation == "question-reply":
            app = App(args.desk, args.report, thread, recover=False)
            result = app.send(
                {
                    "item": args.key,
                    "id": str(uuid.uuid4()),
                    "mode": "相談",
                    "displayed": displayed,
                    "body": "統括役から手順相談への回答\n対象の問い: "
                    + question["text"]
                    + "\n回答: "
                    + body
                    + "\n本人の許可ではありません。",
                },
                question=(args.turn, args.id, row["data"]),
                synchronous=True,
            )
            with app.db() as db:
                sent = db.execute(
                    "SELECT state FROM consultations WHERE id=?", (result["id"],)
                ).fetchone()
            print(json.dumps({"id": result["id"], "state": sent["state"]}))
    elif args.operation == "assess":
        item = next((i for i in report["items"] if i["key"] == args.key), None)
        if not item:
            raise ValueError("報告対象ではありません")
        entry, path = observe.ledger(args.desk, args.key)
        worker = observe.owner(args.desk, args.key, entry, path)
        if (
            worker.get("thread") != args.worker
            or worker.get("turnId") != args.turn
            or worker.get("turn") != "completed"
            or worker.get("status") in ("active", "inProgress")
        ):
            raise ValueError("担当または対象ターンが一致しません")
        source = sys.stdin.read(LIMIT + 1)
        record = observe.result_record("朝報結果: " + source.strip())
        if len(source) > LIMIT or not record:
            raise ValueError("判定の形式が不正です")
        with store.connect(database(args.desk, thread)) as db:
            db.execute("BEGIN IMMEDIATE")
            snapshot = db.execute(
                "SELECT data,error FROM snapshots WHERE item=?", (args.key,)
            ).fetchone()
            previous = json.loads(snapshot["data"]) if snapshot else {}
            old = db.execute(
                "SELECT data FROM assessments WHERE item=? AND worker=? AND turn=?",
                (args.key, args.worker, args.turn),
            ).fetchone()
            merged = {
                **(observe.result_record(worker.get("report")) or {}),
                **(json.loads(old["data"]) if old else {}),
                **record,
            }
            if not observe.result_record(
                "朝報結果: " + json.dumps(merged, ensure_ascii=False)
            ):
                raise ValueError("判定の形式が不正です")
            worker["completionTarget"] = observe.completion_scope(entry, worker, merged)
            assessed = observe.assess(entry, args.key, worker, merged, previous)
            if not assessed or (
                merged.get("outcome") == "completed"
                and not entry.get("pr")
                and assessed.get("completion") != "verified"
            ):
                raise ValueError("到達の根拠を照合できません")
            db.execute(
                "INSERT INTO assessments VALUES (?, ?, ?, ?) ON CONFLICT(item,worker,turn) DO UPDATE SET data=excluded.data",
                (
                    args.key,
                    args.worker,
                    args.turn,
                    json.dumps(merged, ensure_ascii=False),
                ),
            )
            if (
                snapshot
                and (previous.get("worker") or {}).get("thread") == args.worker
                and (previous.get("worker") or {}).get("turnId") == args.turn
            ):
                if entry.get("pr") and previous.get("completion") == "unknown":
                    previous.pop("completion")
                    previous.pop("completionReason", None)
                previous.update(assessed)
                if not reconciliation_target(
                    item, {"data": json.dumps(previous), "error": snapshot["error"]}
                ):
                    db.execute(
                        "UPDATE reconciliation SET state='resolved', reason=NULL WHERE item=? AND worker=? AND turn=?",
                        (args.key, args.worker, args.turn),
                    )
                db.execute(
                    "UPDATE snapshots SET data=? WHERE item=?",
                    (json.dumps(previous, ensure_ascii=False), args.key),
                )
        print(json.dumps(assessed, ensure_ascii=False))
    elif args.operation == "reconcile-list":
        with store.connect(database(args.desk, thread)) as db:
            refreshing = db.execute(
                "SELECT value FROM settings WHERE key='refreshing'"
            ).fetchone()
            if refreshing and json.loads(refreshing["value"]):
                raise ValueError("一覧を取得中です。取得後に再実行してください")
            items = {item["key"]: item for item in report["items"]}
            rows = []
            for row in db.execute(
                "SELECT r.item,r.worker,r.turn,r.state,r.reason,s.data,s.error FROM reconciliation r JOIN snapshots s ON s.item=r.item WHERE r.state NOT IN ('resolved','superseded_unknown') ORDER BY r.rowid"
            ):
                item = items.get(row["item"])
                if item and reconciliation_target(item, row) == (
                    row["worker"],
                    row["turn"],
                ):
                    rows.append(
                        {
                            key: row[key]
                            for key in ("item", "worker", "turn", "state", "reason")
                        }
                    )
        print(json.dumps(rows, ensure_ascii=False))
    elif args.operation == "reconcile-claim":
        if not any(item["key"] == args.key for item in report["items"]):
            raise ValueError("報告対象ではありません")
        with store.connect(database(args.desk, thread)) as db:
            item = next(item for item in report["items"] if item["key"] == args.key)
            snapshot = db.execute(
                "SELECT data,error FROM snapshots WHERE item=?", (args.key,)
            ).fetchone()
            if reconciliation_target(item, snapshot) != (args.worker, args.turn):
                raise ValueError("照合対象が更新されました")
            changed = db.execute(
                "UPDATE reconciliation SET state='claimed', reason=NULL WHERE item=? AND worker=? AND turn=? AND state IN ('pending','sent','delivery_unknown','stopped')",
                (args.key, args.worker, args.turn),
            ).rowcount
            if not changed:
                raise ValueError("照合対象が一致しません")
        print(json.dumps({"state": "claimed"}))
    elif args.operation == "reconcile-stop":
        if (
            not any(item["key"] == args.key for item in report["items"])
            or not args.reason.strip()
            or len(args.reason) > 1000
        ):
            raise ValueError("停止理由が不正です")
        with store.connect(database(args.desk, thread)) as db:
            changed = db.execute(
                "UPDATE reconciliation SET state='stopped', reason=? WHERE item=? AND worker=? AND turn=? AND state IN ('sent','delivery_unknown','claimed')",
                (args.reason, args.key, args.worker, args.turn),
            ).rowcount
            if not changed:
                raise ValueError("照合対象が一致しません")
        print(
            json.dumps({"state": "stopped", "reason": args.reason}, ensure_ascii=False)
        )
    elif args.operation == "worker-info":
        if not any(item["key"] == args.key for item in report["items"]):
            raise ValueError("報告対象ではありません")
        entry, path = observe.ledger(args.desk, args.key)
        target = observe.owner(args.desk, args.key, entry, path)
        if not target.get("thread"):
            raise ValueError("担当を照合できません")
        print(json.dumps(target, ensure_ascii=False))
    else:
        with store.connect(database(args.desk, thread)) as db:
            if args.operation == "team-read":
                ident = request_id(args.id) if args.id else None
                if ident is None:
                    rows = db.execute(
                        "SELECT id FROM team_requests WHERE report_thread=? AND state='waiting' ORDER BY created",
                        (thread,),
                    ).fetchall()
                    if len(rows) != 1:
                        raise ValueError(
                            "未処理の相談が1件ではありません。依頼番号を指定してください: "
                            + ", ".join(row["id"] for row in rows)
                        )
                    ident = rows[0]["id"]
                row = db.execute(
                    "SELECT id,targets,body,state FROM team_requests WHERE id=? AND report_thread=?",
                    (ident, thread),
                ).fetchone()
                if not row or row["state"] != "waiting":
                    raise ValueError("相談が見つからないか、回答済みです")
                result = dict(row)
                result["targets"] = json.loads(result["targets"])
                print(json.dumps(result, ensure_ascii=False))
            else:
                ident = request_id(args.id)
                answer = sys.stdin.read(LIMIT + 1)
                if len(answer) > LIMIT or not store.team_reply(
                    db, ident, thread, answer
                ):
                    raise ValueError("相談に回答を保存できません")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, sqlite3.Error, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
