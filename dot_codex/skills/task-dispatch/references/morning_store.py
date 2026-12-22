"""Keep morning report state independent of a browser session or port."""

import json
import os
import sqlite3
import time


def connect(path):
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    os.fchmod(fd, 0o600)
    os.close(fd)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS drafts (
            item TEXT PRIMARY KEY, body TEXT NOT NULL, mode TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS consultations (
            id TEXT PRIMARY KEY, item TEXT NOT NULL, worker TEXT NOT NULL,
            head TEXT, body TEXT NOT NULL, mode TEXT NOT NULL, state TEXT NOT NULL,
            turn TEXT, answer TEXT, created REAL NOT NULL, baseline TEXT,
            pr TEXT, decision TEXT, base TEXT, wire_format TEXT NOT NULL DEFAULT 'legacy'
        );
        CREATE UNIQUE INDEX IF NOT EXISTS one_active_per_worker
            ON consultations(worker)
            WHERE state IN ('reserved', 'unknown', 'sent');
        CREATE TABLE IF NOT EXISTS snapshots (
            item TEXT PRIMARY KEY, data TEXT NOT NULL, checked TEXT NOT NULL,
            error TEXT
        );
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS questions (
            item TEXT NOT NULL, worker TEXT NOT NULL, turn TEXT NOT NULL, id TEXT NOT NULL,
            data TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'open', pending TEXT,
            answer TEXT, draft TEXT NOT NULL DEFAULT '{}', dispatch TEXT,
            PRIMARY KEY (item, worker, turn, id)
        );
        CREATE UNIQUE INDEX IF NOT EXISTS question_pending ON questions(pending) WHERE pending IS NOT NULL;
        CREATE TABLE IF NOT EXISTS assessments (
            item TEXT NOT NULL, worker TEXT NOT NULL, turn TEXT NOT NULL, data TEXT NOT NULL,
            PRIMARY KEY (item, worker, turn)
        );
        CREATE TABLE IF NOT EXISTS reconciliation (
            item TEXT NOT NULL, worker TEXT NOT NULL, turn TEXT NOT NULL,
            state TEXT NOT NULL, reason TEXT, request TEXT NOT NULL,
            PRIMARY KEY (item, worker, turn)
        );
        CREATE TABLE IF NOT EXISTS team_requests (
            id TEXT PRIMARY KEY, report_thread TEXT NOT NULL, targets TEXT NOT NULL,
            body TEXT NOT NULL, state TEXT NOT NULL, answer TEXT, created REAL NOT NULL,
            target_keys TEXT NOT NULL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS one_identical_team_request
            ON team_requests(report_thread, body, target_keys) WHERE state='waiting';
    """)
    columns = {row["name"] for row in db.execute("PRAGMA table_info(questions)")}
    if "dispatch" not in columns:
        db.execute("ALTER TABLE questions ADD COLUMN dispatch TEXT")
    columns = {row["name"] for row in db.execute("PRAGMA table_info(consultations)")}
    if "wire_format" not in columns:
        db.execute(
            "ALTER TABLE consultations ADD COLUMN wire_format TEXT NOT NULL DEFAULT 'legacy'"
        )
    return db


def save_draft(db, item, body, mode="質問"):
    if mode not in ("質問", "修正依頼", "相談"):
        raise ValueError("invalid mode")
    with db:
        db.execute(
            "INSERT INTO drafts VALUES (?, ?, ?) ON CONFLICT(item) DO UPDATE SET body=excluded.body, mode=excluded.mode",
            (item, body, mode),
        )


def reserve(
    db,
    request_id,
    item,
    worker,
    head,
    body,
    mode="質問",
    baseline=None,
    pr=None,
    base=None,
    question=None,
    hold=False,
    wire_format="legacy",
):
    if not all(
        isinstance(v, str) and v.strip() for v in (request_id, item, worker, body)
    ):
        raise ValueError("missing consultation field")
    if mode not in ("質問", "修正依頼", "相談"):
        raise ValueError("invalid mode")
    if wire_format not in ("legacy", "raw"):
        raise ValueError("invalid wire format")
    with db:
        old = db.execute(
            "SELECT * FROM consultations WHERE id=?", (request_id,)
        ).fetchone()
        if old:
            if (
                old["item"],
                old["worker"],
                old["head"],
                old["body"],
                old["mode"],
                old["pr"],
                old["base"],
            ) != (item, worker, head, body, mode, pr, base):
                raise ValueError("request ID already used")
            return False
        db.execute(
            "INSERT INTO consultations (id, item, worker, head, body, mode, state, turn, answer, created, baseline, pr, decision, base, wire_format) VALUES (?, ?, ?, ?, ?, ?, 'reserved', NULL, NULL, ?, ?, ?, NULL, ?, ?)",
            (
                request_id,
                item,
                worker,
                head,
                body,
                mode,
                time.time(),
                baseline,
                pr,
                base,
                wire_format,
            ),
        )
        if question:
            changed = db.execute(
                "UPDATE questions SET pending=?, answer=? WHERE item=? AND worker=? AND turn=? AND id=? AND data=? AND state IN ('open','claimed') AND pending IS NULL",
                (
                    request_id,
                    json.dumps(
                        {"body": body, "hold": hold, "request": request_id},
                        ensure_ascii=False,
                    ),
                    item,
                    worker,
                    *question,
                ),
            ).rowcount
            if not changed:
                raise ValueError("確認事項は送信中か、回答済みです")
    return True


def delivery(db, request_id, state, turn=None):
    if state not in ("sent", "unknown", "not_sent") or (state == "sent" and not turn):
        raise ValueError("invalid delivery outcome")
    with db:
        count = db.execute(
            "UPDATE consultations SET state=?, turn=? WHERE id=? AND state='reserved'",
            (state, turn, request_id),
        ).rowcount
        if count and state == "sent":
            finish_question(db, request_id)
            db.execute(
                "DELETE FROM drafts WHERE item=(SELECT item FROM consultations WHERE id=?) AND body=(SELECT body FROM consultations WHERE id=?) AND mode=(SELECT mode FROM consultations WHERE id=?)",
                (request_id, request_id, request_id),
            )
        if count and state == "not_sent":
            db.execute(
                "UPDATE questions SET pending=NULL WHERE pending=?", (request_id,)
            )
        return bool(count)


def finish_question(db, request_id):
    row = db.execute(
        "SELECT answer FROM questions WHERE pending=?", (request_id,)
    ).fetchone()
    if row:
        answer = json.loads(row["answer"])
        db.execute(
            "UPDATE questions SET state=?, pending=NULL, draft='{}' WHERE pending=?",
            ("open" if answer.get("hold") else "completed", request_id),
        )


def answer(db, request_id, turn, text, decision=None):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("empty answer")
    with db:
        return bool(
            db.execute(
                "UPDATE consultations SET state='unread', answer=?, decision=? WHERE id=? AND turn=? AND state='sent'",
                (text, decision, request_id, turn),
            ).rowcount
        )


def stopped(db, request_id, turn, reason):
    with db:
        return bool(
            db.execute(
                "UPDATE consultations SET state='stopped', answer=? WHERE id=? AND turn=? AND state='sent'",
                (reason, request_id, turn),
            ).rowcount
        )


def reconciled(db, request_id, turn):
    with db:
        changed = db.execute(
            "UPDATE consultations SET state='sent', turn=? WHERE id=? AND state='unknown'",
            (turn, request_id),
        ).rowcount
        if changed:
            finish_question(db, request_id)
            db.execute(
                "DELETE FROM drafts WHERE item=(SELECT item FROM consultations WHERE id=?) AND body=(SELECT body FROM consultations WHERE id=?) AND mode=(SELECT mode FROM consultations WHERE id=?)",
                (request_id, request_id, request_id),
            )
        return bool(changed)


def answer_uncertain_turn(db, request_id, turn, text, decision=None):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("empty answer")
    with db:
        changed = db.execute(
            "UPDATE consultations SET state='unread', answer=?, decision=?, turn=? WHERE id=? AND (turn IS NULL OR turn=?) AND state='unknown'",
            (text, decision, turn, request_id, turn),
        ).rowcount
        if changed:
            finish_question(db, request_id)
            db.execute(
                "DELETE FROM drafts WHERE item=(SELECT item FROM consultations WHERE id=?) AND body=(SELECT body FROM consultations WHERE id=?) AND mode=(SELECT mode FROM consultations WHERE id=?)",
                (request_id, request_id, request_id),
            )
        return bool(changed)


def conflict(db, request_id, turn):
    with db:
        changed = db.execute(
            "UPDATE consultations SET state='unknown', answer=? WHERE id=? AND turn=? AND state IN ('sent','unknown')",
            (
                "依頼番号が一致しないため、元のチャットで回答を確認してください。",
                request_id,
                turn,
            ),
        ).rowcount
        if changed:
            db.execute(
                "INSERT OR IGNORE INTO drafts(item,body,mode) SELECT item,body,mode FROM consultations WHERE id=?",
                (request_id,),
            )
        return bool(changed)


def mark(db, request_id, state):
    transitions = {"read": ("unread",), "closed": ("unread", "read")}
    if state not in transitions:
        raise ValueError("invalid transition")
    with db:
        return bool(
            db.execute(
                "UPDATE consultations SET state=? WHERE id=? AND state IN (?, ?)",
                (state, request_id, transitions[state][0], transitions[state][-1]),
            ).rowcount
        )


def snapshot(db, item, data, checked):
    with db:
        worker = data.get("worker") or {}
        if (
            worker.get("thread")
            and worker.get("turnId")
            and not data.get("workerError")
        ):
            for question in data.get("questions", []):
                encoded = json.dumps(question, ensure_ascii=False)
                existing = db.execute(
                    "SELECT data FROM questions WHERE item=? AND worker=? AND id=? AND state IN ('open','claimed')",
                    (item, worker["thread"], question["id"]),
                ).fetchall()
                if any(json.loads(row["data"]) == question for row in existing):
                    continue
                db.execute(
                    "INSERT OR IGNORE INTO questions(item,worker,turn,id,data) VALUES (?,?,?,?,?)",
                    (item, worker["thread"], worker["turnId"], question["id"], encoded),
                )
        db.execute(
            "INSERT INTO snapshots VALUES (?, ?, ?, NULL) ON CONFLICT(item) DO UPDATE SET data=excluded.data, checked=excluded.checked, error=NULL",
            (item, json.dumps(data, ensure_ascii=False), checked),
        )


def snapshot_error(db, item, reason):
    with db:
        db.execute(
            "INSERT INTO snapshots VALUES (?, '{}', '', ?) ON CONFLICT(item) DO UPDATE SET error=excluded.error",
            (item, reason),
        )


def setting(db, key, value):
    with db:
        db.execute(
            "INSERT INTO settings VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, json.dumps(value, ensure_ascii=False)),
        )


def team_reserve(db, request_id, report_thread, targets, body):
    if not request_id or not report_thread or not targets or not body.strip():
        raise ValueError("missing team consultation")
    encoded = json.dumps(targets, ensure_ascii=False, sort_keys=True)
    keys = json.dumps(sorted(target["key"] for target in targets), ensure_ascii=False)
    with db:
        old = db.execute(
            "SELECT * FROM team_requests WHERE id=?", (request_id,)
        ).fetchone()
        if old:
            if (old["report_thread"], old["target_keys"], old["body"]) != (
                report_thread,
                keys,
                body,
            ):
                raise ValueError("request ID already used")
            return old["id"], False
        existing = db.execute(
            "SELECT id FROM team_requests WHERE report_thread=? AND body=? AND target_keys=? AND state='waiting'",
            (report_thread, body, keys),
        ).fetchone()
        if existing:
            return existing["id"], False
        db.execute(
            "INSERT INTO team_requests VALUES (?, ?, ?, ?, 'waiting', NULL, ?, ?)",
            (request_id, report_thread, encoded, body, time.time(), keys),
        )
    return request_id, True


def team_reply(db, request_id, report_thread, answer_text):
    if not answer_text.strip():
        raise ValueError("empty answer")
    with db:
        return bool(
            db.execute(
                "UPDATE team_requests SET state='unread', answer=? WHERE id=? AND report_thread=? AND state='waiting'",
                (answer_text, request_id, report_thread),
            ).rowcount
        )


def team_mark(db, request_id, state):
    transitions = {"read": "unread", "closed": "read"}
    if state not in transitions:
        raise ValueError("invalid transition")
    with db:
        return bool(
            db.execute(
                "UPDATE team_requests SET state=? WHERE id=? AND state=?",
                (state, request_id, transitions[state]),
            ).rowcount
        )
