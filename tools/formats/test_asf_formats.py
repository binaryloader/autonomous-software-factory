"""Tests for asf_formats.py.

The cases that ship with the definitions are the main test: every case must
give exactly the conditions it names. The rest covers what the cases cannot
say: how a text is read, how the definitions are loaded, and what the
command line prints.

Run from this folder: python3 -B -m unittest test_asf_formats
"""

from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Optional

import asf_formats as fmt

FORMATS = fmt.Formats.load()
LIBRARY = fmt.Library.load()
LATEST = LIBRARY.latest
FORMATS_OF_ONE = LIBRARY.versions[0]
REPO = FORMATS.common["repo"]
HEAD = "0123456789abcdef0123456789abcdef01234567"
OLDER = "89abcdef0123456789abcdef0123456789abcdef"
HEAD_LINK = f"[{HEAD[:7]}]({REPO}/commit/{HEAD})"
ISSUE_LINK = f"[#101]({REPO}/issues/101)"
FOOTER = "<sub>model: `some-model` · effort: `high`</sub>"
CLAUDE, CODEX = "binaryloader-asf-claude[bot]", "binaryloader-asf-codex[bot]"
THREAD = {"pr": 103, "thread_pr": 103, "reply_to": 5, "root_id": 5}
REVIEW_FACTS = {
    "head": HEAD,
    "commit_id": HEAD,
    "reviewed_head": HEAD,
    "event": "APPROVE",
    "blocking": False,
    "policies": {"R1": "필수", "R2": "이관 가능"},
}


def conditions(kind: str, body: str, facts: Optional[dict[str, Any]] = None, **how: Any) -> list[str]:
    return sorted({finding.condition for finding in FORMATS.check(kind, body, {} if facts is None else facts, **how)})


def review(**changes: str) -> str:
    parts = {
        "decision": f"승인 | HEAD {HEAD_LINK}",
        "rows": "- R1 | 충족 | 본문과 게시 순서가 일치했다\n- R2 | 충족 | 두 판이 같은 목록을 가리킨다",
        "scope": "회의록과 두 README를 대조했다.",
        "checks": "상대 링크의 대상 파일이 모두 있었다.",
        "later": "없다.",
        "footer": FOOTER,
    }
    parts.update(changes)
    return (
        f"## 1. 판정\n\n{parts['decision']}\n\n## 2. 검토 항목별 판정\n\n{parts['rows']}\n\n"
        f"## 3. 확인한 범위\n\n{parts['scope']}\n\n## 4. 실행한 검사\n\n{parts['checks']}\n\n"
        f"## 5. 다음 PR로 미룰 항목\n\n{parts['later']}\n\n{parts['footer']}"
    )


INLINE = "심각도 낮음 | 머지 전 수정 선택\n문제: 두 조건이 한 문장에 있다.\n근거: 한 문장에 조건 둘이 나온다.\n제안: 두 문장으로 나눈다."
INLINE_FACTS = {"location": ["a.md", 3, "RIGHT"], "locations": [["a.md", 3, "RIGHT"]], "head": HEAD, "commit_id": HEAD}
INLINE_2 = (
    "머지 전 수정 선택 | 심각도 낮음\n\n- 문제: 두 조건이 한 문장에 있다.\n- 근거: 한 문장에 조건 둘이 나온다.\n- 제안: 두 문장으로 나눈다."
)
REVIEW_FACTS_2 = {**REVIEW_FACTS, "requested": ["R1", "R2"], "blocking_comments": 0}


def latest(kind: str, body: str, facts: Optional[dict[str, Any]] = None, **how: Any) -> list[str]:
    return sorted({finding.condition for finding in LATEST.check(kind, body, {} if facts is None else facts, **how)})


def review_2(**changes: str) -> str:
    parts = {
        "decision": f"승인 | HEAD {HEAD_LINK}",
        "counts": "검토 항목 2개 중 미충족 0개, 미확인 0개, 이관 0개예요.",
        "comments": "이번 리뷰에서 머지 전 수정이 필요한 인라인 의견은 0건이에요.",
        "requests": "",
        "open": "",
        "folded": "<details>\n<summary>충족 2개</summary>\n\n- R1 | 충족 | 본문과 게시 순서가 일치했다\n- R2 | 충족 | 두 판이 같은 목록을 가리킨다\n\n</details>",
        "later": "없다.",
    }
    parts.update(changes)
    first = "\n".join(one for one in (parts["counts"], parts["comments"], parts["requests"]) if one)
    rows = "\n\n".join(one for one in (parts["open"], parts["folded"]) if one)
    return (
        f"## 1. 판정\n\n{parts['decision']}\n\n{first}\n\n## 2. 검토 항목별 판정\n\n{rows}\n\n"
        f"## 3. 확인한 범위\n\n회의록과 두 README를 대조했다.\n\n## 4. 실행한 검사\n\n상대 링크의 대상 파일이 모두 있었다.\n\n"
        f"## 5. 다음 PR로 미룰 항목\n\n{parts['later']}\n\n{FOOTER}"
    )


class CasesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.cases = fmt.load_cases(FORMATS)

    def test_every_case_gives_exactly_the_conditions_it_names(self) -> None:
        for kind, cases in self.cases.items():
            for case in cases:
                with self.subTest(kind=kind, case=case["name"]):
                    self.assertEqual(conditions(kind, case["body"], case["facts"]), sorted(set(case["expected"])))
        self.assertEqual(fmt.run_cases(FORMATS), [])

    def test_every_kind_has_cases_that_pass_and_cases_that_are_blocked(self) -> None:
        self.assertEqual(sorted(self.cases), sorted(FORMATS.kinds))
        for kind, cases in self.cases.items():
            self.assertTrue(any(not case["expected"] for case in cases), kind)
            self.assertTrue(any(case["expected"] for case in cases), kind)
            self.assertEqual(len({case["name"] for case in cases}), len(cases), kind)

    def test_every_condition_of_a_kind_is_shown_by_a_case(self) -> None:
        for kind, cases in self.cases.items():
            shown = {name for case in cases for name in case["expected"]}
            self.assertEqual(shown, set(FORMATS.conditions(kind)), kind)

    def test_a_finding_names_a_place_and_never_the_text(self) -> None:
        for kind, cases in self.cases.items():
            for case in cases:
                for finding in FORMATS.check(kind, case["body"], case["facts"]):
                    self.assertRegex(finding.place, r"\A(body|facts|line [1-9][0-9]*)\Z")
                    self.assertEqual(finding.shown(), f"{finding.place} | {finding.condition}")


class ReadingTest(unittest.TestCase):
    def inert(self, body: str) -> list[bool]:
        return [line.inert for line in fmt.read_lines(body)]

    def test_line_endings_and_the_final_newline_do_not_matter(self) -> None:
        self.assertEqual(conditions("inline", INLINE.replace("\n", "\r\n") + "\r\n", INLINE_FACTS), [])
        self.assertEqual([line.text for line in fmt.read_lines("a  \nb\n")], ["a", "b"])
        self.assertEqual(len(fmt.read_lines("a\n\n")), 2)

    def test_fences_open_and_close_by_the_same_character_and_length(self) -> None:
        self.assertEqual(self.inert("a\n```md\nb\n```\nc"), [False, True, True, True, False])
        self.assertEqual(self.inert("~~~~\nb\n~~~\n```\n~~~~~\nc"), [True, True, True, True, True, False])
        self.assertEqual(self.inert("```\nb\n``` not a close\nc\n```\nd"), [True, True, True, True, True, False])
        self.assertEqual(self.inert("``` a `b`\nc"), [False, False])
        self.assertEqual(self.inert("   ```\nb\n   ```\nc"), [True, True, True, False])
        self.assertEqual(self.inert("    ```\nb"), [False, False])

    def test_the_fences_of_a_text_are_told_line_by_line(self) -> None:
        text = "글\n```suggestion\n`abc`\n```\n> ```\n글\r\n~~~\r\n```\r\n~~~\r\n\n```a`b\n끝"
        told = fmt.fenced(text)
        self.assertEqual(len(told), len(text.split("\n")))
        self.assertEqual(told, [False, True, True, True, False, False, True, True, True, False, False, False])
        # The lines the reader calls inert are these and the quotes, and nothing else.
        self.assertEqual([line.inert for line in fmt.read_lines(text)], [one or number == 4 for number, one in enumerate(told)])
        # A fence that never closes holds every line after it.
        self.assertEqual(fmt.fenced("```\n글\n글"), [True, True, True])
        self.assertEqual(fmt.fenced(""), [False])

    def test_quotes_are_never_headings_or_items(self) -> None:
        self.assertEqual(self.inert("> ## 1. 판정\n  > x\n     > y"), [True, True, False])

    def test_a_heading_carries_a_number_and_stands_at_the_margin(self) -> None:
        heads = [FORMATS.heading(line) for line in fmt.read_lines("## 1. 판정\n ## 2. 범위\n## 판정\n## 03. 범위\n### 1. 범위\n## 12. 긴 제목 하나")]
        self.assertEqual(heads, [(1, "판정"), None, None, None, None, (12, "긴 제목 하나")])

    def test_a_template_reads_its_fields_in_order(self) -> None:
        row = fmt.Template("- [{mark}] {id} | {policy} | {text}")
        self.assertEqual(row.fields, ["mark", "id", "policy", "text"])
        self.assertEqual(row.read("- [ ] R1 | 필수 | 본문 | 뒤"), [("mark", " "), ("id", "R1"), ("policy", "필수"), ("text", "본문 | 뒤 ")])
        self.assertEqual(row.read("- [x] R1 | 필수"), [("mark", "x"), ("id", "R1"), ("policy", "필수 "), ("text", None)])
        self.assertEqual(row.read("- [x] R1 | 필수 |"), [("mark", "x"), ("id", "R1"), ("policy", "필수"), ("text", "")])
        self.assertIsNone(row.read("* [x] R1"))
        self.assertTrue(fmt.Template("근거: {evidence}").starts("근거:"))
        self.assertFalse(fmt.Template("근거: {evidence}").starts("근거"))
        pair = fmt.Template("{a} | {b}")
        self.assertEqual((pair.lead, pair.starts("무엇이든")), ("", True))
        # A template that opens with a field has no text before it, not an empty one.
        self.assertEqual(pair.parts, [("field", "a"), ("literal", " | "), ("field", "b")])
        self.assertEqual(pair.read(" | x"), [("a", ""), ("b", "x ")])
        self.assertEqual(pair.read("x"), [("a", "x "), ("b", None)])
        case = fmt.Template("반영 | {commit}")
        self.assertEqual([case.cut_short(text) for text in ("반영", "반영 |", "반", "미반영", "")], [True, False, False, False, False])

    def test_links_must_belong_to_the_repository_and_agree_with_their_label(self) -> None:
        self.assertEqual(FORMATS.commit_sha(HEAD_LINK), HEAD)
        self.assertIsNone(FORMATS.commit_sha(f"[{OLDER[:7]}]({REPO}/commit/{HEAD})"))
        self.assertIsNone(FORMATS.commit_sha(f"[{HEAD[:7]}](https://github.com/other/place/commit/{HEAD})"))
        self.assertIsNone(FORMATS.commit_sha(f"`{HEAD[:7]}`"))
        self.assertIsNone(FORMATS.commit_sha(HEAD_LINK + " 외"))
        self.assertEqual(FORMATS.issue_number(ISSUE_LINK), 101)
        self.assertIsNone(FORMATS.issue_number(f"[#101]({REPO}/issues/102)"))
        self.assertIsNone(FORMATS.issue_number(f"[#101]({REPO}/pull/101)"))
        self.assertIsNone(FORMATS.issue_number("#101"))


class LayersTest(unittest.TestCase):
    def test_a_finding_in_the_body_stops_the_comparison_with_facts(self) -> None:
        stale = {**INLINE_FACTS, "head": OLDER}
        self.assertEqual(conditions("inline", INLINE, stale), ["stale_head"])
        self.assertEqual(conditions("inline", INLINE.replace("문제: ", "문제 "), stale), ["unexpected_line"])
        self.assertEqual(conditions("inline", INLINE + "\n" + FOOTER, stale), ["invalid_footer"])

    def test_the_body_alone_can_be_checked(self) -> None:
        self.assertEqual(FORMATS.check("inline", INLINE, None, body_only=True), [])
        self.assertEqual(FORMATS.check("inline", INLINE, {"head": OLDER}, body_only=True), [])
        with self.assertRaises(fmt.FormatError):
            FORMATS.check("inline", INLINE, None)
        with self.assertRaises(fmt.FormatError):
            FORMATS.check("inline", INLINE, ["head"])  # type: ignore[arg-type]

    def test_the_body_can_be_read_for_the_fields_it_states(self) -> None:
        items = "## 1. 리뷰 요청\n\n- [ ] R1 | 필수 | 하나를 대조한다\n- [x] R2 | 이관 가능 | 둘을 대조한다"
        found, fields = FORMATS.read_body("pr_checklist", items)
        self.assertEqual(found, [])
        self.assertEqual(fields, {"marks": {"R1": " ", "R2": "x"}, "policies": {"R1": "필수", "R2": "이관 가능"}})
        found, fields = FORMATS.read_body("inline", INLINE.replace("선택", "필수"))
        self.assertEqual((found, fields["blocking"], fields["severity"]), ([], "필수", "낮음"))
        found, fields = FORMATS.read_body("reviewer_reply", f"해결 | HEAD {HEAD_LINK}\n근거: 고친 줄을 확인했다.")
        self.assertEqual((found, fields["resolution"], FORMATS.commit_sha(fields["commit"])), ([], "해결", HEAD))
        found, fields = FORMATS.read_body("author_reply", f"이관 | {ISSUE_LINK}\n근거: 범위 밖이다.")
        self.assertEqual((found, FORMATS.issue_number(fields["issue"])), ([], 101))
        # Reading asks for no facts, and what it finds is what a check of the body alone finds.
        broken = items.replace("- [x] R2", "- [x] R1")
        found, fields = FORMATS.read_body("pr_checklist", broken)
        self.assertEqual([one.shown() for one in found], ["line 4 | duplicate_id"])
        self.assertEqual(found, FORMATS.check("pr_checklist", broken, None, body_only=True))
        # An item that was not read is not among the policies: the caller must not use them then.
        self.assertEqual(fields["policies"], {"R1": "필수"})
        with self.assertRaises(fmt.FormatError):
            FORMATS.read_body("pr_checklist", None)  # type: ignore[arg-type]
        with self.assertRaises(fmt.FormatError):
            FORMATS.read_body("memo", items)

    def test_a_fact_of_the_wrong_shape_counts_as_missing(self) -> None:
        bad = {
            "head": [HEAD[:7], HEAD.upper(), 1, None],
            "commit_id": [HEAD + "0", ""],
            "location": [["a.md", 3], ["a.md", "3", "RIGHT"], ["a.md", 0, "RIGHT"], ["a.md", 3, "BOTH"], ["", 3, "RIGHT"], "a.md"],
            "locations": [["a.md", 3, "RIGHT"], [["a.md", True, "RIGHT"]], None],
        }
        for name, values in bad.items():
            for value in values:
                with self.subTest(name=name, value=value):
                    self.assertEqual(conditions("inline", INLINE, {**INLINE_FACTS, name: value}), ["facts_missing"])
        reply = f"이관 동의 | HEAD {HEAD_LINK}\n후속 이슈: {ISSUE_LINK}\n근거: 따로 다룬다."
        facts = {**THREAD, "actor": CODEX, "role_actor": CODEX, "head": HEAD, "reviewed_head": HEAD, "proposed_issue": 101, "issues": [101]}
        self.assertEqual(conditions("reviewer_reply", reply, facts), [])
        for name, value in (("pr", True), ("pr", "103"), ("actor", " "), ("issues", [101, "102"]), ("issues", 101), ("proposed_issue", "101")):
            with self.subTest(name=name, value=value):
                self.assertEqual(conditions("reviewer_reply", reply, {**facts, name: value}), ["facts_missing"])
        author = {**THREAD, "actor": CLAUDE, "role_actor": CLAUDE, "commits": [OLDER, HEAD]}
        applied = f"반영 | {HEAD_LINK}\n근거: 나눠 적었다."
        self.assertEqual(conditions("author_reply", applied, author), [])
        for value in ([HEAD, "abc"], [HEAD, 5], HEAD, [[HEAD]]):
            self.assertEqual(conditions("author_reply", applied, {**author, "commits": value}), ["facts_missing"])
        items = "## 1. 리뷰 요청\n\n- [ ] R1 | 필수 | 하나를 대조한다"
        self.assertEqual(conditions("pr_checklist", items, {"checked_ids": [], "retired_ids": ["R7"]}), [])
        for name, value in (("checked_ids", ["R1", "x"]), ("checked_ids", [1]), ("retired_ids", ["R7", ""]), ("retired_ids", "R7")):
            self.assertEqual(conditions("pr_checklist", items, {"checked_ids": [], "retired_ids": [], name: value}), ["facts_missing"])
        for value in ({"R1": "선택", "R2": "필수"}, {"1": "필수", "R2": "필수"}, ["R1", "R2"]):
            self.assertEqual(conditions("review", review(), {**REVIEW_FACTS, "policies": value}), ["facts_missing"])
        self.assertEqual(conditions("review", review(), {**REVIEW_FACTS, "blocking": 0}), ["facts_missing"])

    def test_a_fact_is_asked_for_only_when_its_condition_is_judged(self) -> None:
        facts = {**THREAD, "actor": CLAUDE, "role_actor": CLAUDE}
        self.assertEqual(conditions("author_reply", "미반영 | 그대로 둔다.\n근거: 다음 문장에 있다.", facts), [])
        self.assertEqual(conditions("author_reply", f"반영 | {HEAD_LINK}\n근거: 나눠 적었다.", facts), ["facts_missing"])
        self.assertEqual(conditions("author_reply", f"이관 | {ISSUE_LINK}\n근거: 따로 다룬다.", facts), ["facts_missing"])
        self.assertEqual(conditions("review", review(), REVIEW_FACTS), [])

    def test_a_missing_fact_does_not_hide_what_the_other_facts_show(self) -> None:
        facts = {key: value for key, value in REVIEW_FACTS.items() if key != "policies"}
        self.assertEqual(conditions("review", review(), {**facts, "event": "COMMENT"}), ["event_mismatch", "facts_missing"])

    def test_an_unknown_kind_is_refused(self) -> None:
        with self.assertRaises(fmt.FormatError):
            FORMATS.check("issue", "text", {})
        with self.assertRaises(fmt.FormatError):
            FORMATS.check("inline", None, {})  # type: ignore[arg-type]


class KindsTest(unittest.TestCase):
    """What the cases leave open, kind by kind."""

    def test_checklist_items_stay_together_after_the_guidance(self) -> None:
        facts = {"checked_ids": [], "retired_ids": []}
        items = "- [ ] R1 | 필수 | 하나를 대조한다\n- [ ] R2 | 이관 가능 | 둘을 대조한다"
        guided = "## 3. 리뷰 요청\n\n누가 리뷰하는지 적는다.\n\n```md\n- [ ] R9 | 필수 | 예시\n```\n> - [x] R8 | 필수 | 인용\n\n" + items
        self.assertEqual(conditions("pr_checklist", guided + "\n\n## 4. 관련 작업\n\n- [ ] 다른 목록", facts), [])
        self.assertEqual(conditions("pr_checklist", guided.replace("하나를 대조한다\n", "하나를 대조한다\n\n")), ["unexpected_line"])
        self.assertEqual(conditions("pr_checklist", guided + "\n\n덧붙이는 말"), ["unexpected_line"])
        self.assertEqual(conditions("pr_checklist", guided.replace("- [ ] R1", "- [v] R1")), ["unexpected_line"])
        self.assertEqual(conditions("pr_checklist", guided.replace("| 하나를 대조한다", "|")), ["unexpected_line"])
        self.assertEqual(conditions("pr_checklist", guided.replace("R2", "r2")), ["missing_id"])
        self.assertEqual(conditions("pr_checklist", guided.replace("- [ ] R1", "- [x] R1"), {**facts, "checked_ids": ["R1"]}), [])
        self.assertEqual(conditions("pr_checklist", guided, {**facts, "checked_ids": ["R1"]}), ["invalid_mark"])
        self.assertEqual(conditions("pr_checklist", guided, {"checked_ids": [], "retired_ids": ["R2", "R7"]}), ["reused_id"])

    def test_only_the_marks_of_the_review_items_are_left_out(self) -> None:
        body = (
            "요약이다.\n\n## 1. 리뷰 요청\n\n안내 문단이다.\n\n- [ ] R1 | 필수 | 하나를 대조한다\n- [ ] R2 | 이관 가능 | 둘을 대조한다\n\n"
            "```md\n- [ ] R7 | 필수 | 요청 안의 예시\n```\n> - [ ] R6 | 필수 | 요청 안의 인용\n\n"
            "## 2. 관련 작업\n\n- [ ] 다른 목록\n```md\n- [ ] R9 | 필수 | 예시\n```\n> - [ ] R8 | 필수 | 인용"
        )
        plain = FORMATS.without_marks(body)
        self.assertEqual(FORMATS.without_marks(body.replace("- [ ] R1", "- [x] R1").replace("- [ ] R2", "- [x] R2")), plain)
        self.assertEqual(FORMATS.without_marks(body.replace("\n", "\r\n") + "\n"), plain)
        self.assertIn("- [] R1 | 필수 | 하나를 대조한다", plain)
        # Everything else shows: the words of an item, its policy, an item added or dropped,
        # a box outside the review request, and a line that is not read as an item.
        for old, new in (
            ("하나를 대조한다", "하나를 확인한다"),
            ("R2 | 이관 가능", "R2 | 필수"),
            ("- [ ] R2 | 이관 가능 | 둘을 대조한다\n", ""),
            ("둘을 대조한다\n", "둘을 대조한다\n- [ ] R3 | 필수 | 셋을 대조한다\n"),
            ("- [ ] 다른 목록", "- [x] 다른 목록"),
            ("- [ ] R9", "- [x] R9"),
            ("> - [ ] R8", "> - [x] R8"),
            # Inside the review request as well, a line in a code block or a quote is no item.
            ("- [ ] R7", "- [x] R7"),
            ("> - [ ] R6", "> - [x] R6"),
            ("- [ ] R1", "- [v] R1"),
            ("- [ ] R1", "* [x] R1"),
            ("안내 문단이다.", "안내 문단을 고쳤다."),
            ("요약이다.", "요약을 고쳤다."),
        ):
            self.assertIn(old, body)
            self.assertNotEqual(FORMATS.without_marks(body.replace(old, new)), plain, old)
        with self.assertRaises(fmt.FormatError):
            FORMATS.without_marks(None)  # type: ignore[arg-type]

    def test_a_first_item_written_another_way_is_not_taken_for_guidance(self) -> None:
        facts = {"checked_ids": [], "retired_ids": []}
        head = "## 1. 리뷰 요청\n\n"
        second = "- [ ] R1 | 필수 | 둘째"
        for first in (
            "-  [x] R1 | 필수 | 첫째",
            " - [x] R1 | 필수 | 첫째",
            "-[x] R1 | 필수 | 첫째",
            "-\t[x] R1 | 필수 | 첫째",
            "* [x] R1 | 필수 | 첫째",
            "+ [x] R1 | 필수 | 첫째",
            "\u2022 [x] R1 | 필수 | 첫째",
            "1. [x] R1 | 필수 | 첫째",
            "1) [x] R1 | 필수 | 첫째",
            "[x] R1 | 필수 | 첫째",
            "  [X] R1 | 필수 | 첫째",
            "- R1 | 필수 | 첫째",
        ):
            found = FORMATS.check("pr_checklist", head + first + "\n" + second, facts)
            self.assertEqual([one.shown() for one in found], ["line 3 | unexpected_line"], first)
            alone = FORMATS.check("pr_checklist", head + first, facts)
            self.assertEqual([one.shown() for one in alone], ["line 3 | unexpected_line", "line 1 | unexpected_line"], first)
        # A bracket that goes on as a link opens a paragraph. The same letter with no link after it is a task box.
        for link in ("[X](https://x.com) 게시 절차를 확인한다.", "[x](https://x.com)", "  [ ](https://x.com) 빈 이름의 링크", "[](https://x.com)"):
            self.assertEqual(conditions("pr_checklist", head + link + "\n\n" + second, facts), [], link)
            self.assertEqual(conditions("review", review(later=link), REVIEW_FACTS), [], link)
        for box in ("[X] 게시 절차를 확인한다.", "[x]", "[ ] (https://x.com)", "[X] (https://x.com)", "[x][1] 참조 링크처럼 쓴 줄"):
            self.assertEqual(conditions("pr_checklist", head + box + "\n\n" + second, facts), ["unexpected_line"], box)
            self.assertEqual(conditions("review", review(later=box), REVIEW_FACTS), ["unexpected_line"], box)
        # A link does not make an item of a line that has a list marker: such a line is still read as an item.
        self.assertEqual(conditions("pr_checklist", head + "- [X](https://x.com) 게시 절차" + "\n" + second, facts), ["unexpected_line"])
        # What is not written as an item is still guidance, and so is what stands in a fence or a quote.
        for guidance in ("-- 아래 항목을 판정한다", "*중요*: 아래 항목을 판정한다", "1번부터 판정한다", "```md\n* [x] R1 | 필수 | 예시\n```", "> * [x] R1 | 필수 | 인용"):
            self.assertEqual(conditions("pr_checklist", head + guidance + "\n\n" + second, facts), [], guidance)

    def test_review_sections_are_exactly_the_defined_ones(self) -> None:
        self.assertEqual(conditions("review", review(), REVIEW_FACTS), [])
        self.assertEqual(conditions("review", "\n\n" + review(), REVIEW_FACTS), [])
        self.assertEqual(conditions("review", "먼저 한마디.\n\n" + review()), ["unexpected_line"])
        self.assertEqual([one.place for one in FORMATS.check("review", "먼저 한마디.\n\n" + review(), {})], ["line 1"])
        self.assertEqual(conditions("review", review(later="없다.\n\n## 6. 덧붙임\n\n더 적는다.")), ["unexpected_line"])
        self.assertEqual(conditions("review", review().replace("## 1. 판정", "## 2. 판정")), ["section_order"])
        self.assertEqual(conditions("review", review().replace("## 5. 다음", "## 6. 다음")), ["section_order"])
        self.assertEqual(conditions("review", review(scope="")), ["unexpected_line"])
        self.assertEqual(conditions("review", review(rows="")), ["unexpected_line"])
        self.assertEqual(conditions("review", "아무 절도 없는 글\n\n" + FOOTER), ["missing_section"])
        self.assertEqual(conditions("review", review(scope="```md\n## 4. 실행한 검사\n```\n> ## 9. 인용"), REVIEW_FACTS), [])

    def test_a_broken_order_is_reported_at_the_first_heading_out_of_place(self) -> None:
        def place_of(body: str, heading: str) -> str:
            return f"line {body.split(chr(10)).index(heading) + 1}"

        last = review().replace("## 5. 다음", "## 6. 다음")
        self.assertEqual([one.shown() for one in FORMATS.check("review", last, {})], [place_of(last, "## 6. 다음 PR로 미룰 항목") + " | section_order"])
        first = review().replace("## 1. 판정", "## 2. 판정")
        self.assertEqual([one.shown() for one in FORMATS.check("review", first, {})], ["line 1 | section_order"])
        middle = review().replace("## 3. 확인한 범위", "## 9. 확인한 범위")
        self.assertEqual([one.shown() for one in FORMATS.check("review", middle, {})], [place_of(middle, "## 9. 확인한 범위") + " | section_order"])
        swapped = review().replace("## 3. 확인한 범위", "## 0. 잠시").replace("## 4. 실행한 검사", "## 3. 확인한 범위").replace("## 0. 잠시", "## 4. 실행한 검사")
        self.assertEqual([one.shown() for one in FORMATS.check("review", swapped, {})], [place_of(swapped, "## 4. 실행한 검사") + " | section_order"])

    def test_review_lines_are_judged_one_by_one(self) -> None:
        self.assertEqual(conditions("review", review(decision="승인")), ["missing_commit"])
        self.assertEqual(conditions("review", review(decision=f"통과 | HEAD {HEAD_LINK}")), ["unexpected_line"])
        self.assertEqual(conditions("review", review(decision=f"```\n승인 | HEAD {HEAD_LINK}\n```")), ["unexpected_line"])
        self.assertEqual(conditions("review", review(rows="- R1 | 충족 | 맞다\n설명 한 줄")), ["unexpected_line"])
        self.assertEqual(conditions("review", review(rows="- R1 | 통과 | 맞다")), ["unexpected_line"])
        self.assertEqual(conditions("review", review(rows="- R1 | 충족")), ["missing_evidence"])
        self.assertEqual(conditions("review", review(rows="- 맞다")), ["missing_id"])
        fenced = review(rows="- R1 | 충족 | 맞다\n- R2 | 충족 | 맞다\n```md\n- R3 | 충족 | 예시\n```")
        self.assertEqual([one.shown() for one in FORMATS.check("review", fenced, {})], [f"line {n} | unexpected_line" for n in (9, 10, 11)])
        moved = "- R1 | 충족 | 맞다\n- R2 | 이관 | 따로 다룬다"
        later = f"- R2 | {ISSUE_LINK} | 범위를 따로 정한다"
        facts = {**REVIEW_FACTS, "issues": [101]}
        self.assertEqual(conditions("review", review(rows=moved, later=later + "\n\n그 밖의 후속 작업은 없다."), facts), [])
        self.assertEqual(conditions("review", review(rows=moved, later=later + "\n" + later)), ["duplicate_id"])
        self.assertEqual(conditions("review", review(rows=moved, later=(later + "\n" + later).replace("R2", "x"))), ["missing_id"])
        self.assertEqual(conditions("review", review(rows=moved, later=later.replace("범위를 따로 정한다", ""))), ["missing_evidence"])
        self.assertEqual(conditions("review", review(rows=moved, later=later.replace("R2", "R1"))), ["transfer_mismatch"])
        self.assertEqual(conditions("review", review(later=later)), ["transfer_mismatch"])
        self.assertEqual(conditions("review", review(rows=moved, later=later), REVIEW_FACTS), ["facts_missing"])
        self.assertEqual(conditions("review", review(rows=moved, later="```\n" + later + "\n```")), ["transfer_mismatch"])

    def test_a_list_line_of_the_last_section_is_a_transfer_or_nothing(self) -> None:
        later = f"R1 | {ISSUE_LINK} | 이관한다"
        for marker in ("* ", "+ ", "  - ", "\t- ", "1. ", "1) ", "\u2022 ", "-\t", "[ ] ", "* [ ] "):
            body = review(later=marker + later)
            found = FORMATS.check("review", body, {})
            at = body.split("\n").index(marker + later) + 1
            self.assertEqual([one.shown() for one in found], [f"line {at} | unexpected_line"], marker)
        mixed = review(later="다른 후속 작업은 없다.\n* 덧붙이는 목록")
        self.assertEqual(conditions("review", mixed), ["unexpected_line"])
        # A paragraph, a fence and a quote may still stand there.
        for other in ("다른 후속 작업을 문단으로 적는다.", "```md\n* " + later + "\n```", "> * " + later, "-- 구분선처럼 쓴 줄", "*강조*로 시작하는 문단"):
            self.assertEqual(conditions("review", review(later=other), REVIEW_FACTS), [], other)

    def test_review_verdict_event_and_head_must_agree(self) -> None:
        for verdict, event in (("승인", "APPROVE"), ("수정 후 승인", "REQUEST_CHANGES"), ("반려", "REQUEST_CHANGES"), ("의견", "COMMENT")):
            body = review(decision=f"{verdict} | HEAD {HEAD_LINK}")
            self.assertEqual(conditions("review", body, {**REVIEW_FACTS, "event": event}), [], verdict)
        blocked = {**REVIEW_FACTS, "event": "REQUEST_CHANGES", "blocking": True}
        self.assertEqual(conditions("review", review(decision=f"반려 | HEAD {HEAD_LINK}"), blocked), [])
        self.assertEqual(conditions("review", review(), {**REVIEW_FACTS, "reviewed_head": OLDER}), ["stale_head"])
        self.assertEqual(conditions("review", review(), {**REVIEW_FACTS, "head": OLDER}), ["stale_head"])
        self.assertEqual(conditions("review", review(), {**REVIEW_FACTS, "policies": {"R1": "필수"}}), ["id_set_mismatch"])
        moved = review(
            decision=f"의견 | HEAD {HEAD_LINK}",
            rows="- R1 | 충족 | 맞다\n- R2 | 이관 | 따로 다룬다",
            later=f"- R2 | {ISSUE_LINK} | 범위를 따로 정한다",
        )
        facts = {**REVIEW_FACTS, "event": "COMMENT", "issues": [101]}
        self.assertEqual(conditions("review", moved, facts), [])
        self.assertEqual(conditions("review", moved, {**facts, "policies": {"R1": "필수", "R2": "필수"}}), ["invalid_transfer"])
        self.assertEqual(conditions("review", moved, {**facts, "policies": {"R1": "필수"}}), ["id_set_mismatch"])
        unmet = review(rows="- R1 | 충족 | 맞다\n- R2 | 미확인 | 확인하지 못했다")
        self.assertEqual(conditions("review", unmet, REVIEW_FACTS), ["approval_blocked"])

    def test_whether_something_blocks_is_asked_only_for_an_approval(self) -> None:
        bare = {key: value for key, value in REVIEW_FACTS.items() if key != "blocking"}
        for verdict, event in (("수정 후 승인", "REQUEST_CHANGES"), ("반려", "REQUEST_CHANGES"), ("의견", "COMMENT")):
            body = review(decision=f"{verdict} | HEAD {HEAD_LINK}")
            self.assertEqual(conditions("review", body, {**bare, "event": event}), [], verdict)
            self.assertEqual(conditions("review", body, {**bare, "event": event, "blocking": "아니다"}), [], verdict)
        self.assertEqual(conditions("review", review(), bare), ["facts_missing"])
        self.assertEqual(conditions("review", review(), {**bare, "blocking": "아니다"}), ["facts_missing"])
        self.assertEqual(conditions("review", review(), {**bare, "blocking": True}), ["approval_blocked"])
        unmet = review(rows="- R1 | 충족 | 맞다\n- R2 | 미충족 | 다르다")
        self.assertEqual(conditions("review", unmet, bare), ["approval_blocked", "facts_missing"])

    def test_the_review_footer_stands_once_at_the_very_end(self) -> None:
        self.assertEqual(conditions("review", review(footer="<sub>작성: Codex · model: `미기록` · effort: `미기록`</sub>"), REVIEW_FACTS), [])
        self.assertEqual(conditions("review", review(footer="```\n" + FOOTER + "\n```")), ["invalid_footer"])
        self.assertEqual(conditions("review", review(footer=FOOTER + "\n\n덧붙임")), ["invalid_footer"])
        self.assertEqual(conditions("review", review(footer="<sub>model: some-model · effort: high</sub>")), ["invalid_footer"])
        self.assertEqual(conditions("review", review(footer="<sub>model: `` · effort: `high`</sub>")), ["invalid_footer"])
        for spoiled in (
            "<sub>model: ``` · effort: `high`</sub>",
            "<sub>model: `some-model` · effort: ```</sub>",
            "<sub>model: ` ` ` · effort: `high`</sub>",
            "<sub>작성: ` · model: `a` · effort: `b`</sub>",
            "<sub>작성: Codex · model: ``` · effort: `b`</sub>",
            "<sub>작성: Codex · model: `a` · effort: ```</sub>",
        ):
            self.assertEqual(conditions("review", review(footer=spoiled)), ["invalid_footer"], spoiled)
        self.assertEqual(conditions("review", review(footer="<sub>model: `a` · effort: `b` · extra</sub>")), ["invalid_footer"])
        self.assertEqual(conditions("review", review(scope="범위를 적는다.\n" + FOOTER)), ["invalid_footer"])

    def test_inline_lines_come_once_each_in_order(self) -> None:
        self.assertEqual(conditions("inline", INLINE, INLINE_FACTS), [])
        self.assertEqual(conditions("inline", INLINE.replace("\n", "\n\n"), INLINE_FACTS), [])
        self.assertEqual(conditions("inline", ""), ["unexpected_line"])
        self.assertEqual(conditions("inline", INLINE.replace("심각도 낮음", "심각도 보통")), ["unexpected_line"])
        self.assertEqual(conditions("inline", INLINE.replace("심각도 낮음", "중요도 낮음")), ["unexpected_line"])
        self.assertEqual(conditions("inline", INLINE.replace("수정 선택", "수정 권장")), ["missing_blocking"])
        self.assertEqual(conditions("inline", INLINE.replace("문제: 두 조건이 한 문장에 있다.\n", "")), ["unexpected_line"])
        self.assertEqual(conditions("inline", INLINE.replace("문제: 두 조건이 한 문장에 있다.", "문제:")), ["unexpected_line"])
        self.assertEqual(conditions("inline", INLINE.replace("근거: 한 문장에 조건 둘이 나온다.", "근거: ")), ["missing_evidence"])
        swapped = "심각도 낮음 | 머지 전 수정 선택\n근거: 조건 둘이 나온다.\n문제: 한 문장에 있다.\n제안: 나눈다."
        self.assertEqual(conditions("inline", swapped), ["unexpected_line"])
        self.assertEqual(conditions("inline", INLINE.replace("근거: ", "근거 ")), ["missing_evidence", "unexpected_line"])
        self.assertEqual(conditions("inline", INLINE.replace("문제: ", "문제 ")), ["unexpected_line"])
        self.assertEqual(conditions("inline", INLINE.replace("\n근거: 한 문장에 조건 둘이 나온다.", "")), ["missing_evidence"])
        self.assertEqual(conditions("inline", INLINE + "\n근거: 한 번 더 적는다."), ["unexpected_line"])
        self.assertEqual(conditions("inline", "심각도 낮음 | 머지 전 수정 선택"), ["missing_evidence", "unexpected_line"])
        self.assertEqual(conditions("inline", INLINE.split("\n", 1)[1]), ["unexpected_line"])
        self.assertEqual(conditions("inline", "근거: 한 문장에 조건 둘이 나온다."), ["unexpected_line"])
        self.assertEqual(conditions("inline", INLINE + "\n```\n코드\n```"), ["unexpected_line"])

    def test_one_code_block_may_follow_the_last_fixed_line(self) -> None:
        def places(body: str) -> list[str]:
            return [one.shown() for one in FORMATS.check("inline", body, {})]

        for block in ("```suggestion\n두 문장으로 나눈다.\n```", "~~~md\n근거: 예시다.\n\n<sub>예시</sub>\n~~~~", "````c++\n```\n코드\n```\n````"):
            self.assertEqual(conditions("inline", INLINE + "\n" + block, INLINE_FACTS), [], block)
            self.assertEqual(conditions("inline", INLINE + "\n" + block + "\n\n", INLINE_FACTS), [], block)
        self.assertEqual(conditions("inline", INLINE + "\n```md\n예시\n```", {**INLINE_FACTS, "head": OLDER}), ["stale_head"])
        self.assertEqual(places(INLINE + "\n```\n예시\n```"), ["line 5 | unexpected_line"])
        self.assertEqual(places(INLINE + "\n```two words\n예시\n```"), ["line 5 | unexpected_line"])
        self.assertEqual(places(INLINE + "\n```md\n \n\n```"), ["line 5 | unexpected_line"])
        self.assertEqual(places(INLINE + "\n```md\n예시\n```\n덧붙임"), ["line 8 | unexpected_line"])
        self.assertEqual(places(INLINE + "\n```md\n예시\n```\n```md\n예시\n```"), [f"line {n} | unexpected_line" for n in (8, 9, 10)])
        self.assertEqual(places(INLINE + "\n\n```md\n예시\n```"), [f"line {n} | unexpected_line" for n in (6, 7, 8)])
        self.assertEqual(places(INLINE + "\n```md\n예시"), [f"line {n} | unexpected_line" for n in (5, 6)])
        self.assertEqual(places(INLINE + "\n````md\n예시\n```"), [f"line {n} | unexpected_line" for n in (5, 6, 7)])
        self.assertEqual(places(INLINE + "\n```md\n예시\n~~~"), [f"line {n} | unexpected_line" for n in (5, 6, 7)])
        self.assertEqual(places(INLINE + "\n> ```md\n> 예시\n> ```"), [f"line {n} | unexpected_line" for n in (5, 6, 7)])
        early = INLINE.replace("\n제안:", "\n```md\n예시\n```\n제안:")
        self.assertEqual(places(early), [f"line {n} | unexpected_line" for n in (4, 5, 6)])
        self.assertEqual(places(INLINE.replace("제안: 두 문장으로 나눈다.", "제안:") + "\n```md\n예시\n```"), ["line 4 | unexpected_line"])
        self.assertEqual(places(INLINE.split("\n", 1)[1] + "\n```\n예시\n```"), ["body | unexpected_line", "line 4 | unexpected_line"])
        self.assertEqual(conditions("inline", "```md\n예시\n```"), ["missing_evidence", "unexpected_line"])

    def test_an_author_reply_names_what_was_done(self) -> None:
        facts = {**THREAD, "actor": CLAUDE, "role_actor": CLAUDE, "commits": [OLDER, HEAD], "issues": [101]}
        self.assertEqual(conditions("author_reply", f"반영 | {HEAD_LINK}\n근거: 나눠 적었다.", facts), [])
        self.assertEqual(conditions("author_reply", f"이관 | {ISSUE_LINK}\n근거: 따로 다룬다.", facts), [])
        self.assertEqual(conditions("author_reply", "보류 | 나중에 본다.\n근거: 아직 모른다."), ["unexpected_line"])
        self.assertEqual(conditions("author_reply", "반영\n근거: 나눠 적었다."), ["missing_commit"])
        self.assertEqual(conditions("author_reply", "이관\n근거: 따로 다룬다."), ["missing_issue"])
        self.assertEqual(conditions("author_reply", "미반영\n근거: 다음 문장에 있다."), ["unexpected_line"])
        self.assertEqual(conditions("author_reply", "반\n근거: 나눠 적었다."), ["unexpected_line"])
        self.assertEqual(conditions("author_reply", "> 반영 | 인용\n근거: 나눠 적었다."), ["unexpected_line"])
        self.assertEqual(conditions("author_reply", "근거: 나눠 적었다."), ["unexpected_line"])
        self.assertEqual(conditions("author_reply", "\n"), ["unexpected_line"])
        self.assertEqual(conditions("author_reply", f"반영 | `{HEAD[:7]}`\n근거: 나눠 적었다."), ["missing_commit"])
        self.assertEqual(conditions("author_reply", "이관 | #101\n근거: 따로 다룬다."), ["missing_issue"])
        self.assertEqual(conditions("author_reply", f"반영 | {HEAD_LINK}\n근거: 나눠 적었다.\n덧붙임"), ["unexpected_line"])
        self.assertEqual(conditions("author_reply", f"반영 | {HEAD_LINK}\n근거: 나눠 적었다.", {**facts, "thread_pr": 104}), ["wrong_thread"])
        self.assertEqual(conditions("author_reply", f"이관 | {ISSUE_LINK}\n근거: 따로 다룬다.", {**facts, "issues": [102]}), ["unknown_issue"])

    def test_a_reviewer_reply_names_the_head_it_looked_at(self) -> None:
        facts = {**THREAD, "actor": CODEX, "role_actor": CODEX, "head": HEAD, "reviewed_head": HEAD}
        solved = f"해결 | HEAD {HEAD_LINK}\n근거: 두 문장으로 나뉜 것을 확인했다."
        agreed = f"이관 동의 | HEAD {HEAD_LINK}\n후속 이슈: {ISSUE_LINK}\n근거: 따로 다룬다."
        self.assertEqual(conditions("reviewer_reply", solved, facts), [])
        self.assertEqual(conditions("reviewer_reply", "해결\n근거: 두 문장으로 나뉜 것을 확인했다."), ["missing_commit"])
        self.assertEqual(conditions("reviewer_reply", solved.replace("해결 |", "확인 |")), ["unexpected_line"])
        swapped = f"이관 동의 | HEAD {HEAD_LINK}\n근거: 따로 다룬다.\n후속 이슈: {ISSUE_LINK}"
        self.assertEqual(conditions("reviewer_reply", swapped), ["unexpected_line"])
        self.assertEqual(conditions("reviewer_reply", "근거: 두 문장으로 나뉜 것을 확인했다."), ["unexpected_line"])
        self.assertEqual(conditions("reviewer_reply", f"후속 이슈: {ISSUE_LINK}\n근거: 따로 다룬다."), ["unexpected_line"])
        for body in (f"후속 이슈: {ISSUE_LINK}\n근거: 따로 다룬다.", "근거: 두 문장으로 나뉜 것을 확인했다."):
            self.assertEqual([one.place for one in FORMATS.check("reviewer_reply", body, {})], ["body"])
        self.assertEqual(
            [one.shown() for one in FORMATS.check("reviewer_reply", "후속 이슈: #101\n근거: 따로 다룬다.", {})],
            ["body | unexpected_line", "line 1 | missing_issue"],
        )
        self.assertEqual(conditions("reviewer_reply", ""), ["unexpected_line"])
        self.assertEqual(conditions("reviewer_reply", solved.replace("\n근거", f"\n후속 이슈: {ISSUE_LINK}\n근거")), ["unexpected_line"])
        self.assertEqual(conditions("reviewer_reply", agreed.replace(ISSUE_LINK, "#101")), ["missing_issue"])
        self.assertEqual(conditions("reviewer_reply", agreed, {**facts, "proposed_issue": None, "issues": [101]}), ["issue_mismatch"])
        self.assertEqual(conditions("reviewer_reply", agreed, {**facts, "issues": [101]}), ["facts_missing"])
        self.assertEqual(conditions("reviewer_reply", solved, {**facts, "reviewed_head": OLDER}), ["stale_head"])
        self.assertEqual(conditions("reviewer_reply", solved, {**facts, "root_id": 6}), ["wrong_thread"])


class VersionsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "formats"
        shutil.copytree(FORMATS.root.parent, self.root)

    def change(self, name: str, edit: Any) -> None:
        path = self.root / name
        data = json.loads(path.read_text(encoding="utf-8"))
        edit(data)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def test_the_cases_of_every_version_give_what_they_name(self) -> None:
        self.assertEqual([one.version for one in LIBRARY.versions], list(range(1, len(LIBRARY.versions) + 1)))
        self.assertGreater(len(LIBRARY.versions), 1)
        for one in LIBRARY.versions:
            self.assertEqual(fmt.run_cases(one), [], one.version)
            cases = fmt.load_cases(one)
            self.assertEqual(sorted(cases), sorted(one.own))
            for kind, listed in cases.items():
                shown = {name for case in listed for name in case["expected"]}
                self.assertEqual(shown, set(one.conditions(kind)), (one.version, kind))
                self.assertTrue(any(not case["expected"] for case in listed), (one.version, kind))

    def test_a_kind_a_version_leaves_out_is_the_one_before_it(self) -> None:
        self.assertNotIn("pr_checklist", LATEST.own)
        self.assertIs(LATEST.kinds["pr_checklist"], FORMATS_OF_ONE.kinds["pr_checklist"])
        body = "- [ ] R1 | 필수 | 본문과 게시 순서가 일치한다\n- [x] R2 | 이관 가능 | 두 판이 같은 목록을 가리킨다"
        self.assertEqual(LIBRARY.version_of("pr_checklist", body), 1)
        self.assertEqual(LIBRARY.version_of("pr_checklist", body, new=True), 1)
        self.assertEqual(LIBRARY.without_marks(body), FORMATS.without_marks(body))
        self.assertEqual(LIBRARY.conditions("pr_checklist"), FORMATS.conditions("pr_checklist"))
        self.assertEqual(set(LIBRARY.conditions("review")), set(LATEST.conditions("review")))
        with self.assertRaises(fmt.FormatError):
            LIBRARY.check("issue", body, {})

    def test_every_text_is_read_by_the_one_version_it_follows(self) -> None:
        for kind in sorted(LATEST.own):
            for one in LIBRARY.versions:
                if kind not in one.own:
                    continue
                for case in fmt.load_cases(one)[kind]:
                    if case["expected"]:
                        continue
                    with self.subTest(kind=kind, version=one.version, case=case["name"]):
                        self.assertEqual(LIBRARY.version_of(kind, case["body"]), one.version)
                        self.assertEqual(LIBRARY.check(kind, case["body"], case["facts"]), [])
                        others = [other for other in LIBRARY.versions if other is not one and kind in other.own]
                        self.assertTrue(all(other.read_body(kind, case["body"])[0] for other in others))

    def test_what_is_about_to_be_written_is_held_to_the_latest_version(self) -> None:
        self.assertEqual(LIBRARY.check("inline", INLINE, INLINE_FACTS), [])
        self.assertTrue(LIBRARY.check("inline", INLINE, INLINE_FACTS, new=True))
        self.assertEqual(LIBRARY.check("inline", INLINE_2, INLINE_FACTS, new=True), [])
        self.assertEqual(LIBRARY.check("review", review(), REVIEW_FACTS), [])
        self.assertTrue(LIBRARY.check("review", review(), REVIEW_FACTS_2, new=True))
        self.assertEqual(LIBRARY.check("review", review_2(), REVIEW_FACTS_2, new=True), [])

    def test_a_text_no_version_fits_is_told_by_the_version_with_the_fewest_places(self) -> None:
        broken = INLINE_2.replace("- 근거: 한 문장에 조건 둘이 나온다.", "- 근거:")
        self.assertEqual(LIBRARY.version_of("inline", broken), LATEST.version)
        self.assertEqual([one.shown() for one in LIBRARY.check("inline", broken, INLINE_FACTS)], ["line 4 | missing_evidence"])
        older = INLINE.replace("근거: 한 문장에 조건 둘이 나온다.", "근거:")
        self.assertEqual(LIBRARY.version_of("inline", older), 1)
        self.assertEqual([one.shown() for one in LIBRARY.check("inline", older, INLINE_FACTS)], ["line 3 | missing_evidence"])
        # As many places in both: the latest one speaks.
        self.assertEqual(LIBRARY.version_of("inline", "무슨 글"), LATEST.version)

    def test_a_text_that_follows_two_versions_is_not_read(self) -> None:
        for name in ("inline.json", "cases/inline.json"):
            shutil.copy(self.root / "v1" / name, self.root / "v2" / name)
        self.change("v2/inline.json", lambda d: d.update(version=2))
        self.change("v2/cases/inline.json", lambda d: d.update(version=2) if isinstance(d, dict) else None)
        library = fmt.Library.load(self.root)
        with self.assertRaises(fmt.FormatError):
            library.check("inline", INLINE, INLINE_FACTS)
        with self.assertRaises(fmt.FormatError):
            library.version_of("inline", INLINE)
        # Held to the latest alone, it is read again.
        self.assertEqual(library.check("inline", INLINE, INLINE_FACTS, new=True), [])

    def test_the_versions_are_numbered_without_a_gap_and_share_what_a_text_is_signed_with(self) -> None:
        self.assertEqual(fmt.run_cases(fmt.Library.load(self.root).latest), [])
        shutil.copytree(self.root / "v2", self.root / "v4")
        with self.assertRaises(fmt.FormatError):
            fmt.Library.load(self.root)
        shutil.rmtree(self.root / "v4")
        for key in ("footer", "commit", "issue", "repo", "id"):
            shutil.rmtree(self.root)
            shutil.copytree(FORMATS.root.parent, self.root)
            self.change("v2/common.json", lambda d: d.update({key: d[key] + "x"}))
            with self.assertRaises(fmt.FormatError, msg=key):
                fmt.Library.load(self.root)
        # A named value means the same in every version: a caller asks for it without knowing the version.
        shutil.rmtree(self.root)
        shutil.copytree(FORMATS.root.parent, self.root)
        self.change("v2/review.json", lambda d: d.update(satisfied_result="이관"))
        with self.assertRaises(fmt.FormatError):
            fmt.Library.load(self.root)
        shutil.rmtree(self.root / "v1")
        with self.assertRaises(fmt.FormatError):
            fmt.Library.load(self.root)

    def test_what_a_version_forbids_is_refused_when_the_checker_cannot_use_it(self) -> None:
        wrong: list[Any] = [None, {}, [], "a", {"elsewhere": ["a"]}, {"anywhere": []}, {"anywhere": [""]}, {"anywhere": "a"}, {"anywhere": [1]}, {"anywhere": ["("]}, {"opening": ["("]}]
        # A count of repeats past what the engine holds is no pattern error to it, and is refused all the same.
        wrong.append({"anywhere": ["a{4294967296}"]})
        if sys.version_info >= (3, 11):
            # A flag for the whole pattern is fine alone and is refused where the checker puts the pattern.
            wrong.append({"opening": ["(?i)abc"]})
        for value in wrong:
            shutil.rmtree(self.root)
            shutil.copytree(FORMATS.root.parent, self.root)
            self.change("v2/common.json", lambda d: d.update(forbidden=value))
            with self.assertRaises(fmt.FormatError, msg=repr(value)):
                fmt.Library.load(self.root)
        # A version that names nothing of the kind is read as before.
        shutil.rmtree(self.root)
        shutil.copytree(FORMATS.root.parent, self.root)
        self.change("v2/common.json", lambda d: d.pop("forbidden"))
        self.assertEqual(fmt.Library.load(self.root).check("inline", INLINE_2.replace("두 조건이 한", "두 조건이 <b> 한"), INLINE_FACTS, new=True), [])

    def test_a_version_cannot_be_loaded_without_the_ones_before_it(self) -> None:
        with self.assertRaises(fmt.FormatError):
            fmt.Formats.load(self.root / "v2")
        self.assertEqual(fmt.Formats.load(self.root / "v2", fmt.Formats.load(self.root / "v1")).version, 2)


class SecondVersionTest(unittest.TestCase):
    def test_the_first_line_stands_alone_and_the_rest_is_a_list(self) -> None:
        self.assertEqual(latest("inline", INLINE_2, INLINE_FACTS), [])
        self.assertEqual(latest("inline", INLINE_2.replace("\n\n", "\n", 1), INLINE_FACTS, body_only=True), ["unexpected_line"])
        self.assertEqual(latest("inline", INLINE_2.replace("- 문제:", "문제:"), body_only=True), ["unexpected_line"])
        swapped = INLINE_2.replace("머지 전 수정 선택 | 심각도 낮음", "심각도 낮음 | 머지 전 수정 선택")
        self.assertTrue(latest("inline", swapped, body_only=True))

    def test_evidence_may_be_a_list_below_its_line(self) -> None:
        listed = INLINE_2.replace("- 근거: 한 문장에 조건 둘이 나온다.", "- 근거:\n  - 한 문장에 조건 둘이 나온다.\n  - 다음 문장이 앞의 조건만 받는다.")
        self.assertEqual(latest("inline", listed, INLINE_FACTS), [])
        both = INLINE_2.replace("- 근거: 한 문장에 조건 둘이 나온다.", "- 근거: 한 문장에 조건 둘이 나온다.\n  - 다음 문장이 앞의 조건만 받는다.")
        self.assertEqual(latest("inline", both, INLINE_FACTS), [])
        # An item with nothing in it is no evidence, alone or among others.
        self.assertEqual(latest("inline", INLINE_2.replace("- 근거: 한 문장에 조건 둘이 나온다.", "- 근거:\n  - "), body_only=True), ["missing_evidence"])
        self.assertEqual(latest("inline", listed.replace("  - 다음 문장이 앞의 조건만 받는다.", "  - "), body_only=True), ["missing_evidence"])
        # Only evidence is listed below its line.
        under_problem = INLINE_2.replace("- 문제: 두 조건이 한 문장에 있다.", "- 문제: 두 조건이 한 문장에 있다.\n  - 덧붙임")
        self.assertEqual(latest("inline", under_problem, body_only=True), ["unexpected_line"])

    def test_a_code_block_may_still_follow_the_proposal(self) -> None:
        for gap in ("\n", "\n\n"):
            self.assertEqual(latest("inline", INLINE_2 + gap + "```suggestion\n두 문장으로 나눈 글\n```", INLINE_FACTS), [], repr(gap))
        # One blank line before the block, no more. The first version takes none.
        self.assertEqual(latest("inline", INLINE_2 + "\n\n\n```suggestion\n글\n```", body_only=True), ["unexpected_line"])
        self.assertEqual(conditions("inline", INLINE + "\n\n```suggestion\n글\n```", body_only=True), ["unexpected_line"])
        self.assertEqual(latest("inline", INLINE_2 + "\n\n```suggestion\n \n```", body_only=True), ["unexpected_line"])
        self.assertEqual(latest("inline", INLINE_2.replace("- 제안: 두 문장으로 나눈다.", "```suggestion\n글\n```"), body_only=True), ["unexpected_line"])

    def test_replies_keep_their_first_line_and_list_the_rest(self) -> None:
        author = f"반영 | {HEAD_LINK}\n\n- 근거: 두 문장으로 나눴다."
        facts = {**THREAD, "actor": CLAUDE, "role_actor": CLAUDE, "commits": [OLDER, HEAD]}
        self.assertEqual(latest("author_reply", author, facts), [])
        self.assertIn("unexpected_line", latest("author_reply", author.replace("\n\n", "\n"), body_only=True))
        self.assertIn("unexpected_line", latest("author_reply", author.replace("- 근거:", "근거:"), body_only=True))
        self.assertEqual(LIBRARY.version_of("author_reply", author), LATEST.version)
        self.assertEqual(LIBRARY.version_of("author_reply", author.replace("\n\n- 근거:", "\n근거:")), 1)
        reviewer = f"이관 동의 | HEAD {HEAD_LINK}\n\n- 후속 이슈: {ISSUE_LINK}\n- 근거: 범위를 별도 작업에서 정한다."
        facts = {**THREAD, "actor": CODEX, "role_actor": CODEX, "head": HEAD, "reviewed_head": HEAD, "proposed_issue": 101, "issues": [101]}
        self.assertEqual(latest("reviewer_reply", reviewer, facts), [])
        self.assertTrue(latest("reviewer_reply", reviewer.replace(f"- 후속 이슈: {ISSUE_LINK}\n", ""), body_only=True))
        settled = f"해결 | HEAD {HEAD_LINK}\n\n- 근거:\n  - 두 문장으로 나뉘었다.\n  - 테스트가 그 경우를 다룬다."
        self.assertEqual(latest("reviewer_reply", settled, body_only=True), [])

    def test_the_first_section_counts_what_the_second_one_lists(self) -> None:
        self.assertEqual(latest("review", review_2(), REVIEW_FACTS_2), [])
        self.assertEqual(latest("review", review_2(counts=""), body_only=True), ["missing_count"])
        self.assertEqual(latest("review", review_2(comments=""), body_only=True), ["missing_count"])
        swapped = review_2(counts="이번 리뷰에서 머지 전 수정이 필요한 인라인 의견은 0건이에요.", comments="검토 항목 2개 중 미충족 0개, 미확인 0개, 이관 0개예요.")
        self.assertIn("missing_count", latest("review", swapped, body_only=True))
        for wrong in ("검토 항목 3개 중 미충족 0개, 미확인 0개, 이관 0개예요.", "검토 항목 2개 중 미충족 1개, 미확인 0개, 이관 0개예요."):
            self.assertEqual(latest("review", review_2(counts=wrong), body_only=True), ["count_mismatch"], wrong)
        self.assertEqual(latest("review", review_2(folded="<details>\n<summary>충족 3개</summary>\n\n- R1 | 충족 | 본문과 게시 순서가 일치했다\n- R2 | 충족 | 두 판이 같은 목록을 가리킨다\n\n</details>"), body_only=True), ["count_mismatch"])
        # A count is written the one way: no sign, no leading zero.
        self.assertTrue(latest("review", review_2(counts="검토 항목 02개 중 미충족 0개, 미확인 0개, 이관 0개예요."), body_only=True))

    def test_only_what_was_met_is_folded_and_the_rest_comes_first_in_order(self) -> None:
        unmet = "- R1 | 미충족 | 게시 순서가 다르다"
        folded = "<details>\n<summary>충족 1개</summary>\n\n- R2 | 충족 | 두 판이 같은 목록을 가리킨다\n\n</details>"
        counts = "검토 항목 2개 중 미충족 1개, 미확인 0개, 이관 0개예요."
        facts = {**REVIEW_FACTS_2, "event": "REQUEST_CHANGES", "blocking": True}
        body = review_2(decision=f"수정 후 승인 | HEAD {HEAD_LINK}", counts=counts, open=unmet, folded=folded)
        self.assertEqual(latest("review", body, facts), [])
        # Folded although it was not met, or met and left outside the fold.
        inside = "<details>\n<summary>충족 1개</summary>\n\n- R1 | 미충족 | 게시 순서가 다르다\n- R2 | 충족 | 두 판이 같은 목록을 가리킨다\n\n</details>"
        self.assertIn("row_order", latest("review", review_2(decision=f"수정 후 승인 | HEAD {HEAD_LINK}", counts=counts, folded=inside), body_only=True))
        outside = review_2(open="- R1 | 충족 | 본문과 게시 순서가 일치했다", folded=folded)
        self.assertIn("row_order", latest("review", outside, body_only=True))
        # The fold closes the section, once, and is not nested.
        after = review_2(decision=f"수정 후 승인 | HEAD {HEAD_LINK}", counts=counts, open=folded, folded=unmet)
        self.assertTrue(latest("review", after, body_only=True))
        nested = folded.replace("<details>", "<details>\n<details>").replace("</details>", "</details>\n</details>")
        self.assertIn("unexpected_line", latest("review", review_2(decision=f"수정 후 승인 | HEAD {HEAD_LINK}", counts=counts, open=unmet, folded=nested), body_only=True))
        unclosed = folded.replace("\n\n</details>", "")
        self.assertIn("unexpected_line", latest("review", review_2(decision=f"수정 후 승인 | HEAD {HEAD_LINK}", counts=counts, open=unmet, folded=unclosed), body_only=True))
        twice = review_2(folded="<details>\n<summary>충족 2개</summary>\n\n- R1 | 충족 | 본문과 게시 순서가 일치했다\n- R1 | 충족 | 두 판이 같은 목록을 가리킨다\n\n</details>")
        self.assertIn("duplicate_id", latest("review", twice, body_only=True))
        # Not met, then not known, then handed over.
        mixed = "- R2 | 미확인 | 링크 대조가 남았다\n- R1 | 미충족 | 게시 순서가 다르다"
        wrong = review_2(decision=f"수정 후 승인 | HEAD {HEAD_LINK}", counts="검토 항목 2개 중 미충족 1개, 미확인 1개, 이관 0개예요.", open=mixed, folded="")
        self.assertEqual(latest("review", wrong, body_only=True), ["row_order"])
        right = wrong.replace(mixed, "- R1 | 미충족 | 게시 순서가 다르다\n- R2 | 미확인 | 링크 대조가 남았다")
        self.assertEqual(latest("review", right, facts), [])

    def test_the_block_of_the_rows_is_the_only_fold_of_the_text(self) -> None:
        row = "- R1 | 충족 | 본문과 게시 순서가 일치했다"
        said = lambda text: latest("review", review_2().replace(row, text), REVIEW_FACTS_2)
        self.assertEqual(said(row), [])
        # A block written into what a row says, a tag that closes the fold early, and one with a case and an attribute of its own.
        self.assertEqual(said("- R1 | 충족 | <details><summary>근거</summary>확인했다</details>"), ["unexpected_line"])
        self.assertEqual(said(row + "</details>"), ["unexpected_line"])
        self.assertEqual(said("- R1 | 충족 | <DETAILS open>확인했다"), ["unexpected_line"])
        self.assertEqual(said("- R1 | 충족 | <summary>확인했다"), ["unexpected_line"])
        # In a code span as well. What a renderer makes of the backticks depends on all that comes before them:
        # one that is escaped opens no span, and neither does one that closes a span left open on an earlier line.
        self.assertEqual(said("- R1 | 충족 | 요약에 `<details>` 블록이 하나뿐이다"), ["unexpected_line"])
        self.assertEqual(said("- R1 | 충족 | 태그 \\`<details><summary>근거</summary>확인했다</details>\\`"), ["unexpected_line"])
        self.assertEqual(said("- R1 | 충족 | 요약에 `<details> 블록이 하나뿐이다"), ["unexpected_line"])
        # A tag that is only spoken of is named without its brackets. Another tag is none of the fold's.
        self.assertEqual(said("- R1 | 충족 | 요약에 `details` 블록과 `summary` 제목이 하나씩 있다"), [])
        # Another tag folds nothing, and is kept out all the same: see the test of markup below.
        self.assertEqual(said("- R1 | 충족 | `<sub>`와 <sub>는 접는 태그가 아니다"), ["unexpected_line"])
        # Outside the rows as well: a fold opened in another section would hide what comes after it.
        elsewhere = lambda old, text: latest("review", review_2().replace(old, text), REVIEW_FACTS_2)
        self.assertEqual(elsewhere("회의록과 두 README를 대조했다.", "<details>회의록과 두 README를 대조했다."), ["unexpected_line"])
        self.assertEqual(elsewhere("회의록과 두 README를 대조했다.", "회의록의 `<details>` 블록을 대조했다."), ["unexpected_line"])
        # A quote and a code fence do not keep a tag from folding: inside a block of HTML a fence is none.
        self.assertEqual(elsewhere("회의록과 두 README를 대조했다.", "> <details>\n> 회의록과 두 README를 대조했다."), ["unexpected_line"])
        self.assertEqual(elsewhere("회의록과 두 README를 대조했다.", "회의록과 두 README를 대조했다.\n\n```text\n<details>\n```"), ["unexpected_line"])
        self.assertEqual(elsewhere("회의록과 두 README를 대조했다.", "회의록과 두 README를 대조했다.\n\n```text\ndetails\n```"), [])
        self.assertEqual(elsewhere("없다.", "없다.</details>"), ["unexpected_line"])
        asked = review_2(decision=f"수정 후 승인 | HEAD {HEAD_LINK}", requests="- 근거를 <details>에 넣지 말고 본문에 적어 주세요.")
        self.assertEqual(latest("review", asked, {**REVIEW_FACTS_2, "event": "REQUEST_CHANGES", "blocking": True}), ["unexpected_line"])
        # The first version folds nothing and reads such a row as it did.
        rows = "- R1 | 충족 | <details> 블록이 하나뿐이다\n- R2 | 충족 | 두 판이 같은 목록을 가리킨다"
        self.assertEqual(conditions("review", review(rows=rows), REVIEW_FACTS), [])

    def test_no_markup_of_html_stands_in_a_summary_outside_the_lines_the_format_writes(self) -> None:
        scope = "회의록과 두 README를 대조했다."
        elsewhere = lambda text: latest("review", review_2().replace(scope, text), REVIEW_FACTS_2)
        # A comment that is never closed hides all that follows it, and one that is closed hides what it holds.
        # A code span, a quote and a code fence keep none of it from being read as markup.
        hiding = (
            "<!-- 회의록과 두 README를 대조했다.",
            "<!-- 숨긴 근거 --> 회의록을 대조했다.",
            "회의록의 `<!-- 주석 -->`을 대조했다.",
            "회의록을 <sub>작게</sub> 대조했다.",
            "<video>",
            "회의록을 대조했다.</p>",
            "<?php",
            "<!DOCTYPE html>",
            "> <!-- 인용문 안\n> 회의록을 대조했다.",
            "회의록을 대조했다.\n\n```text\n<!-- 코드 블록 안\n```",
            # An address in angle brackets is written as a link with a name.
            "회의록을 대조했다. <https://example.com>",
            # A tag the renderer would not read is still held by the check of the fold.
            "< details>회의록을 대조했다.",
        )
        for text in hiding:
            self.assertEqual(elsewhere(text), ["unexpected_line"], text)
        # A bracket that no letter, slash, mark of exclamation or question follows opens no tag.
        for text in ("값이 a < b인지 대조했다.", "3 <= 4와 `a < b`를 대조했다."):
            self.assertEqual(elsewhere(text), [], text)
        # In every section: what is asked for, a row that is shown, a row that is folded and what is left for later.
        held = {**REVIEW_FACTS_2, "event": "REQUEST_CHANGES", "blocking": True}
        asked = review_2(decision=f"수정 후 승인 | HEAD {HEAD_LINK}", requests="- 근거를 <!-- 주석에 넣지 말고 본문에 적어 주세요.")
        self.assertEqual(latest("review", asked, held), ["unexpected_line"])
        row = "- R1 | 충족 | 본문과 게시 순서가 일치했다"
        for text in ("- R1 | 충족 | <sub>작게 쓴 근거</sub>", "- R1 | 충족 | 근거 <!-- 숨김"):
            self.assertEqual(latest("review", review_2().replace(row, text), REVIEW_FACTS_2), ["unexpected_line"], text)
        folded = "<details>\n<summary>충족 1개</summary>\n\n- R2 | 충족 | 두 판이 같은 목록을 가리킨다\n\n</details>"
        shown = review_2(
            decision=f"수정 후 승인 | HEAD {HEAD_LINK}",
            counts="검토 항목 2개 중 미충족 1개, 미확인 0개, 이관 0개예요.",
            open="- R1 | 미충족 | 게시 순서가 <b>다르다</b>",
            folded=folded,
        )
        self.assertEqual(latest("review", shown, held), ["unexpected_line"])
        self.assertEqual(latest("review", review_2(later="없다. <!-- 숨김"), REVIEW_FACTS_2), ["unexpected_line"])
        # The three lines of the fold are the format's own and stay.
        self.assertEqual(latest("review", review_2(), REVIEW_FACTS_2), [])
        # The first version reads such a text as it did.
        self.assertEqual(conditions("review", review(scope="<!-- 회의록과 두 README를 대조했다."), REVIEW_FACTS), [])

    def test_a_footer_holds_no_markup_but_the_tag_around_it(self) -> None:
        body = review_2()
        self.assertEqual(latest("review", body, REVIEW_FACTS_2), [])
        for old, new in (("`some-model`", "`<details>`"), ("`high`", "`<!--`"), ("`some-model`", "`a<b`")):
            self.assertEqual(latest("review", body.replace(old, new), REVIEW_FACTS_2), ["invalid_footer"], new)
        self.assertEqual(latest("review", body.replace("`some-model`", "`a < b`"), REVIEW_FACTS_2), [])
        # One agent's text sent for it by the other names who wrote it, and that name is read the same way.
        sent = FOOTER.replace("<sub>", "<sub>작성: Codex · ")
        self.assertEqual(latest("review", body.replace(FOOTER, sent), REVIEW_FACTS_2), [])
        for name in ("<details>", "<!--", "a<b"):
            self.assertEqual(latest("review", body.replace(FOOTER, sent.replace("Codex", name)), REVIEW_FACTS_2), ["invalid_footer"], name)

    def test_a_link_definition_and_a_link_with_no_name_are_kept_out_of_every_kind(self) -> None:
        scope = "회의록과 두 README를 대조했다."
        elsewhere = lambda text: latest("review", review_2().replace(scope, text), REVIEW_FACTS_2)
        # A definition shows nothing of itself, so a paragraph or an item made of one is empty on the page.
        # It is read once the marks of lists and quotes before it are taken off, however they are stacked.
        definitions = (
            "[메모]: README.md",
            "[메모]:\nREADME.md",
            "> 1. [메모]: README.md",
            "- > - [메모]: README.md",
            "[메모\n둘째 줄]: README.md",
            "회의록을 대조했다.\n[메모]: README.md",
            "[메모]: 설명 문장",
        )
        for text in definitions:
            self.assertEqual(elsewhere(text), ["unexpected_line"], text)
        self.assertEqual(latest("review", review_2(later="[메모]: README.md"), REVIEW_FACTS_2), ["unexpected_line"])
        held = {**REVIEW_FACTS_2, "event": "REQUEST_CHANGES", "blocking": True}
        for asked in ("- [메모]: README.md", "- 머지 전에 [](README.md)를 고쳐 주세요."):
            body = review_2(decision=f"수정 후 승인 | HEAD {HEAD_LINK}", requests=asked)
            self.assertEqual(latest("review", body, held), ["unexpected_line"], asked)
        # A link keeps its name on one line and its address in the parentheses after it.
        for text in ("[메모](README.md)", "[메모](README.md)를 대조했다.", "[ 메모 ](README.md)", "[메모] 를 대조했다.", "회의록 [메모]: README.md", "![그림](test.png)"):
            self.assertEqual(elsewhere(text), [], text)
        # A link or a picture with no name, or with blanks for one, wherever on the line it stands.
        for text in ("[](README.md)", "회의록의 [ ](README.md)를 대조했다.", "![](test.png)", "회의록의 ![ ](test.png)를 대조했다."):
            self.assertEqual(elsewhere(text), ["unexpected_line"], text)
        row = "- R1 | 충족 | 본문과 게시 순서가 일치했다"
        for text in ("- R1 | 충족 | [](README.md)", "- R1 | 충족 | ![ ](test.png)"):
            self.assertEqual(latest("review", review_2().replace(row, text), REVIEW_FACTS_2), ["unexpected_line"], text)
        # The first version reads both as it did.
        for text in ("[메모]: README.md", "[](https://x.com)", "![ ](test.png)"):
            self.assertEqual(conditions("review", review(later=text), REVIEW_FACTS), [], text)

    def test_a_name_that_breaks_off_at_the_end_of_a_line_is_kept_out(self) -> None:
        scope = "회의록과 두 README를 대조했다."
        elsewhere = lambda text: latest("review", review_2().replace(scope, text), REVIEW_FACTS_2)
        # A name may go on in the next line. One backslash left at the end of the first closes nothing.
        for text in ("[메모\\\n근거]: README.md", "> 1. [메모\\\n>    근거]: README.md", "- > - [메모\\\n      근거]: README.md"):
            self.assertEqual(elsewhere(text), ["unexpected_line"], text)
        # A name of nothing but the break of a line shows as little as an empty one.
        for text in ("문장 [\n ](README.md) 끝", "문장 ![\n](test.png) 끝", "문장 [\\\n](README.md) 끝", "> 문장 [\n> ](README.md) 끝"):
            self.assertEqual(elsewhere(text), ["unexpected_line"], text)
        for text in ("배열 a[0]을 읽었다.", "a[i] < b[j]", "[메모](README.md)를 대조했다."):
            self.assertEqual(elsewhere(text), [], text)

    def test_a_block_that_a_line_leaves_is_not_left_out_as_the_code_of_a_proposal(self) -> None:
        # Inside the item of the proposal, a line that is not indented as far as the item ends the block on the page.
        left = "\n\n  ```text\n  first\n[메모]: README.md\n  ```"
        self.assertEqual(latest("inline", INLINE_2 + left, INLINE_FACTS), ["unexpected_line"])
        self.assertEqual(latest("inline", INLINE_2 + left.replace("[메모]: README.md", "List<T>"), INLINE_FACTS), ["unexpected_line"])
        # A block that stays in the item, or that opens outside it, is code to its closing fence.
        whole = (
            "\n\n  ```html\n  <details>\n  [메모]: README.md\n  ```",
            "\n\n  ```html\n  <details>\n\n    <!-- 주석\n  ```",
            "\n\n```html\n<details>\n  <!-- 주석\n[메모]: README.md\n```",
            "\n\n ```html\n<details>\n[메모]: README.md\n ```",
        )
        for block in whole:
            self.assertEqual(latest("inline", INLINE_2 + block, INLINE_FACTS), [], block)

    def test_a_block_inside_the_item_of_a_proposal_ends_where_a_page_ends_it(self) -> None:
        # Inside the item a fence is indented from where the item's text begins: two to five columns from the margin close the block.
        for closing in ("    ```", "     ```", "\t```"):
            after = f"\n\n  ```text\n  first\n{closing}\n  [메모]: README.md\n  ```"
            self.assertEqual(latest("inline", INLINE_2 + after, INLINE_FACTS), ["unexpected_line"], closing)
            self.assertEqual(latest("inline", INLINE_2 + f"\n\n  ```text\n  [메모]: README.md\n{closing}", INLINE_FACTS), [], closing)
        # Six columns are four past the item: the line is code, and the block runs on to the fence after it.
        self.assertEqual(latest("inline", INLINE_2 + "\n\n  ```text\n  first\n      ```\n  [메모]: README.md\n  ```", INLINE_FACTS), [])
        # A block that opens at the margin is closed from the margin, as before.
        self.assertEqual(latest("inline", INLINE_2 + "\n\n```text\nfirst\n    ```\n[메모]: README.md\n```", INLINE_FACTS), [])
        # A line that holds a blank character other than a space or a tab is a line of text to the page, and ends the item like one.
        for blank in ("\u3000", "\u00a0", "\x0c"):
            left = f"\n\n  ```text\n  first\n{blank}\n\n  [메모]: README.md\n  ```"
            self.assertEqual(latest("inline", INLINE_2 + left, INLINE_FACTS), ["unexpected_line"], repr(blank))
        # Spaces and tabs alone are a blank line, and a character indented as far as the item is code.
        for blank in ("", " ", "\t", "  \u3000"):
            stays = f"\n\n  ```text\n  first\n{blank}\n\n  [메모]: README.md\n  ```"
            self.assertEqual(latest("inline", INLINE_2 + stays, INLINE_FACTS), [], repr(blank))

    def test_a_line_that_a_page_ends_at_a_carriage_return_is_refused(self) -> None:
        # A carriage return that no newline follows ends a line on the page: what comes after it is a line the checker did not read.
        hidden = "\r\r[메모]: README.md"
        author = f"반영 | {HEAD_LINK}\n\n- 근거: 나눠 적었다."
        settled = f"해결 | HEAD {HEAD_LINK}\n\n- 근거: 고친 줄을 확인했다."
        texts = (
            ("inline", INLINE_2, "나온다."),
            ("review", review_2(), "대조했다."),
            ("author_reply", author, "적었다."),
            ("reviewer_reply", settled, "확인했다."),
        )
        for kind, body, end in texts:
            self.assertEqual(latest(kind, body, body_only=True), [], kind)
            self.assertEqual(latest(kind, body.replace(end, end + hidden), body_only=True), ["unexpected_line"], kind)
            # A text whose lines all end with both characters is read as it was.
            self.assertEqual(latest(kind, body.replace("\n", "\r\n"), body_only=True), [], kind)
            # On a blank line at the end as well, which is left out before the text is read.
            self.assertEqual(latest(kind, body + "\n\r", body_only=True), ["unexpected_line"], kind)
        # And on one before the footer: the line is blank to the checker, and the footer after it is still the last line.
        for blank in ("\r \n", "\r\r\n"):
            self.assertEqual(latest("review", review_2().replace(FOOTER, blank + FOOTER), REVIEW_FACTS_2), ["unexpected_line"], repr(blank))
        # It is refused in the code of a proposal too, where it may close the block before the fence the checker reads.
        self.assertEqual(latest("inline", INLINE_2 + "\n\n```text\nfirst\r```\r[메모]: README.md\n```", INLINE_FACTS), ["unexpected_line"])
        # In a value of the footer it is the footer that is refused.
        self.assertEqual(latest("review", review_2().replace("`some-model`", "`a\r\r[메모]: README.md\r\rb`"), REVIEW_FACTS_2), ["invalid_footer"])
        # The version before reads such a line as it did.
        one = INLINE.replace("나온다.", "나온다." + hidden)
        self.assertEqual(sorted({finding.condition for finding in FORMATS_OF_ONE.check("inline", one, INLINE_FACTS)}), [])

    def test_a_comment_and_the_replies_hold_no_markup_outside_the_block_of_a_proposal(self) -> None:
        self.assertEqual(latest("inline", INLINE_2, INLINE_FACTS), [])
        evidence = "- 근거: 한 문장에 조건 둘이 나온다."
        spoiled = (
            INLINE_2.replace("두 조건이 한", "두 조건이 <video> 한"),
            INLINE_2.replace("- 문제: 두", "- 문제: <!-- 두"),
            INLINE_2.replace("두 조건이 한", "두 조건이 `<b>` 한"),
            INLINE_2.replace("두 조건이 한", "두 조건이 [](a.md) 한"),
            INLINE_2.replace(evidence, "- 근거:\n  - 한 문장에 조건 둘이 나온다.\n  - <!-- 숨긴 근거"),
            INLINE_2.replace(evidence, "- 근거:\n  - 한 문장에 조건 둘이 나온다.\n  - [메모]: README.md"),
            # The sentence of the proposal is read like any other line.
            INLINE_2.replace("두 문장으로 나눈다.", "<sub>두 문장</sub>으로 나눈다."),
        )
        for body in spoiled:
            self.assertEqual(latest("inline", body, INLINE_FACTS), ["unexpected_line"], body)
        self.assertEqual(latest("inline", INLINE_2.replace("두 조건이 한", "a < b 조건이 한"), INLINE_FACTS), [])
        # The one block after the proposal is code that is shown as it is written: nothing in it is read.
        block = "\n\n```html\n<details>\n<!-- 주석\n[메모]: README.md\n[](README.md)\n```"
        self.assertEqual(latest("inline", INLINE_2 + block, INLINE_FACTS), [])
        self.assertEqual(latest("inline", INLINE_2 + "\n\n```html\n<p>\n```\n<!-- 뒤", INLINE_FACTS), ["unexpected_line"])
        # An author's reply, with the reason on its first line when nothing was changed.
        author = f"반영 | {HEAD_LINK}\n\n- 근거: 두 문장으로 나눴다."
        self.assertEqual(latest("author_reply", author, body_only=True), [])
        self.assertEqual(latest("author_reply", "미반영 | 범위 밖이다\n\n- 근거: 이번 변경과 관계가 없다.", body_only=True), [])
        for body in (
            author.replace("두 문장으로", "<!-- 두 문장으로"),
            f"반영 | {HEAD_LINK}\n\n- 근거:\n  - 두 문장으로 나눴다.\n  - [메모]: README.md",
            "미반영 | <!-- 범위 밖이다\n\n- 근거: 이번 변경과 관계가 없다.",
        ):
            self.assertEqual(latest("author_reply", body, body_only=True), ["unexpected_line"], body)
        # A reviewer's reply: an item of evidence that shows nothing leaves the verdict standing on less than it says.
        settled = f"해결 | HEAD {HEAD_LINK}\n\n- 근거:\n  - 두 문장으로 나뉘었다.\n  - 테스트가 그 경우를 다룬다."
        self.assertEqual(latest("reviewer_reply", settled, body_only=True), [])
        for body in (
            settled.replace("테스트가 그", "<!-- 테스트가 그"),
            settled.replace("테스트가 그 경우를 다룬다.", "[메모]: README.md"),
            settled.replace("테스트가 그 경우를 다룬다.", "![](test.png)"),
            f"이관 동의 | HEAD {HEAD_LINK}\n\n- 후속 이슈: {ISSUE_LINK}\n- 근거: <b>범위</b>를 별도 작업에서 정한다.",
        ):
            self.assertEqual(latest("reviewer_reply", body, body_only=True), ["unexpected_line"], body)
        # The first version of each reads such a text as it did, and a kind with one version is not touched.
        self.assertEqual(conditions("inline", INLINE.replace("두 조건이 한", "두 조건이 <video> 한"), body_only=True), [])
        boxes = "## 4. 리뷰 요청\n\n- [ ] R1 | 필수 | <b>확인</b>한다."
        self.assertEqual(conditions("pr_checklist", boxes, {"checked_ids": [], "retired_ids": []}), [])

    def test_the_counts_and_the_order_are_held_against_what_was_asked_and_sent(self) -> None:
        self.assertEqual(latest("review", review_2(), {**REVIEW_FACTS_2, "blocking_comments": 1}), ["comment_count_mismatch"])
        said_one = review_2(comments="이번 리뷰에서 머지 전 수정이 필요한 인라인 의견은 1건이에요.")
        self.assertEqual(latest("review", said_one, REVIEW_FACTS_2), ["comment_count_mismatch"])
        for missing in ("requested", "blocking_comments"):
            facts = {key: value for key, value in REVIEW_FACTS_2.items() if key != missing}
            self.assertEqual(latest("review", review_2(), facts), ["facts_missing"], missing)
        self.assertEqual(latest("review", review_2(), {**REVIEW_FACTS_2, "blocking_comments": True}), ["facts_missing"])
        self.assertEqual(latest("review", review_2(), {**REVIEW_FACTS_2, "requested": ["R1", "R1", "R2"]}), ["facts_missing"])
        # Within a group the rows follow the order they were asked in.
        self.assertEqual(latest("review", review_2(), {**REVIEW_FACTS_2, "requested": ["R2", "R1"]}), ["request_order"])
        # A request that stands in the summary alone blocks an approval like a comment that must be fixed.
        asked = review_2(requests="- 머지 전에 README의 테스트 수를 고쳐 주세요.")
        self.assertEqual(latest("review", asked, REVIEW_FACTS_2), ["approval_blocked"])
        held = {**REVIEW_FACTS_2, "event": "REQUEST_CHANGES", "blocking": True}
        self.assertEqual(latest("review", asked.replace("승인 | HEAD", "수정 후 승인 | HEAD"), held), [])


class DefinitionsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "v1"
        shutil.copytree(FORMATS.root, self.root)

    def change(self, name: str, edit: Any) -> None:
        path = self.root / name
        data = json.loads(path.read_text(encoding="utf-8"))
        edit(data)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def test_the_copy_loads_and_runs_its_cases(self) -> None:
        self.assertEqual(fmt.run_cases(fmt.Formats.load(self.root)), [])

    def test_definitions_that_disagree_with_each_other_are_refused(self) -> None:
        spoil = {
            "version of common": lambda: self.change("common.json", lambda d: d.update(version=2)),
            "version of a kind": lambda: self.change("inline.json", lambda d: d.update(version=2)),
            "kind under another name": lambda: self.change("inline.json", lambda d: d.update(kind="review")),
            "kind the checker does not know": lambda: shutil.copy(self.root / "inline.json", self.root / "issue.json"),
            "shared condition without a definition": lambda: self.change("inline.json", lambda d: d["shared_conditions"].append("nowhere")),
            "condition without a layer": lambda: self.change("inline.json", lambda d: d["conditions"]["stale_head"].pop("layer")),
            "condition needing an untyped fact": lambda: self.change("inline.json", lambda d: d["conditions"]["stale_head"]["needs"].append("mood")),
            "fact type the checker does not know": lambda: self.change("common.json", lambda d: d["fact_types"].update({"date": ["when"]})),
            "pattern missing": lambda: self.change("common.json", lambda d: d.pop("sha")),
            "conditions of common missing": lambda: self.change("common.json", lambda d: d.pop("conditions")),
            "fact types missing": lambda: self.change("common.json", lambda d: d.pop("fact_types")),
            "pattern that does not compile": lambda: self.change("common.json", lambda d: d.update(number="(")),
            "template with an unknown name": lambda: self.change("common.json", lambda d: d.update(commit="[{short}]({where})")),
            "footer setting missing": lambda: self.change("review.json", lambda d: d.pop("footer")),
            "common missing": lambda: (self.root / "common.json").unlink(),
            "not json": lambda: (self.root / "inline.json").write_text("{", encoding="utf-8"),
        }
        for name, edit in spoil.items():
            shutil.rmtree(self.root)
            shutil.copytree(FORMATS.root, self.root)
            edit()
            with self.assertRaises(fmt.FormatError, msg=name):
                fmt.Formats.load(self.root)

    def test_a_meaning_is_named_by_a_key_and_never_by_the_order_of_a_list(self) -> None:
        lists = (("pr_checklist", "policy"), ("pr_checklist", "mark"), ("review", "result"), ("reviewer_reply", "resolution"), ("inline", "severity"), ("inline", "blocking"))
        for kind, name in lists:
            shutil.rmtree(self.root)
            shutil.copytree(FORMATS.root, self.root)
            self.change(f"{kind}.json", lambda d: d[name].reverse())
            self.assertEqual(fmt.run_cases(fmt.Formats.load(self.root)), [], (kind, name))
        spoil = {
            "no key for the transferable policy": ("pr_checklist.json", lambda d: d.pop("transferable_policy")),
            "a policy that is not in the list": ("pr_checklist.json", lambda d: d.update(transferable_policy="선택")),
            "a policy that stands twice": ("pr_checklist.json", lambda d: d["policy"].append(d["transferable_policy"])),
            "no list of policies": ("pr_checklist.json", lambda d: d.update(policy="이관 가능")),
            "no key for the transfer": ("review.json", lambda d: d.pop("transfer_result")),
            "no key for the satisfied result": ("review.json", lambda d: d.pop("satisfied_result")),
            "one result with two meanings": ("review.json", lambda d: d.update(satisfied_result=d["transfer_result"])),
            "a resolution that is not in the list": ("reviewer_reply.json", lambda d: d.update(transfer_resolution="이관")),
            "no key for the settled resolution": ("reviewer_reply.json", lambda d: d.pop("settled_resolution")),
            "one resolution with two meanings": ("reviewer_reply.json", lambda d: d.update(settled_resolution=d["transfer_resolution"])),
            "no key for the comment that must be fixed": ("inline.json", lambda d: d.pop("required_blocking")),
            "a must-fix value that is not in the list": ("inline.json", lambda d: d.update(required_blocking="권장")),
            "more than one block": ("inline.json", lambda d: d["proposal_block"].update(max_count=2)),
            "a block count that is true": ("inline.json", lambda d: d["proposal_block"].update(max_count=True)),
            "a block count that is not a whole number": ("inline.json", lambda d: d["proposal_block"].update(max_count=1.0)),
            "a block count as text": ("inline.json", lambda d: d["proposal_block"].update(max_count="1")),
            "a block pattern that is not text": ("inline.json", lambda d: d["proposal_block"].update(info_pattern=5)),
            "a block pattern that does not compile": ("inline.json", lambda d: d["proposal_block"].update(info_pattern="(")),
            "a block without a pattern": ("inline.json", lambda d: d["proposal_block"].pop("info_pattern")),
            "a block that does not say whether it needs content": ("inline.json", lambda d: d["proposal_block"].pop("require_content")),
            "a block that is not an object": ("inline.json", lambda d: d.update(proposal_block=True)),
            "a block with no line to follow": ("inline.json", lambda d: d.update(lines=[])),
        }
        for name, (path, edit) in spoil.items():
            shutil.rmtree(self.root)
            shutil.copytree(FORMATS.root, self.root)
            self.change(path, edit)
            with self.assertRaises(fmt.FormatError, msg=name):
                fmt.Formats.load(self.root)
        shutil.rmtree(self.root)
        shutil.copytree(FORMATS.root, self.root)
        (self.root / "pr_checklist.json").unlink()
        with self.assertRaises(fmt.FormatError):
            fmt.Formats.load(self.root)

    def test_without_a_block_rule_every_fenced_line_is_refused(self) -> None:
        self.change("inline.json", lambda d: d.pop("proposal_block"))
        formats = fmt.Formats.load(self.root)
        found = formats.check("inline", INLINE + "\n```md\n예시\n```", INLINE_FACTS)
        self.assertEqual([one.shown() for one in found], [f"line {n} | unexpected_line" for n in (5, 6, 7)])
        self.change("inline.json", lambda d: d.update(proposal_block={"max_count": 1, "info_pattern": "[a-z]+", "require_content": False}))
        formats = fmt.Formats.load(self.root)
        self.assertEqual(formats.check("inline", INLINE + "\n```md\n```", INLINE_FACTS), [])
        self.assertEqual([one.shown() for one in formats.check("inline", INLINE + "\n```MD\n```", {})], ["line 5 | unexpected_line"])

    def test_the_folder_names_the_version(self) -> None:
        other = self.root.parent / "v2"
        shutil.copytree(self.root, other)
        with self.assertRaises(fmt.FormatError):
            fmt.Formats.load(other)
        named = self.root.parent / "latest"
        shutil.copytree(self.root, named)
        with self.assertRaises(fmt.FormatError):
            fmt.Formats.load(named)
        empty = self.root.parent / "empty" / "v1"
        empty.mkdir(parents=True)
        shutil.copy(self.root / "common.json", empty / "common.json")
        with self.assertRaises(fmt.FormatError):
            fmt.Formats.load(empty)
        # The version is a whole number: what only compares equal to it is not the version.
        for path in ("common.json", "review.json", "inline.json"):
            for value in (True, 1.0, "1", None):
                shutil.rmtree(self.root)
                shutil.copytree(FORMATS.root, self.root)
                self.change(path, lambda d: d.update(version=value))
                with self.assertRaises(fmt.FormatError, msg=(path, value)):
                    fmt.Formats.load(self.root)

    def test_a_condition_the_definition_does_not_list_is_never_reported(self) -> None:
        self.change("inline.json", lambda d: d["conditions"].pop("missing_blocking"))
        formats = fmt.Formats.load(self.root)
        self.assertEqual(formats.check("inline", INLINE, INLINE_FACTS), [])
        with self.assertRaises(fmt.FormatError):
            formats.check("inline", INLINE.replace(" | 머지 전 수정 선택", ""), INLINE_FACTS)

    def test_cases_of_an_unexpected_form_are_refused(self) -> None:
        spoil = (
            lambda d: d.clear(),
            lambda d: d[0].pop("facts"),
            lambda d: d[0].update(note="extra"),
            lambda d: d[0].update(expected="unexpected_line"),
        )
        for edit in spoil:
            shutil.rmtree(self.root)
            shutil.copytree(FORMATS.root, self.root)
            self.change("cases/inline.json", edit)
            with self.assertRaises(fmt.FormatError):
                fmt.load_cases(fmt.Formats.load(self.root))
        (self.root / "cases" / "inline.json").unlink()
        with self.assertRaises(fmt.FormatError):
            fmt.load_cases(fmt.Formats.load(self.root))

    def test_a_case_that_expects_something_else_is_reported_by_position(self) -> None:
        self.change("cases/inline.json", lambda d: d[0].update(expected=["stale_head"]))
        self.assertEqual(fmt.run_cases(fmt.Formats.load(self.root)), [("inline", 1, ["stale_head"], [])])


class CliTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def run_main(self, *argv: str) -> tuple[Optional[int], str, str]:
        out, err = io.StringIO(), io.StringIO()
        code: Optional[int]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = fmt.main(list(argv))
            except SystemExit as stop:
                code = stop.code if isinstance(stop.code, int) else 1
        return code, out.getvalue(), err.getvalue()

    def write(self, name: str, text: str) -> str:
        path = self.dir / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def test_the_shipped_cases_pass(self) -> None:
        code, out, err = self.run_main("cases")
        self.assertEqual((code, err), (fmt.EXIT_OK, ""))
        report = json.loads(out)
        self.assertEqual(report["differing"], 0)
        shipped = sum(len(cases) for one in LIBRARY.versions for cases in fmt.load_cases(one).values())
        self.assertEqual(report["cases"], shipped)
        # One folder of a version runs the cases of that version only.
        code, out, err = self.run_main("--formats", str(FORMATS.root), "cases")
        self.assertEqual((code, err), (fmt.EXIT_OK, ""))
        self.assertEqual(json.loads(out)["cases"], sum(len(cases) for cases in fmt.load_cases(FORMATS).values()))
        self.assertLess(json.loads(out)["cases"], shipped)

    def test_a_text_is_read_by_its_version_and_a_new_one_by_the_latest(self) -> None:
        old = self.write("old.md", INLINE + "\n")
        new = self.write("new.md", INLINE_2 + "\n")
        code, out, err = self.run_main("check", "inline", old, "--body-only")
        self.assertEqual((code, err, json.loads(out)["version"]), (fmt.EXIT_OK, "", 1))
        code, out, err = self.run_main("check", "inline", new, "--body-only")
        self.assertEqual((code, err, json.loads(out)["version"]), (fmt.EXIT_OK, "", LATEST.version))
        # What is about to be written is held to the latest version, whatever an older one allows.
        code, out, err = self.run_main("check", "inline", old, "--body-only", "--new")
        self.assertEqual((code, out), (fmt.EXIT_BLOCKED, ""))
        self.assertEqual(self.run_main("check", "inline", new, "--body-only", "--new")[0], fmt.EXIT_OK)
        # Asked for one version, a text of another is blocked by it.
        code, out, err = self.run_main("--formats", str(FORMATS.root), "check", "inline", new, "--body-only")
        self.assertEqual((code, out), (fmt.EXIT_BLOCKED, ""))

    def test_a_text_is_checked_with_facts_or_alone(self) -> None:
        text = self.write("inline.md", INLINE + "\n")
        facts = self.write("facts.json", json.dumps(INLINE_FACTS))
        code, out, err = self.run_main("check", "inline", text, "--facts", facts)
        self.assertEqual((code, err, json.loads(out)["layers"]), (fmt.EXIT_OK, "", ["body", "facts"]))
        code, out, err = self.run_main("check", "inline", text, "--body-only")
        self.assertEqual((code, json.loads(out)["layers"]), (fmt.EXIT_OK, ["body"]))
        stale = self.write("stale.json", json.dumps({**INLINE_FACTS, "head": OLDER}))
        code, out, err = self.run_main("check", "inline", text, "--facts", stale)
        self.assertEqual((code, out), (fmt.EXIT_BLOCKED, ""))
        self.assertEqual(err, "  facts | stale_head\nblocked: 1 place(s) do not follow the format\n")

    def test_a_blocked_text_is_reported_without_its_words(self) -> None:
        secret = "드러나면 안 되는 문장"
        text = self.write("inline.md", INLINE.replace("문제: 두 조건이 한 문장에 있다.", secret))
        code, out, err = self.run_main("check", "inline", text, "--body-only")
        self.assertEqual((code, out), (fmt.EXIT_BLOCKED, ""))
        self.assertIn("line 2 | unexpected_line", err)
        self.assertNotIn(secret, err)

    def test_what_cannot_be_checked_stops_with_its_own_code(self) -> None:
        text = self.write("inline.md", INLINE)
        self.assertEqual(self.run_main("check", "inline", text)[0], fmt.EXIT_USAGE)
        self.assertEqual(self.run_main("check", "issue", text, "--body-only")[0], fmt.EXIT_STOPPED)
        self.assertEqual(self.run_main("check", "inline", str(self.dir / "none.md"), "--body-only")[0], fmt.EXIT_STOPPED)
        self.assertEqual(self.run_main("check", "inline", text, "--facts", self.write("bad.json", "{"))[0], fmt.EXIT_STOPPED)
        self.assertEqual(self.run_main("--formats", str(self.dir / "v1"), "cases")[0], fmt.EXIT_STOPPED)
        code, out, err = self.run_main("--formats", str(self.dir), "cases")
        self.assertEqual((code, out), (fmt.EXIT_STOPPED, ""))
        self.assertTrue(re.fullmatch(r"error: [^\n]+\n", err))


if __name__ == "__main__":
    unittest.main()
