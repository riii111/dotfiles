import importlib.util
import json
import unittest
from pathlib import Path
from unittest.mock import patch


spec = importlib.util.spec_from_file_location(
    "morning_delivery",
    Path(__file__).resolve().parents[1]
    / "dot_codex/skills/task-dispatch/references/morning_delivery.py",
)
delivery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(delivery)


def response(value):
    return {
        "outcome": "done",
        "result": {"content": [{"type": "text", "text": json.dumps(value)}]},
    }


class MorningDeliveryTest(unittest.TestCase):
    def test_question_kinds_and_legacy_marker(self):
        self.assertEqual(
            delivery.decision_data("朝報の確認事項（判断）: 方針を選ぶ"),
            ("方針を選ぶ", "decision"),
        )
        self.assertEqual(
            delivery.decision_data("朝報の確認事項（操作）: 設定を変更する"),
            ("設定を変更する", "action"),
        )
        self.assertEqual(
            delivery.decision_data("朝報の確認事項: 旧形式"), ("旧形式", None)
        )
        self.assertEqual(
            delivery.question_state("朝報の確認事項（なし）"), (True, None, None)
        )
        self.assertEqual(delivery.question_state("最終回答"), (False, None, None))
        self.assertEqual(
            delivery.decision_data(
                "朝報の確認事項: 一つ目\n朝報の確認事項（操作）: 二つ目"
            ),
            (None, None),
        )

    def test_receipt_rejects_ambiguous_markers(self):
        self.assertEqual(
            delivery.receipt_state("朝報の依頼番号: other\n朝報の依頼番号: id", "id"),
            "conflict",
        )
        self.assertEqual(
            delivery.receipt_state("answer\n朝報の依頼番号:", "id"), "conflict"
        )
        self.assertEqual(
            delivery.receipt_state("answer\n- **朝報の依頼番号: other**", "id"),
            "conflict",
        )

    def test_never_treats_ambiguous_send_as_sent(self):
        with patch.object(
            delivery,
            "call",
            return_value=response({"threadId": "other", "turnId": "t"}),
        ):
            self.assertEqual(delivery.send("worker", "question"), ("unknown", None))
        with patch.object(delivery, "call", return_value={"outcome": "not_sent"}):
            self.assertEqual(delivery.send("worker", "question"), ("not_sent", None))
        with patch.object(
            delivery,
            "call",
            return_value=response({"threadId": "worker", "turnId": "t"}),
        ):
            self.assertEqual(delivery.send("worker", "question"), ("sent", "t"))

    def test_only_completed_matching_turn_is_an_answer(self):
        expected = "request"
        turns = [
            {
                "id": "other",
                "status": "completed",
                "items": [
                    {"type": "agentMessage", "phase": "final_answer", "text": "wrong"}
                ],
            },
            {
                "id": "t",
                "status": "completed",
                "items": [
                    {
                        "type": "userMessage",
                        "content": [{"type": "text", "text": expected}],
                    },
                    {"type": "agentMessage", "phase": "final_answer", "text": "answer"},
                ],
            },
        ]
        with patch.object(
            delivery,
            "call",
            return_value=response({"thread": {"id": "worker"}, "turns": turns}),
        ):
            self.assertEqual(
                delivery.observe_turn("worker", "t"), ("answered", "answer")
            )
            self.assertEqual(
                delivery.observe_turn("worker", "missing"),
                ("unavailable", None),
            )
        turns[1]["status"] = "inProgress"
        with patch.object(
            delivery,
            "call",
            return_value=response({"thread": {"id": "worker"}, "turns": turns}),
        ):
            self.assertEqual(delivery.observe_turn("worker", "t"), ("pending", None))

    def test_unknown_delivery_is_reconciled_only_after_saved_position(self):
        expected = delivery.prompt("request", "gh:a/b#1", None, "question", "質問")

        def user(turn_id, body):
            return {
                "id": turn_id,
                "items": [
                    {"type": "userMessage", "content": [{"type": "text", "text": body}]}
                ],
            }

        turns = [
            user("sent-turn", "<input>" + expected + "</input>"),
            user("previous", expected),
        ]
        value = response(
            {"thread": {"id": "worker"}, "turns": turns, "page": {"hasMore": False}}
        )
        with patch.object(delivery, "call", return_value=value):
            self.assertEqual(
                delivery.find_delivery("worker", "previous", expected), "sent-turn"
            )
            with self.assertRaises(delivery.ReadUnavailable):
                delivery.find_delivery("other", "previous", expected)
            self.assertIsNone(
                delivery.find_delivery("worker", "missing-position", expected)
            )
        turns.insert(0, user("duplicate", expected))
        with patch.object(
            delivery,
            "call",
            return_value=response({"thread": {"id": "worker"}, "turns": turns}),
        ):
            self.assertIsNone(delivery.find_delivery("worker", "previous", expected))

    def test_item_cursor_uses_real_page_shape_and_checks_both_ids(self):
        expected = "request text"
        first = response(
            {
                "thread": {"id": "worker"},
                "turns": [
                    {
                        "id": "t",
                        "status": "completed",
                        "items": [],
                        "nextItemCursor": "older",
                    }
                ],
            }
        )
        older = response(
            {
                "threadId": "worker",
                "turnId": "t",
                "items": [
                    {"type": "agentMessage", "phase": "final_answer", "text": "answer"}
                ],
                "nextItemCursor": None,
            }
        )
        with patch.object(delivery, "call", side_effect=[first, older]):
            self.assertEqual(
                delivery.observe_turn("worker", "t"), ("answered", "answer")
            )
        wrong = response(
            {"threadId": "wrong", "turnId": "t", "items": [], "nextItemCursor": None}
        )
        with patch.object(delivery, "call", side_effect=[first, wrong]):
            self.assertEqual(
                delivery.observe_turn("worker", "t"), ("unavailable", None)
            )
        first_turn = response(
            {
                "thread": {"id": "worker"},
                "turns": [
                    {"id": "t", "items": [], "nextItemCursor": "older"},
                    {"id": "previous", "items": []},
                ],
                "page": {"hasMore": False},
            }
        )
        user_page = response(
            {
                "threadId": "worker",
                "turnId": "t",
                "items": [
                    {
                        "type": "userMessage",
                        "content": [{"type": "text", "text": expected}],
                    }
                ],
                "nextItemCursor": None,
            }
        )
        with patch.object(delivery, "call", side_effect=[first_turn, user_page]):
            self.assertEqual(
                delivery.find_delivery("worker", "previous", expected), "t"
            )
        wrong_turn = response(
            {
                "threadId": "worker",
                "turnId": "other",
                "items": [],
                "nextItemCursor": None,
            }
        )
        with patch.object(delivery, "call", side_effect=[first_turn, wrong_turn]):
            with self.assertRaises(delivery.ReadUnavailable):
                delivery.find_delivery("worker", "previous", expected)

    def test_receipt_recovers_uncertain_delivery_without_user_message(self):
        ident = "unique-request"
        text = "answer\n朝報の依頼番号: " + ident
        turns = [
            {
                "id": "new",
                "status": "completed",
                "items": [
                    {"type": "agentMessage", "phase": "final_answer", "text": text}
                ],
            },
            {"id": "before", "status": "completed", "items": []},
            {
                "id": "older",
                "status": "completed",
                "items": [
                    {"type": "agentMessage", "phase": "final_answer", "text": text}
                ],
            },
        ]
        data = response(
            {"thread": {"id": "worker"}, "turns": turns, "page": {"hasMore": False}}
        )
        with patch.object(delivery, "call", return_value=data):
            self.assertEqual(
                delivery.find_receipt("worker", "before", ident), ("new", text)
            )
            self.assertIsNone(delivery.find_receipt("worker", "missing", ident))
        turns.insert(
            1,
            {
                "id": "another",
                "status": "completed",
                "items": [
                    {"type": "agentMessage", "phase": "final_answer", "text": text}
                ],
            },
        )
        with patch.object(
            delivery,
            "call",
            return_value=response({"thread": {"id": "worker"}, "turns": turns}),
        ):
            self.assertIsNone(delivery.find_receipt("worker", "before", ident))


if __name__ == "__main__":
    unittest.main()
