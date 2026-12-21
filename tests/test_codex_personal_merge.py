import importlib.util
import pathlib
import unittest
from unittest.mock import patch


path = (
    pathlib.Path(__file__).resolve().parents[1]
    / "dot-tools/cmd/codex_personal_merge.py"
)
spec = importlib.util.spec_from_file_location("personal_merge", path)
merge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(merge)

SHA1 = "a" * 40
SHA2 = "b" * 40
REPO = "riii111/example"


def item(number, sha, state="OPEN", repo=REPO):
    return {
        "number": number,
        "state": state,
        "headRefOid": sha,
        "baseRepository": {"nameWithOwner": repo},
    }


def response(head=SHA2):
    nodes = [
        {"position": 1, "pullRequest": item(1, SHA1)},
        {"position": 2, "pullRequest": item(2, head)},
    ]
    pr = {
        **item(2, head),
        "id": "pr2",
        "stackEntry": {"position": 2},
        "stack": {
            "id": "s1",
            "size": 2,
            "entries": {
                "totalCount": 2,
                "nodes": nodes,
                "pageInfo": {"hasNextPage": False},
            },
        },
    }
    return {"repository": {"nameWithOwner": REPO, "pullRequest": pr}}


def request():
    return {
        "repo": REPO,
        "operation": "merge",
        "method": "squash",
        "targets": [{"number": 1, "head": SHA1}, {"number": 2, "head": SHA2}],
    }


class PersonalMergeTests(unittest.TestCase):
    def test_denies_untrusted_or_incomplete_inputs(self):
        for change in (
            {"repo": "company/example"},
            {"targets": [{"number": 2, "head": "x"}]},
            {"operation": "admin"},
            {"extra": True},
        ):
            with self.subTest(change=change), self.assertRaises(merge.Refused):
                merge.validate_request({**request(), **change})

    def test_complete_stack_and_each_base_owner_are_verified(self):
        with patch.object(merge, "graphql", return_value=response()):
            self.assertEqual(merge.snapshot(request())["targets"], request()["targets"])
        for mode in ("pagination", "wrong_owner", "wrong_head", "missing_entry"):
            data = response()
            entries = data["repository"]["pullRequest"]["stack"]["entries"]
            if mode == "pagination":
                entries["pageInfo"]["hasNextPage"] = True
            elif mode == "wrong_owner":
                entries["nodes"][0]["pullRequest"]["baseRepository"][
                    "nameWithOwner"
                ] = "company/example"
            elif mode == "wrong_head":
                entries["nodes"][0]["pullRequest"]["headRefOid"] = SHA2
            else:
                entries["nodes"].pop()
            with (
                self.subTest(mode=mode),
                patch.object(merge, "graphql", return_value=data),
                self.assertRaises(merge.Refused),
            ):
                merge.snapshot(request())

    def test_changed_targets_stop_before_mutation(self):
        changed = response("c" * 40)
        with (
            patch.object(merge, "graphql", side_effect=[response(), changed]),
            patch.object(merge, "api") as api,
        ):
            with self.assertRaises(merge.Refused):
                merge.execute(request())
            api.assert_not_called()

    def test_explicit_bottom_target_is_not_expanded(self):
        data = response()
        pr = data["repository"]["pullRequest"]
        pr.update(item(1, SHA1))
        pr["id"] = "pr1"
        pr["stackEntry"]["position"] = 1
        req = {**request(), "targets": [{"number": 1, "head": SHA1}]}
        with patch.object(merge, "graphql", return_value=data):
            self.assertEqual(merge.snapshot(req)["targets"], req["targets"])

    def test_nonstacked_base_is_checked_independently_of_head_repository(self):
        pr = {
            **item(1, SHA1),
            "id": "pr1",
            "stack": None,
            "stackEntry": None,
            "headRepository": {"nameWithOwner": "fork/example"},
        }
        data = {"repository": {"nameWithOwner": REPO, "pullRequest": pr}}
        req = {**request(), "targets": [{"number": 1, "head": SHA1}]}
        with patch.object(merge, "graphql", return_value=data):
            self.assertFalse(merge.snapshot(req)["stack"])

    def test_merge_submits_exact_head_and_reads_each_result(self):
        after1 = {"repository": {"nameWithOwner": REPO, "pullRequest": item(1, SHA1)}}
        after2 = {"repository": {"nameWithOwner": REPO, "pullRequest": item(2, SHA2)}}
        with (
            patch.object(
                merge, "graphql", side_effect=[response(), response(), after1, after2]
            ),
            patch.object(merge, "api", return_value={"status": "pending"}) as api,
        ):
            result = merge.execute(request())
        self.assertEqual(result["request"]["status"], "pending")
        self.assertEqual(result["verification"], "matched")
        self.assertEqual(len(result["observed"]), 2)
        args, payload = api.call_args.args
        self.assertEqual(args[2], "repos/riii111/example/pulls/2/merge-async")
        self.assertEqual(payload["sha"], SHA2)
        self.assertFalse(payload["bypass_rules"])

    def test_changed_head_after_submission_retains_request_and_fails_verification(self):
        after1 = {
            "repository": {
                "nameWithOwner": REPO,
                "pullRequest": item(1, "c" * 40, "MERGED"),
            }
        }
        after2 = {
            "repository": {
                "nameWithOwner": REPO,
                "pullRequest": item(2, SHA2, "MERGED"),
            }
        }
        with (
            patch.object(
                merge, "graphql", side_effect=[response(), response(), after1, after2]
            ),
            patch.object(
                merge, "api", return_value={"status": "pending", "uuid": "request-id"}
            ),
        ):
            result = merge.execute(request())
        self.assertEqual(result["request"]["uuid"], "request-id")
        self.assertEqual(result["verification"], "failed: head changed")
        self.assertEqual(result["observed"][0]["head"], "c" * 40)
        self.assertIn("Do not resend", result["note"])

    def test_failed_observation_retains_submitted_request(self):
        with (
            patch.object(
                merge,
                "graphql",
                side_effect=[response(), response(), merge.Refused("offline")],
            ),
            patch.object(
                merge, "api", return_value={"status": "pending", "uuid": "request-id"}
            ),
        ):
            result = merge.execute(request())
        self.assertEqual(result["request"]["uuid"], "request-id")
        self.assertEqual(result["verification"], "failed: offline")
        self.assertIn("Do not resend", result["note"])

    def test_auto_merge_is_a_reservation(self):
        req = {**request(), "operation": "auto"}
        after1 = {"repository": {"nameWithOwner": REPO, "pullRequest": item(1, SHA1)}}
        after2 = {"repository": {"nameWithOwner": REPO, "pullRequest": item(2, SHA2)}}
        answer = {"enablePullRequestAutoMerge": {"pullRequest": {"id": "pr2"}}}
        with patch.object(
            merge,
            "graphql",
            side_effect=[response(), response(), answer, after1, after2],
        ) as query:
            result = merge.execute(req)
        self.assertEqual(result["request"]["status"], "auto_merge_requested")
        self.assertTrue(query.call_args_list[2].args[1]["stack"])
        self.assertEqual(query.call_args_list[2].args[1]["head"], SHA2)


if __name__ == "__main__":
    unittest.main()
