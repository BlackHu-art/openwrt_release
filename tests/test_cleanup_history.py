"""History cleanup uses synthetic GitHub metadata only."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "wrt_core/ci"))
import cleanup_history as history
import firmware_release


MODEL = "x64_immwrt"
SHA = "a" * 40
OLD = MODEL + "_26.08.09_15.43.17"
PREV = MODEL + "_26.12.19_23.50.24"
NEW = MODEL + "_k6.18.68_20261229_r42.1_" + SHA[:12]


def ref(tag, sha=SHA, kind="commit"):
    return {"ref": "refs/tags/" + tag, "object": {"type": kind, "sha": sha}}


def release(tag, day, **updates):
    return dict({"id": day, "tag_name": tag, "draft": False, "prerelease": False,
                 "published_at": f"2026-12-{day:02}T10:00:00Z", "immutable": False,
                 "author": {"login": "github-actions[bot]"}, "assets": [{"id": day, "state": "uploaded"}]}, **updates)


def run(number, **updates):
    return dict({"id": number, "path": ".github/workflows/build_wrt.yml", "status": "completed",
                 "event": "workflow_dispatch", "run_attempt": 1,
                 "created_at": f"2026-12-{number:02}T10:00:00Z"}, **updates)


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.releases = [release(PREV, 19), release(NEW, 29)]
        self.refs = [ref(NEW), ref(OLD), ref(PREV)]

    def test_old_orphan_only_after_two_public_versions_of_same_model(self):
        self.assertEqual(history.tag_plan(self.refs, self.releases), {OLD: SHA})
        other = PREV.replace(MODEL, "n1_immwrt")
        self.assertEqual(history.tag_plan(self.refs + [ref(other)], [self.releases[1], release(other, 19)]), {})
        for attrs in ({"draft": True}, {"prerelease": True}, {"published_at": None}):
            self.assertEqual(history.tag_plan(self.refs, [release(PREV, 19, **attrs), self.releases[1]]), {})

    def test_unknown_annotated_invalid_and_recent_refs_stay(self):
        candidates = [ref(OLD, kind="tag"), ref(OLD + "-manual"), ref("v1.0.0"),
                      ref(OLD.replace("08.09", "02.31")), ref(OLD.replace("08.09", "12.20")),
                      ref(OLD.replace(MODEL, "other_immwrt")), ref(NEW.replace("r42", "r43")),
                      ref(NEW.replace("1229", "1101"), "b" * 40)]
        self.assertEqual(history.tag_plan(candidates + [ref(NEW), ref(PREV)], self.releases), {})

    def test_drafts_and_prereleases_always_protect_tag(self):
        for attrs in ({"draft": True}, {"prerelease": True}, {"immutable": True},
                      {"author": {"login": "user"}}, {"assets": []}, {"target_commitish": "b" * 40}):
            releases = self.releases + [release(OLD, 9, **attrs)]
            self.assertEqual(history.tag_plan(self.refs, releases), {})

    def test_release_order_uses_published_time_per_configuration(self):
        another = OLD.replace(MODEL, "n1_immwrt")
        records = self.releases + [release(another, 6), release(OLD, 9)]
        self.assertEqual(history.tag_plan(self.refs + [ref(another)], records), {OLD: SHA})
        self.assertEqual(history.tag_plan(self.refs, [release(OLD, 30)] + self.releases), {PREV: SHA})
        self.assertEqual(history.tag_plan(self.refs[1:], records), {})
        with self.assertRaises(ValueError):
            history.tag_plan(self.refs, records + [release(OLD, 10, draft=True)])

    @patch("cleanup_history.time.sleep")
    def test_cleanup_rechecks_before_delete_and_never_moves_tags(self, sleep):
        old = release(OLD, 9)
        records = self.releases + [old]
        for changed in ("none", "tag", "assets", "draft", "reappeared"):
            with self.subTest(changed=changed):
                api = Mock()
                def respond(method, path):
                    if method == "DELETE":
                        return
                    if path == "git/ref/tags/" + OLD:
                        return ref(OLD, sha="b" * 40 if changed == "tag" else SHA)
                    if path == "releases/9":
                        return dict(old, draft=changed == "draft", assets=[] if changed == "assets" else old["assets"])
                    if path.startswith("releases?"):
                        return records if changed == "reappeared" else self.releases
                    raise AssertionError(path)
                api.side_effect = respond
                if changed == "none":
                    history.delete_tags(api, {OLD: SHA}, records, self.refs)
                else:
                    with self.assertRaises(ValueError):
                        history.delete_tags(api, {OLD: SHA}, records, self.refs)
                writes = [c.args for c in api.call_args_list if c.args[0] != "GET"]
                expected = [("DELETE", "releases/9"), ("DELETE", "git/refs/tags/" + OLD)]
                self.assertEqual(writes, expected if changed == "none" else expected[:int(changed == "reappeared")])

    def test_run_restarted_after_plan_is_preserved(self):
        api = Mock(return_value=run(1, status="in_progress", run_attempt=2))
        with self.assertRaises(ValueError):
            history.delete_runs(api, [run(1)])
        api.assert_called_once_with("GET", "actions/runs/1")

    @patch("cleanup_history.time.sleep")
    def test_runs_mode_only_removes_unlinked_completed_builds(self, sleep):
        runs = [run(i) for i in range(1, 14)]
        releases = [release(NEW.replace("r42", "r1"), 29)]
        def respond(method, path):
            if method == "GET" and path.startswith("releases?"):
                return releases
            if method == "GET" and path.startswith("actions/runs?"):
                return {"workflow_runs": runs}
            if path == "actions/runs/2":
                return runs[1] if method == "GET" else None
            raise AssertionError((method, path))
        api = Mock(side_effect=respond)
        history.clean(api, "runs", trigger=3)
        self.assertEqual([c.args for c in api.call_args_list if c.args[0] != "GET"],
                         [("DELETE", "actions/runs/2")])

    @patch("cleanup_history.time.sleep")
    def test_tags_mode_is_idempotent_and_does_not_query_runs(self, sleep):
        refs = list(self.refs)
        def respond(method, path):
            if method == "GET":
                if path.startswith("releases?"):
                    return self.releases
                if path == "git/matching-refs/tags/":
                    return list(refs)
                if path == "git/ref/tags/" + OLD:
                    return ref(OLD)
            if method == "DELETE" and path == "git/refs/tags/" + OLD:
                refs.remove(ref(OLD))
                return
            raise AssertionError((method, path))
        history.clean(respond, "tags", history.fingerprint({OLD: SHA}, self.releases))
        history.clean(respond, "tags")
        self.assertEqual(refs, [ref(NEW), ref(PREV)])

    def test_preview_read_only_and_snapshot_drift_blocks_writes(self):
        def respond(method, path):
            self.assertEqual(method, "GET")
            if path == "git/matching-refs/tags/":
                return self.refs
            if path.startswith("releases?"):
                return self.releases
            if path.startswith("actions/runs?"):
                return {"workflow_runs": [run(i) for i in range(1, 12)]}
            raise AssertionError(path)
        history.clean(respond, "preview")
        with self.assertRaises(ValueError):
            history.clean(respond, "tags", "b" * 64)
        with self.assertRaises(ValueError):
            history.clean(respond, "invalid")

    def test_keep_ten_completed_firmware_runs_and_protect_current_and_linked(self):
        records = [run(i) for i in range(1, 14)]
        records.extend([run(14, status="in_progress"), run(15, status="queued"),
                        run(16, path=".github/workflows/test_ssrplus.yml"),
                        run(17, path=".github/workflows/cleanup_history.yml"), run(18, event="pull_request")])
        records[0]["path"] = ".github/workflows/release_wrt.yml"
        records[1]["path"] = ".github/workflows/release_wrt_all.yml"
        self.assertEqual([r["id"] for r in history.run_plan(records[::-1], {2, 3})], [1])
        self.assertEqual(len(history.run_plan(records[:10], set())), 0)

    def test_all_pages_before_writes_and_duplicate_rows_rejected(self):
        api = Mock(side_effect=[{"workflow_runs": [run(1)] * 100}, {"workflow_runs": [run(2)]}])
        rows = history.pages(api, "actions/runs", "workflow_runs")
        self.assertEqual(rows[-1], run(2))
        self.assertIn("page=2", api.call_args.args[1])
        with self.assertRaises(ValueError):
            history.run_plan(rows, set())

    def test_delete_accepts_empty_response_and_does_not_replay_timeout(self):
        with patch.dict(os.environ, GITHUB_REPOSITORY="owner/repo", GH_TOKEN="fixture"), patch.object(
                firmware_release.http.client, "HTTPSConnection") as connection:
            response = Mock(status=204)
            response.read.return_value = b""
            connection.return_value.getresponse.side_effect = [response, TimeoutError()]
            self.assertIsNone(firmware_release.github("DELETE", "actions/runs/123"))
            with self.assertRaises(TimeoutError):
                firmware_release.github("DELETE", "actions/runs/123")
            self.assertEqual(connection.return_value.request.call_count, 2)


if __name__ == "__main__":
    unittest.main()
