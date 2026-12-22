import importlib.util
import sqlite3
import tempfile
import unittest
from pathlib import Path


spec = importlib.util.spec_from_file_location(
    "morning_store",
    Path(__file__).resolve().parents[1]
    / "dot_codex/skills/task-dispatch/references/morning_store.py",
)
store = importlib.util.module_from_spec(spec)
spec.loader.exec_module(store)


class MorningStoreTest(unittest.TestCase):
    def test_migration_keeps_old_unknown_delivery_in_legacy_format(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.sqlite"
            db = sqlite3.connect(path)
            db.execute("""CREATE TABLE consultations (
                id TEXT PRIMARY KEY, item TEXT NOT NULL, worker TEXT NOT NULL,
                head TEXT, body TEXT NOT NULL, mode TEXT NOT NULL, state TEXT NOT NULL,
                turn TEXT, answer TEXT, created REAL NOT NULL, baseline TEXT,
                pr TEXT, decision TEXT, base TEXT
            )""")
            db.execute(
                "INSERT INTO consultations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    "old",
                    "A",
                    "worker",
                    None,
                    "body",
                    "相談",
                    "unknown",
                    "turn",
                    None,
                    0,
                    "turn",
                    None,
                    None,
                    None,
                ),
            )
            db.commit()
            db.close()
            db = store.connect(path)
            row = db.execute(
                "SELECT state, turn, wire_format FROM consultations WHERE id='old'"
            ).fetchone()
            self.assertEqual(tuple(row), ("unknown", "turn", "legacy"))
            db.close()

    def test_restart_and_unrelated_answers(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.sqlite"
            db = store.connect(path)
            store.save_draft(db, "A", "question A")
            self.assertTrue(
                store.reserve(db, "1", "A", "worker A", "head A", "question A")
            )
            self.assertTrue(
                store.reserve(db, "2", "B", "worker B", "head B", "question B")
            )
            self.assertTrue(store.delivery(db, "1", "sent", "turn A"))
            self.assertTrue(store.delivery(db, "2", "sent", "turn B"))
            db.close()
            db = store.connect(path)
            self.assertFalse(
                store.reserve(db, "1", "A", "worker A", "head A", "question A")
            )
            with self.assertRaises(sqlite3.IntegrityError):
                store.reserve(db, "3", "C", "worker A", None, "another")
            self.assertFalse(store.answer(db, "1", "turn B", "wrong"))
            self.assertTrue(store.answer(db, "2", "turn B", "answer B"))
            self.assertTrue(store.answer(db, "1", "turn A", "answer A"))
            self.assertFalse(store.answer(db, "1", "turn A", "duplicate"))
            self.assertTrue(store.mark(db, "1", "closed"))
            self.assertFalse(store.mark(db, "1", "read"))
            self.assertTrue(store.mark(db, "2", "read"))
            self.assertTrue(store.mark(db, "2", "closed"))
            self.assertEqual(
                db.execute("SELECT state FROM consultations WHERE id='2'").fetchone()[
                    0
                ],
                "closed",
            )
            db.close()

    def test_unknown_does_not_allow_another_send_or_remove_draft(self):
        with tempfile.TemporaryDirectory() as directory:
            db = store.connect(Path(directory) / "state.sqlite")
            store.save_draft(db, "A", "question")
            store.reserve(db, "1", "A", "worker", None, "question")
            store.delivery(db, "1", "unknown")
            with self.assertRaises(sqlite3.IntegrityError):
                store.reserve(db, "2", "A", "worker", None, "question")
            self.assertEqual(
                db.execute("SELECT body FROM drafts").fetchone()[0], "question"
            )
            db.close()


if __name__ == "__main__":
    unittest.main()
