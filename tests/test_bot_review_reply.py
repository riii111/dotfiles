import importlib.util
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

MODULE_PATH = (
    Path(__file__).resolve().parents[1]
    / "dot-tools/bot-review-reply/bot_review_reply.py"
)
spec = importlib.util.spec_from_file_location("bot_review_reply", MODULE_PATH)
reply = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reply)
CHECK_WATCH = reply.check_watch

HEAD = "a" * 40
FIX = "b" * 40
PULL = "repos/a/b/pulls/7"
REQUEST = {
    "repo": "a/b",
    "pr": 7,
    "comment": 11,
    "head": HEAD,
    "body": "ここは修正不要。",
}


class FakeGitHub:
    def __init__(self):
        self.viewer = {"id": 1}
        self.bot = {"id": 2, "type": "Bot", "login": "coderabbitai[bot]"}
        self.pr = {"user": {"id": 1}, "state": "open", "head": {"sha": HEAD}}
        self.comment = {
            "id": 11,
            "user": self.bot,
            "pull_request_url": f"https://api.github.com/{PULL}",
        }
        self.comments = []
        self.commits = [{"sha": FIX}]
        self.posts = []
        self.fail_post = False
        self.pr_reads = 0
        self.change_head = False

    def __call__(self, path, body=None):
        if body is not None:
            self.posts.append((path, body))
            if self.fail_post:
                raise reply.Refused("uncertain")
            return {
                "in_reply_to_id": 11,
                "user": self.viewer,
                "body": body["body"],
                "html_url": "reply-url",
            }
        if path == "user":
            return self.viewer
        if path.startswith("users/"):
            return self.bot
        if path == PULL:
            self.pr_reads += 1
            if self.change_head and self.pr_reads == 2:
                return {**self.pr, "head": {"sha": "c" * 40}}
            return self.pr
        if path == "repos/a/b/pulls/comments/11":
            return self.comment
        if path.startswith(PULL + "/comments?"):
            return self.comments
        if path.startswith(PULL + "/commits?"):
            return self.commits
        raise AssertionError(path)


class ReplyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = patch.object(
            reply.pwd,
            "getpwuid",
            return_value=type("User", (), {"pw_dir": self.tmp.name})(),
        )
        self.home.start()
        self.addCleanup(self.home.stop)
        # The fake GitHub and watch represent a local worker, even on Cloud CI.
        local = patch.dict(
            reply.os.environ,
            {"HARNEXUS_EXECUTION_ENV": "local", "CODEX_ENVIRONMENT_ID": "", "CLAUDE_CODE_REMOTE": ""},
        )
        local.start()
        self.addCleanup(local.stop)
        self.github = FakeGitHub()
        self.api = patch.object(reply, "api", self.github)
        self.api.start()
        self.addCleanup(self.api.stop)
        self.watch = patch.object(reply, "check_watch")
        self.watch.start()
        self.addCleanup(self.watch.stop)

    def test_reply_once_and_stop_retry(self):
        self.assertEqual(reply.run(REQUEST), "reply-url")
        with self.assertRaises(reply.Refused):
            reply.run(REQUEST)
        self.assertEqual(len(self.github.posts), 1)

    def test_unknown_send_result_is_never_retried(self):
        self.github.fail_post = True
        with self.assertRaises(reply.Refused):
            reply.run(REQUEST)
        with self.assertRaises(reply.Refused):
            reply.run(REQUEST)
        self.assertEqual(len(self.github.posts), 1)

    def test_concurrent_reservations_only_allow_one(self):
        results = []

        def attempt():
            try:
                reply.reserve("a/b", 11)
                results.append("reserved")
            except reply.Refused:
                results.append("refused")

        workers = [threading.Thread(target=attempt) for _ in range(8)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        self.assertCountEqual(results, ["reserved"] + ["refused"] * 7)

    def test_reject_wrong_owner_bot_or_pr(self):
        for bad in ("owner", "bot", "target"):
            with self.subTest(bad=bad):
                github = FakeGitHub()
                if bad == "owner":
                    github.pr["user"]["id"] = 99
                elif bad == "bot":
                    github.comment["user"] = {"id": 99, "type": "User"}
                else:
                    github.comment["pull_request_url"] += "0"
                with (
                    patch.object(reply, "api", github),
                    self.assertRaises(reply.Refused),
                ):
                    reply.run(REQUEST)
                self.assertEqual(github.posts, [])

    def test_fix_requires_link_and_pr_commit(self):
        data = {
            **REQUEST,
            "fix": FIX,
            "body": f"[コミット](https://github.com/a/b/commit/{FIX}) で直した。",
        }
        self.github.commits = []
        with self.assertRaises(reply.Refused):
            reply.run(data)
        self.github.commits = [{"sha": FIX}]
        with self.assertRaises(reply.Refused):
            reply.run({**data, "body": "直した。"})
        self.assertEqual(reply.run(data), "reply-url")

    def test_existing_reply_is_refused(self):
        self.github.comments = [{"in_reply_to_id": 11, "body": reply.MARKER.format(11)}]
        with self.assertRaises(reply.Refused):
            reply.run(REQUEST)
        self.assertEqual(self.github.posts, [])

    def test_existing_manual_reply_is_refused(self):
        self.github.comments = [
            {"in_reply_to_id": 11, "body": "直した。", "user": {"id": 1}}
        ]
        with self.assertRaises(reply.Refused):
            reply.run(REQUEST)
        self.assertEqual(self.github.posts, [])

    def test_changed_head_is_refused(self):
        self.github.change_head = True
        with self.assertRaises(reply.Refused):
            reply.run(REQUEST)
        self.assertEqual(self.github.posts, [])

    def test_existing_reply_on_later_page_is_refused(self):
        github = self.github

        def paginated(path, body=None):
            if path == PULL + "/comments?per_page=100&page=1":
                return [{"body": "unrelated"}] * 100
            if path == PULL + "/comments?per_page=100&page=2":
                return [{"in_reply_to_id": 11, "body": reply.MARKER.format(11)}]
            return github(path, body)

        with patch.object(reply, "api", paginated), self.assertRaises(reply.Refused):
            reply.run(REQUEST)
        self.assertEqual(github.posts, [])

    def test_cloud_and_invalid_repo_are_refused(self):
        with patch.dict(reply.os.environ, {"HARNEXUS_EXECUTION_ENV": "cloud"}):
            with self.assertRaises(reply.Refused):
                reply.run(REQUEST)
        with self.assertRaises(reply.Refused):
            reply.run({**REQUEST, "repo": "../b"})
        self.assertEqual(self.github.posts, [])

    def test_watch_must_match_current_worker_and_notification(self):
        worker = "01a2a5d9-2362-7261-848f-70932a1252ef"
        watch = {
            "pr": "https://github.com/a/b/pull/7",
            "worker": worker,
            "status": "watching",
            "reason": None,
            "awaitingAnswer": True,
            "handingOver": False,
        }
        with (
            patch.object(reply, "check_watch", CHECK_WATCH),
            patch.dict(reply.os.environ, {"CODEX_THREAD_ID": worker}, clear=True),
        ):
            for change in (
                {"worker": "different"},
                {"pr": "https://github.com/a/b/pull/8"},
                {"awaitingAnswer": False},
                {"status": "halted"},
                {"reason": "repository is not configured"},
            ):
                status = {"sender": "sender", "prs": [{**watch, **change}]}
                output = SimpleNamespace(returncode=0, stdout=json.dumps(status))
                with patch.object(reply.subprocess, "run", return_value=output):
                    with self.assertRaises(reply.Refused):
                        reply.run(REQUEST)
                self.assertEqual(self.github.posts, [])
            status = {"sender": "sender", "prs": [watch]}
            output = SimpleNamespace(returncode=0, stdout=json.dumps(status))
            with patch.object(reply.subprocess, "run", return_value=output) as command:
                self.assertEqual(reply.run(REQUEST), "reply-url")
            self.assertEqual(command.call_count, 2)
            self.assertEqual(len(self.github.posts), 1)

    def test_watch_disappearing_before_send_stops_post(self):
        with patch.object(
            reply, "check_watch", side_effect=[None, reply.Refused("lost")]
        ):
            with self.assertRaises(reply.Refused):
                reply.run(REQUEST)
        self.assertEqual(self.github.posts, [])


if __name__ == "__main__":
    unittest.main()
