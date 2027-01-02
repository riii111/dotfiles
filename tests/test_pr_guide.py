import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

guide = runpy.run_path(
    str(
        Path(__file__).resolve().parents[1]
        / "dot_codex/skills/pr-guide/scripts/viewed.py"
    )
)
apply = guide["apply"]
snapshot = guide["snapshot"]
URL = "https://github.com/owner/repo/pull/1"


def page(states, more=False, head="h"):
    nodes = [dict(path=p, viewerViewedState=s) for p, s in states.items()]
    files = dict(nodes=nodes, pageInfo=dict(hasNextPage=more, endCursor="next"))
    pr = dict(id="pr", baseRefOid="b", headRefOid=head, changedFiles=2, files=files)
    return dict(viewer=dict(login="me", id="user"), repository=dict(pullRequest=pr))


class ViewedTest(unittest.TestCase):
    def test_pages_and_selection(self):
        path = 'a "$x"'
        first = page({path: "DISMISSED"}, True)
        second = page({"b": "VIEWED"})
        api = Mock(
            side_effect=[
                first,
                second,
                first,
                second,
                {},
                page({path: "VIEWED", "b": "VIEWED"}),
            ]
        )
        with patch.dict(apply.__globals__, api=api):
            version = snapshot(URL)["version"]
            result = apply(URL, version, [path, path, "b"])
        self.assertEqual(api.call_args_list[4].args[1], {"id": "pr", "p0": path})
        self.assertEqual(result, dict(already=1, marked=1, remaining=[]))

    def test_incomplete_or_changed_pages(self):
        for responses in [
            [page({"a": "VIEWED"})],
            [page({"a": "VIEWED"}, True), page({"b": "VIEWED"}, head="new")],
        ]:
            with (
                patch.dict(apply.__globals__, api=Mock(side_effect=responses)),
                self.assertRaises(RuntimeError),
            ):
                snapshot(URL)

    def test_reject_before_writing(self):
        mark = Mock()
        state = dict(version="v", files={"a": "UNVIEWED"})
        with patch.dict(
            apply.__globals__, snapshot=Mock(return_value=state), mark=mark
        ):
            with self.assertRaises(RuntimeError):
                apply(URL, "old", ["a"])
            with self.assertRaises(ValueError):
                apply(URL, "v", ["a", "missing"])
        mark.assert_not_called()

    def test_partial_failure(self):
        before = dict(id="id", version="v", files=dict.fromkeys("abc", "UNVIEWED"))
        after = dict(version="v", files={**before["files"], "a": "VIEWED"})
        mark = Mock(side_effect=RuntimeError("partial"))
        with patch.dict(
            apply.__globals__, snapshot=Mock(side_effect=[before, after]), mark=mark
        ):
            result = apply(URL, "v", ["a", "b"])
        mark.assert_called_once_with("id", ["a", "b"])
        self.assertEqual(
            result, dict(marked=1, already=0, remaining=["b"], error="partial")
        )

    def test_stop_on_update(self):
        paths = [str(i) for i in range(51)]
        before = dict(id="id", version="v", files=dict.fromkeys(paths, "UNVIEWED"))
        mark = Mock()
        with patch.dict(
            apply.__globals__,
            snapshot=Mock(side_effect=[before, dict(version="new")]),
            mark=mark,
        ):
            result = apply(URL, "v", paths)
        mark.assert_called_once_with("id", paths[:50])
        self.assertEqual(result["unverified"], paths[:50])
        self.assertEqual(result["remaining"], paths[50:])
