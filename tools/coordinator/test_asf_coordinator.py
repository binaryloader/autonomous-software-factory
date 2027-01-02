"""Offline tests using only synthetic repository responses."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import asf_coordinator as coord

EXAMPLES = Path(__file__).parent / "examples"
LIST = "/issues?state=all&sort=created&direction=asc&per_page=100&page=1"
REVIEWS = "/pulls/202/reviews?per_page=100&page=1"
COMMENTS = "/issues/202/comments?per_page=100&page=1"
AT = "2027-01-01T00:00:00Z"


class Check(unittest.TestCase):
    def setUp(self):
        self.board = coord.read(EXAMPLES / "board.json")
        self.data = coord.read(EXAMPLES / "responses.json")
        self.issues = {row["number"]: row for row in self.data[LIST]}
        self.pull = self.data["/pulls/202"]
        self.review = self.data[REVIEWS][0]
        self.requests = []

    def get(self, path):
        self.requests.append(path)
        return self.data[path]

    def check(self, **kwargs):
        rows, errors = coord.check(self.get, self.board, **kwargs)
        self.assertEqual(errors, [])
        return rows

    def test_six_states_and_daily_inventory(self):
        rows = self.check()
        self.assertIn("`Backlog` 상태를 유지한다.", rows["issue", 101])
        self.assertNotIn("→", rows["issue", 101])
        for n, expected in enumerate(coord.STATES[1:], 102):
            self.assertIn(f"→ `{expected}`", rows["issue", n])
        self.assertIn("카드 없음", rows["issue", 105])
        self.assertIn("카드를 추가", rows["issue", 105])
        self.assertIn("머지 없이 종료", rows["pr", 203])
        self.assertIn("In Review", rows["pr", 203])
        self.assertIn("PR 카드를 보관", rows["pr", 203])
        self.assertIn("연결된 이슈가 없다", rows["pr", 203])
        self.assertNotIn("203", rows["issue", 104])
        self.assertNotIn("연결된 이슈가 없다", rows["pr", 202])
        text = coord.draft(AT, rows, [], {})
        for value in (AT, "/issues/104", "`In Progress` → `In Review`", "리뷰를 요청했다", "후속 조치를 확인", "/pull/203"):
            self.assertIn(value, text)

    def test_only_explicit_links(self):
        body = (f"참고 {coord.link('pr', 203)}\n```md\n- 구현 PR: #203\n```\n"
                f"- 구현 PR: {coord.link('pr', 202)}\n- 구현 PR: #201")
        self.assertEqual(coord.implementation(body, {201, 202, 203}), {201, 202})
        for bad in ("#999", "https://example.org/pull/201", f"[PR #201]({coord.WEB}/pull/202)"):
            with self.assertRaises(coord.Incomplete):
                coord.implementation("- 구현 PR: " + bad, {201, 202})

    def test_unknown_link_prevents_false_orphan(self):
        self.issues[104]["body"] = "- 구현 PR: #999"
        rows, errors = coord.check(self.get, self.board)
        self.assertNotIn(("issue", 104), rows)
        self.assertIn("구현 PR 기록", errors[0])
        self.assertNotIn("연결된 이슈가 없다", rows["pr", 202])

    def test_old_activity_and_research_without_a_pr(self):
        self.issues[101]["updated_at"] = self.board["records"]["101"]["updated_at"] = "2020-01-01T00:00:00Z"
        self.board["records"]["101"]["started"] = "조사 시작"
        self.assertIn("In Progress", self.check()["issue", 101])
        self.board["records"]["101"]["blocked"] = "시험 환경 대기"
        self.assertIn("Blocked", self.check()["issue", 101])

    def test_stale_or_missing_record(self):
        del self.board["records"]["101"]
        self.issues[102]["updated_at"] = "2027-01-02T00:00:00Z"
        rows, errors = coord.check(self.get, self.board)
        self.assertEqual(len(errors), 2)
        self.assertNotIn(("issue", 101), rows)
        self.assertNotIn(("issue", 102), rows)
        self.assertIn(("issue", 103), rows)

    def test_done_needs_every_checked_condition_and_evidence(self):
        for change in ("", "\n- [ ] 검증했다.", "\n- [x] 검증했다.", "\n1. [ ] 검증했다.", "\n- [x] 배포를 확인했다."):
            with self.subTest(change=change):
                self.issues[106]["body"] = "## 완료 조건\n- [x] 배포를 확인했다." + change
                if not change:
                    self.board["records"]["106"]["evidence"] = {}
                else:
                    self.board["records"]["106"]["evidence"] = {"배포를 확인했다.": coord.WEB + "/issues/106"}
                line = self.check(closed=106)["issue", 106]
                self.assertIn("완료 조건별 근거", line)
                self.assertNotIn("→", line)

    def test_open_even_with_evidence(self):
        self.issues[106]["state"] = "open"
        self.assertNotIn("Done", self.check()["issue", 106])

    def test_closed_with_work_left_or_open_pr(self):
        self.board["records"]["106"]["remaining"] = "배포 확인"
        self.assertIn("판정을 보류", self.check(closed=106)["issue", 106])
        del self.board["records"]["106"]["remaining"]
        self.issues[106]["body"] = "- 구현 PR: #202\n" + self.issues[106]["body"]
        self.assertIn("판정을 보류", self.check(closed=106)["issue", 106])

    def test_merge_keeps_other_implementation_pr_in_scope(self):
        self.issues[103]["body"] += "\n- 구현 PR: #202"
        rows = self.check(merged=201)
        self.assertIn("→ `In Review`", rows["issue", 103])
        self.assertIn(("pr", 202), rows)
        self.assertNotIn(("issue", 104), rows)

    def test_merge_and_close_scope(self):
        rows = self.check(merged=201)
        self.assertEqual(set(rows), {("issue", 103), ("pr", 201)})
        self.assertIn("In Progress", rows["issue", 103])
        self.assertIn("종료 보고", rows["issue", 103])
        self.assertEqual(self.requests, [LIST, "/pulls/201"])
        self.requests.clear()
        self.assertEqual(set(self.check(closed=106)), {("issue", 106)})
        self.assertEqual(self.requests, [LIST])
        self.issues[103]["body"] = ""
        self.assertIn("연결된 이슈가 없다", self.check(merged=201)["pr", 201])

    def test_wrong_event(self):
        with self.assertRaises(coord.Incomplete):
            self.check(closed=101)
        self.issues[103]["body"] += "\n- 구현 PR: #203"
        rows, errors = coord.check(self.get, self.board, merged=203)
        self.assertFalse(rows)
        self.assertIn("머지 여부", errors[0])

    def test_mismatched_response_urls(self):
        for path, field in ((REVIEWS, "pull_request_url"), (COMMENTS, "issue_url")):
            with patch.dict(self.data[path][0], {field: coord.API + "/pulls/201"}):
                rows, errors = coord.check(self.get, self.board)
                self.assertNotIn(("issue", 104), rows)
                self.assertIn("PR 번호", errors[0])

    def test_inconsistent_pull_details_or_missing_request_record(self):
        for change in ({"state": "closed"}, {"html_url": coord.WEB + "/pull/201"}, {"merged": True}):
            with self.subTest(change=change), patch.dict(self.pull, change):
                rows, errors = coord.check(self.get, self.board)
                self.assertIn("PR 상태와 머지 여부", errors[0])
                self.assertNotIn(("pr", 202), rows)
                self.assertNotIn(("issue", 104), rows)
        del self.board["reviews"]["202"]
        rows, errors = coord.check(self.get, self.board)
        self.assertIn("리뷰 요청 기록", errors[0])
        self.assertNotIn(("pr", 202), rows)
        self.assertNotIn(("issue", 104), rows)

    def test_conflict_and_request_without_verdict(self):
        line = self.check()["pr", 202]
        for value in ("대상 브랜치와 충돌", "충돌을 해결", "리뷰 요청 뒤", "판정을 요청"):
            self.assertIn(value, line)
        self.pull["mergeable"] = True
        self.board["reviews"]["202"]["request"] = None
        self.assertEqual(self.check()["pr", 202], "")
        self.pull["requested_teams"] = [{"slug": "review"}]
        self.assertIn("판정을 요청", self.check()["pr", 202])

    def test_approval_requires_current_commit_and_last_verdict(self):
        self.review["state"] = "APPROVED"
        self.data[REVIEWS].insert(0, dict(self.review, id=502, state="COMMENTED", submitted_at="2027-01-01T03:00:00Z"))
        self.board["reviews"]["202"]["count"] = 2
        line = self.check()["pr", 202]
        self.assertIn("최신 HEAD에 승인", line)
        self.assertIn("머지 조건을 확인", line)
        self.assertNotIn("판정을 요청", line)
        self.pull["head"]["sha"] = "b" * 40
        self.assertNotIn("승인", self.check()["pr", 202])
        self.pull["head"]["sha"] = "a" * 40
        for state in ("DISMISSED", "CHANGES_REQUESTED"):
            self.data[REVIEWS][0]["state"] = state
            self.assertNotIn("승인", self.check()["pr", 202])
        self.data[REVIEWS][0]["user"] = {"login": "other"}
        self.assertIn("승인", self.check()["pr", 202])

    def test_dismissed_approval_reopens_review_wait_in_draft(self):
        self.pull["mergeable"] = True
        self.review["state"] = "APPROVED"
        before = self.check()
        self.assertIn("최신 HEAD에 승인", before["pr", 202])
        self.review["state"] = "DISMISSED"
        text = coord.draft(AT, self.check(), [], before)
        self.assertIn("/pull/202", text)
        self.assertIn("판정을 요청", text)
        self.assertNotIn("점검 사유가 해소", text)
        self.assertNotIn("최신 HEAD에 승인", text)

    def test_dismissal_supersedes_only_the_same_reviewers_verdict(self):
        self.review["state"] = "APPROVED"
        later = dict(self.review, id=502, state="DISMISSED", submitted_at="2027-01-01T01:30:00Z")
        self.data[REVIEWS].append(later)
        self.board["reviews"]["202"]["count"] = 2
        self.assertIn("판정을 요청", self.check()["pr", 202])
        later["user"] = {"login": "other"}
        self.assertNotIn("판정을 요청", self.check()["pr", 202])

    def test_verdict_before_new_request(self):
        self.review["state"] = "CHANGES_REQUESTED"
        self.assertNotIn("판정을 요청", self.check()["pr", 202])
        self.data[COMMENTS][0]["created_at"] = "2027-01-01T02:00:00Z"
        self.assertIn("판정을 요청", self.check()["pr", 202])

    def test_ambiguous_or_unknown_verdict(self):
        self.review["state"] = "APPROVED"
        with self.assertRaises(coord.Incomplete):
            coord.verdicts([self.review, dict(self.review, id=503, state="DISMISSED")])
        for change in ({"state": "UNKNOWN"}, {"submitted_at": "2027-02-29T11:00:00Z"}, {"commit_id": None}):
            with self.assertRaises(coord.Incomplete):
                coord.verdicts([dict(self.review, **change)])

    def test_incomplete_pull_holds_only_affected_items(self):
        for path, value, scope in ((REVIEWS, [], "리뷰 목록"), (COMMENTS, [], "일반 댓글"),
                                   ("/pulls/202", dict(self.pull, mergeable=None), "충돌 여부"),
                                   ("/pulls/202", dict(self.pull, requested_reviewers=[None]), "리뷰 요청 목록")):
            with self.subTest(scope=scope), patch.dict(self.data, {path: value}):
                rows, errors = coord.check(self.get, self.board)
                self.assertNotIn(("issue", 104), rows)
                self.assertNotIn(("pr", 202), rows)
                self.assertIn(("issue", 101), rows)
                self.assertIn(scope, errors[0])
                self.assertIn("/issues/104", errors[1])

    def test_truncated_or_duplicate_inventory(self):
        for invalid in (self.data[LIST][:-1], self.data[LIST][:-1] + [self.data[LIST][0]]):
            with patch.dict(self.data, {LIST: invalid}), self.assertRaises(coord.Incomplete):
                coord.check(self.get, self.board)
        self.board["cards"].pop()
        with self.assertRaises(coord.Incomplete):
            coord.check(self.get, self.board)

    def test_page_boundary_and_missing_next_page(self):
        with patch.object(coord, "PAGE_SIZE", 2):
            data = {"/items?per_page=2&page=1": [{"id": 1}, {"id": 2}]}
            with self.assertRaisesRegex(coord.Incomplete, "2페이지"):
                coord.pages(data.__getitem__, "/items", 2, "목록")
            data["/items?per_page=2&page=2"] = [{"id": 3}]
            self.assertEqual(len(coord.pages(data.__getitem__, "/items", 3, "목록")), 3)

    def test_only_changed_rows_and_resolved_alert(self):
        before = self.check()
        self.board["cards"][1]["status"] = "Ready"
        text = coord.draft(AT, self.check(), [], before)
        self.assertIn("/issues/102", text)
        self.assertIn("`Ready` 상태를 유지한다.", text)
        self.assertNotIn("→", text)
        self.assertEqual(text.count("https://"), 1)
        self.pull["mergeable"] = True
        self.review["state"] = "APPROVED"
        self.assertIn("승인", coord.draft(AT, self.check(), [], before))
        self.review["state"] = "CHANGES_REQUESTED"
        self.assertIn("점검 사유가 해소", coord.draft(AT, self.check(), [], before))

    def test_private_inputs_are_not_copied(self):
        self.board["records"]["105"]["blocked"] = "private reason"
        self.issues[101]["body"] = "private body"
        self.review["user"]["login"] = "private login"
        self.review["state"] = "APPROVED"
        rows = self.check()
        self.assertNotIn("private", coord.draft(AT, rows, [], {}))
        self.assertIn("게시할 변경 사항이 없다", coord.draft("2027-01-02T00:00:00Z", rows, [], rows))

    def test_malformed_board_and_comparison(self):
        self.board["cards"][1]["number"] = 101
        with self.assertRaises(coord.Incomplete):
            coord.check(self.get, self.board)
        with self.assertRaises(coord.Incomplete):
            coord.previous({"repository": coord.REPO, "rows": [["pr", True, ""]]})
        with self.assertRaises(coord.Incomplete):
            json.loads('{"cards": [], "cards": []}', object_pairs_hook=coord.unique)

    def test_fixed_get_requests_without_writes(self):
        def respond(request, timeout):
            self.assertEqual(request.get_method(), "GET")
            self.assertIsNone(request.data)
            self.assertFalse(request.has_header("Authorization"))
            self.assertTrue(request.full_url.startswith(coord.API + "/"))
            path = request.full_url[len(coord.API):]
            response = io.BytesIO(json.dumps(self.get(path)).encode())
            response.status = 200
            return response

        with patch.object(coord, "build_opener") as opener:
            opener.return_value.open.side_effect = respond
            rows, errors = coord.check(coord.public_get, self.board)
        self.assertFalse(errors)
        self.assertEqual(len(rows), 9)
        self.assertCountEqual(self.requests, self.data.keys())

    def test_get_failure_without_response_text_in_draft(self):
        def fail(path):
            if path == REVIEWS:
                raise OSError("private failure")
            return self.get(path)
        rows, errors = coord.check(fail, self.board)
        text = coord.draft(AT, rows, errors, {})
        self.assertIn("판정 보류", text)
        self.assertIn("리뷰 목록 1페이지", text)
        self.assertNotIn("private", text)
        self.assertNotIn(("issue", 104), rows)

    def test_event_save_requires_previous_report(self):
        args = [str(EXAMPLES / "board.json"), "--responses", str(EXAMPLES / "responses.json")]
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "partial.json"
            for event in (["--merged", "201"], ["--closed", "106"]):
                with self.subTest(event=event), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(coord.main(args + event), 0)
                    with self.assertRaises(SystemExit) as caught:
                        coord.main(args + event + ["--save", str(target)])
                    self.assertEqual(caught.exception.code, 2)
                    self.assertIn("--previous", err.getvalue())
                    self.assertFalse(target.exists())

    def test_replay_and_baseline_across_scopes(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(coord, "build_opener") as opener:
            base = str(Path(folder) / "base.json")
            new = str(Path(folder) / "new.json")
            args = [str(EXAMPLES / "board.json"), "--responses", str(EXAMPLES / "responses.json")]
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(io.StringIO()):
                self.assertEqual(coord.main(args + ["--daily", "--save", base]), 0)
                self.assertEqual(coord.main(args + ["--merged", "201", "--previous", base, "--save", new]), 0)
                self.assertEqual(coord.main(args + ["--daily", "--previous", new]), 0)
                self.assertEqual(coord.main(args + ["--daily", "--save", new]), 2)
            self.assertEqual(out.getvalue().count("게시할 변경 사항이 없다."), 2)
            self.assertEqual(coord.read(Path(base)), coord.read(Path(new)))
            opener.assert_not_called()

    def test_incomplete_replay_does_not_save(self):
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(io.StringIO()) as out:
            target = Path(folder) / "result.json"
            source = Path(folder) / "responses.json"
            del self.data[REVIEWS]
            source.write_text(json.dumps(self.data), encoding="utf-8")
            result = coord.main([str(EXAMPLES / "board.json"), "--responses", str(source), "--daily", "--save", str(target)])
            self.assertEqual(result, 1)
            self.assertIn("판정 보류", out.getvalue())
            self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
