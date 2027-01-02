import unittest
from importlib import import_module
from unittest.mock import patch

viewed = import_module("dot_codex.skills.pr-guide.scripts.viewed")
URL = "https://github.com/owner/repo/pull/1"


class ViewedTest(unittest.TestCase):
    def test_mark_only_selected_unread_files_across_pages(self):
        path = 'a "$x"'
        first = page({path: "DISMISSED"}, more=True, total=3)
        second = page({"b": "VIEWED", "c": "UNVIEWED"}, total=3)
        after = page({path: "VIEWED", "b": "VIEWED", "c": "UNVIEWED"})

        result, writes = run_selection([path, path, "b"], [first, second], after)

        self.assertEqual(writes, [{"id": "pr", "p0": path}])
        self.assertEqual(result, dict(already=1, marked=1, remaining=[]))

    def test_reject_unsafe_selection_before_writing(self):
        states = {"a": "UNVIEWED", "b": "UNVIEWED"}
        original = page(states)
        cases = [
            ("unknown path", ["a", "missing"], [original]),
            ("new revision", ["a"], [page(states, head="new")]),
            ("missing page", ["a"], [page(states, total=3)]),
            (
                "revision changed between pages",
                ["a"],
                [
                    page({"a": "UNVIEWED"}, more=True, head="old", total=2),
                    page({"b": "UNVIEWED"}, total=2),
                ],
            ),
        ]

        for reason, paths, pages in cases:
            with (
                self.subTest(reason),
                patch.object(viewed, "api", side_effect=[original, *pages]),
                patch.object(viewed, "mark") as mark,
            ):
                version = viewed.snapshot(URL)["version"]

                with self.assertRaises((RuntimeError, ValueError)):
                    viewed.mark_selected(URL, version, paths)

                mark.assert_not_called()

    def test_report_confirmed_progress_after_partial_failure(self):
        before = page({"a": "UNVIEWED", "b": "UNVIEWED"})
        after = page({"a": "VIEWED", "b": "UNVIEWED"})

        result, _ = run_selection(["a", "b"], [before], after, RuntimeError("partial"))

        self.assertEqual(
            result, dict(marked=1, already=0, remaining=["b"], error="partial")
        )

    def test_stop_after_revision_change_and_distinguish_unverified_files(self):
        paths = ["a", "b"]
        before = page(dict.fromkeys(paths, "UNVIEWED"))
        after = page(dict.fromkeys(paths, "UNVIEWED"), head="new")

        with patch.object(viewed, "BATCH_SIZE", 1):
            result, writes = run_selection(paths, [before], after)

        self.assertEqual(len(writes), 1)
        self.assertEqual(result["unverified"], ["a"])
        self.assertEqual(result["remaining"], ["b"])


def run_selection(paths, pages, after, mutation_error=None):
    writes = []
    responses = iter([*pages, *pages, after])

    def api(query, variables):
        if query.startswith("mutation"):
            writes.append(variables)
            if mutation_error:
                raise mutation_error
            return {}
        return next(responses)

    with patch.object(viewed, "api", api):
        version = viewed.snapshot(URL)["version"]
        return viewed.mark_selected(URL, version, paths), writes


def page(states, *, more=False, head="h", total=None):
    nodes = [dict(path=p, viewerViewedState=s) for p, s in states.items()]
    files = dict(nodes=nodes, pageInfo=dict(hasNextPage=more, endCursor="next"))

    pr = dict(
        id="pr",
        baseRefOid="b",
        headRefOid=head,
        changedFiles=total or len(states),
        files=files,
    )
    return dict(viewer=dict(login="me", id="user"), repository=dict(pullRequest=pr))
