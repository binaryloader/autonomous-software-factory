"""Tests for asf_publish.py.

Nothing here reaches GitHub, the Keychain or the gh account. GitHub is an
in-memory stand-in, and git works on throwaway repositories.

Texts that the rules must catch are put together from parts, so that this
file itself passes the check it tests.

Run from this folder: python3 -B -m unittest test_asf_publish
"""

from __future__ import annotations

import base64
import contextlib
import dataclasses
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
import urllib.error
import urllib.parse
import zlib
from pathlib import Path
from typing import Callable, Any, Iterable, Optional
from unittest import mock

import asf_publish as pub

app = pub.app


def _support() -> Any:
    """The doubles of the registration tool's tests: a fake GitHub, a fake Keychain, a git mirror."""
    name = "test_asf_github_app"
    if name not in sys.modules:
        source = Path(__file__).resolve().parent.parent / "github-app" / "test_asf_github_app.py"
        spec = importlib.util.spec_from_file_location(name, source)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


support = _support()
git = support.git

TOKEN_SAMPLE = "gh" + "p_" + "A1b2C3d4E5" * 3
KEY_SAMPLE = "-----BEGIN RSA " + "PRIVATE KEY-----"
EMAIL_SAMPLE = "someone" + "@" + "corp.co.kr"
HOME_SAMPLE = "/" + "Users" + "/" + "someone/notes.md"
CATEGORY_SAMPLE = "ACME-INTERNAL"
PHRASE_SAMPLE = "hidden plan"
PRIVATE_NAME = "zz-fake-private-two"
SPOKEN = "지어낸 시험용 문장이고 누구도 실제로 말한 적이 없는 열두 글자 이상의 말"
LOGIN = "binaryloader-asf-claude[bot]"
CODEX_ID = 4343
CODEX_SLUG = "binaryloader-asf-codex"
CODEX_LOGIN = f"{CODEX_SLUG}[bot]"
CODEX_TOKEN = "ghs_" + "FAKEsecondAPPtoken0123456789"
HEAD = "a" * 40
OLDER = "b" * 40
NEWER = "c" * 40
MERGED = "e" * 40
# GitHub's own committer: a commit an app makes through the API is signed by it.
WEB_FLOW = "web-flow"
# The commit main stands on in the stand-in GitHub, the tree of that commit, and a commit main can move to.
MAIN = "f" * 40
MAIN_TREE = "9" * 40
MAIN_LATER = "1" * 40
# What the tool is expected to ask for and to be made of. Written here on its own, not read from the code under test.
BOTS_FILE = "config/bots.json"
TOOL_FILES = ("tools/publish/asf_publish.py", "tools/github-app/asf_github_app.py", "tools/formats/asf_formats.py")
# The account ids of the two bots on the stand-in GitHub. They are not the ids of the apps, and not the ids
# the checkout's own file holds: what the tool judges by has to come from GitHub.
CLAUDE_UID = 700001
CODEX_UID = 700002
ROOT = Path(__file__).resolve().parent.parent.parent


def running_files() -> dict[str, str]:
    """The files a judgement is made with, as they are in this checkout, each under the name git itself gives its content."""
    names = list(TOOL_FILES) + sorted(path.relative_to(ROOT).as_posix() for path in (ROOT / "formats").glob("v*/*.json"))
    return dict(zip(names, git(ROOT, "hash-object", "--no-filters", "--", *names).split("\n")))


RUNNING = running_files()


def commit_link(sha: str) -> str:
    return f"[{sha[:7]}](https://github.com/{app.REPO}/commit/{sha})"


def issue_link(number: int) -> str:
    return f"[#{number}](https://github.com/{app.REPO}/issues/{number})"


# Texts that follow formats/v1, each with one phrase of its own.
PR_BODY = "## 1. 목적\n\n시험용 변경이다.\n\n## 2. 리뷰 요청\n\n- [ ] R1 | 필수 | 첫 항목을 확인한다\n- [ ] R2 | 이관 가능 | 둘째 항목을 확인한다\n"
FOOTER = "<sub>model: `gpt-6.3-astra` · effort: `high`</sub>"
# Two stretches of changes. In the second the old and the new line numbers differ, so a line counted on the wrong side shows.
PATCH = "@@ -1,3 +1,4 @@\n 첫 줄\n-옛 줄\n+새 줄\n+더한 줄\n 끝 줄\n@@ -10,3 +11,3 @@\n 열째 줄\n-지운 줄\n+열두째 줄\n 열한째 줄"
# A file whose old last line had no newline: the note about it is not a line of the file.
PATCH_NO_NEWLINE = "@@ -1 +1,2 @@\n-옛 끝\n\\ No newline at end of file\n+새 끝\n+더한 끝"


OPEN_RESULTS = ("미충족", "미확인", "이관")


def summary(
    verdict: str = "의견", head: str = HEAD, rows: Any = (("R1", "충족"), ("R2", "충족")), later: str = "없다.", must: int = 0, asks: Any = ()
) -> str:
    """A summary of the latest version: what is not met comes first and what is met is folded."""
    row = lambda name, result: f"- {name} | {result} | 근거를 확인했다"
    count = {result: sum(1 for _, got in rows if got == result) for result in OPEN_RESULTS}
    lines = ["## 1. 판정", "", f"{verdict} | HEAD {commit_link(head)}", ""]
    lines += [f"검토 항목 {len(rows)}개 중 미충족 {count['미충족']}개, 미확인 {count['미확인']}개, 이관 {count['이관']}개예요."]
    lines += [f"이번 리뷰에서 머지 전 수정이 필요한 인라인 의견은 {must}건이에요."]
    lines += [f"- {ask}" for ask in asks]
    lines += ["", "## 2. 검토 항목별 판정", ""]
    shown = [row(name, result) for wanted in OPEN_RESULTS for name, result in rows if result == wanted]
    shown += [row(name, result) for name, result in rows if result not in OPEN_RESULTS + ("충족",)]
    met = [row(name, result) for name, result in rows if result == "충족"]
    if shown:
        lines += shown + [""]
    if met:
        lines += ["<details>", f"<summary>충족 {len(met)}개</summary>", ""] + met + ["", "</details>", ""]
    lines += ["## 3. 확인한 범위", "", "변경 전체를 읽었다.", "", "## 4. 실행한 검사", "", "테스트를 실행했다."]
    lines += ["", "## 5. 다음 PR로 미룰 항목", "", later, "", FOOTER]
    return "\n".join(lines)


def inline(text: str = "설명이 코드와 다르다.", must: bool = False, block: str = "") -> str:
    first = f"머지 전 수정 {'필수' if must else '선택'} | 심각도 {'높음' if must else '낮음'}"
    return f"{first}\n\n- 문제: {text}\n- 근거: 해당 줄을 읽었다.\n- 제안: 설명을 코드에 맞춘다.{block}"


def settled(word: str = "해결", head: str = HEAD, issue: int = 0, why: str = "고친 줄을 확인했다.") -> str:
    follow = f"- 후속 이슈: {issue_link(issue)}\n" if issue else ""
    return f"{word} | HEAD {commit_link(head)}\n\n{follow}- 근거: {why}"


def answered(how: str = "반영", what: str = "", why: str = "지적한 줄을 고쳤다.") -> str:
    return f"{how} | {what or commit_link(HEAD)}\n\n- 근거: {why}"


# The same texts in the first version: what was posted before the second one came in.


def summary_1(verdict: str = "의견", head: str = HEAD, rows: Any = (("R1", "충족"), ("R2", "충족")), later: str = "없다.") -> str:
    lines = ["## 1. 판정", "", f"{verdict} | HEAD {commit_link(head)}", "", "## 2. 검토 항목별 판정", ""]
    lines += [f"- {name} | {result} | 근거를 확인했다" for name, result in rows]
    lines += ["", "## 3. 확인한 범위", "", "변경 전체를 읽었다.", "", "## 4. 실행한 검사", "", "테스트를 실행했다."]
    lines += ["", "## 5. 다음 PR로 미룰 항목", "", later, "", FOOTER]
    return "\n".join(lines)


def inline_1(text: str = "설명이 코드와 다르다.", must: bool = False, block: str = "") -> str:
    first = f"심각도 {'높음' if must else '낮음'} | 머지 전 수정 {'필수' if must else '선택'}"
    return f"{first}\n문제: {text}\n근거: 해당 줄을 읽었다.\n제안: 설명을 코드에 맞춘다.{block}"


def settled_1(word: str = "해결", head: str = HEAD, issue: int = 0, why: str = "고친 줄을 확인했다.") -> str:
    follow = f"\n후속 이슈: {issue_link(issue)}" if issue else ""
    return f"{word} | HEAD {commit_link(head)}{follow}\n근거: {why}"


def answered_1(how: str = "반영", what: str = "", why: str = "지적한 줄을 고쳤다.") -> str:
    return f"{how} | {what or commit_link(HEAD)}\n근거: {why}"


class FakeGh:
    """Stands in for `gh api user/repos`, one page per call."""

    def __init__(self, names: list[str], owner: str = app.OWNER, fail: bool = False, raw: Optional[str] = None) -> None:
        self.rows = [{"name": name, "private": True, "owner": {"login": owner}} for name in names]
        self.fail = fail
        self.raw = raw
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str], **kwargs: Any) -> Any:
        self.calls.append(list(cmd))
        if self.fail:
            return subprocess.CompletedProcess(cmd, 1, "", "gh: failed")
        if self.raw is not None:
            return subprocess.CompletedProcess(cmd, 0, self.raw, "")
        found = re.search(r"[?&]page=(\d+)", cmd[2])
        assert found is not None
        start = (int(found.group(1)) - 1) * pub.PAGE_SIZE
        return subprocess.CompletedProcess(cmd, 0, json.dumps(self.rows[start : start + pub.PAGE_SIZE]), "")


class Hub(support.FakeGitHub):
    """An in-memory GitHub for comments, review threads, reviews and a few other writes.

    Two apps are installed. Each gets a token of its own, and a write is
    signed with the name of the app whose token carried it.

    `trouble` maps the number of a write to what goes wrong with it:
    refused (HTTP 422), server error (HTTP 502), down (never arrives),
    lost (stored, but the answer does not come back), no id (stored, but
    the answer names no post), changed (stored with another text) or
    echo (nothing is stored and the answer repeats the newest post).
    `blank_lists` is the number of coming lists whose posts have no id.
    """

    def __init__(self) -> None:
        super().__init__()
        self.with_app()
        self.asking = ""
        self.apps = {4242: (support.TOKEN, LOGIN), CODEX_ID: (CODEX_TOKEN, CODEX_LOGIN)}
        # The id of an account by its login. An account that is not here gets an id of its own from its login.
        self.ids: dict[str, Any] = {LOGIN: CLAUDE_UID, CODEX_LOGIN: CODEX_UID}
        # What main is on GitHub: the commit it stands on, whom that commit names as the bots, and the files it holds.
        # Only that commit has them. The files are those of this checkout until a test says otherwise, and a test
        # can add to each answer or have a lookup fail.
        self.main: Any = {"ref": "refs/heads/main", "object": {"sha": MAIN, "type": "commit"}}
        self.named: Any = {"version": 1, "bots": {"claude": {"login": LOGIN, "id": CLAUDE_UID}, "codex": {"login": CODEX_LOGIN, "id": CODEX_UID}}}
        self.named_told: dict[str, Any] = {}
        self.held_files = dict(RUNNING)
        self.files_told: dict[str, Any] = {}
        self.commit_told: dict[str, Any] = {}
        self.routes.insert(0, ("POST", r"/app/installations/77/access_tokens", self._grant))
        base = re.escape(f"/repos/{app.REPO}")
        page = r"\?per_page=100&page=(\d+)"
        self.head = HEAD
        self.commits = {OLDER}
        self.author = LOGIN
        self.pull_body: Any = PR_BODY
        self.issue_body: Any = "이슈 본문"
        self.bodiless = False
        self.issue_numbers = [12, 13]
        self.pull_numbers = [7]
        self.pull_commits = [OLDER, HEAD]
        self.state = "open"
        self.merged = False
        self.base: Any = "main"
        self.branch: Any = "feat/x"
        self.head_repo = app.REPO
        # Who put a commit on the branch where it was not the author of the pull request, and the whole list when a test gives one.
        self.pushed_by: dict[str, Optional[str]] = {}
        self.pushes: Optional[list[dict[str, Any]]] = None
        # Who made a commit where it was not the author of the pull request: the author and the committer.
        self.makers: dict[str, tuple[Optional[str], Optional[str]]] = {}
        self.merge_answer: Any = None
        self.merge_message = ""
        # What the lists of commits and of review comments hold when a test gives them, and what the pull request says of itself.
        self.listed: Optional[list[str]] = None
        self.shown_comments: Optional[list[dict[str, Any]]] = None
        self.told: dict[str, Any] = {}
        # What happens on GitHub while a list is being read, by the name of the list.
        self.meanwhile: dict[str, Callable[[], None]] = {}
        self.clock = 0
        self.files: list[dict[str, Any]] = [
            {"filename": "docs/a.md", "patch": PATCH},
            {"filename": "docs/b.bin"},
            {"filename": "docs/c.md", "patch": PATCH_NO_NEWLINE},
        ]
        self.roots: list[dict[str, Any]] = []
        self.failing = ""
        self.commit_status = 0
        self.issue_comments: list[dict[str, Any]] = []
        self.review_comments: list[dict[str, Any]] = []
        self.reviews: list[dict[str, Any]] = []
        self.others: list[dict[str, Any]] = []
        self.next_id = 1000
        self.writes = 0
        self.trouble: dict[int, str] = {}
        self.blank_lists = 0
        self.move_head_at = 0
        self.then: dict[int, Callable[[], None]] = {}
        self.on("GET", base + r"/git/ref/heads/main", lambda m, b: (502, {"message": "Bad Gateway"}) if self.failing == "main" else (200, self.main))
        self.on("GET", base + r"/git/commits/([0-9a-f]{40})", self._main_commit)
        self.on("GET", base + r"/git/trees/([0-9a-f]{40})\?recursive=1", self._main_files)
        self.on("GET", base + r"/contents/(.+)\?ref=([0-9a-f]{40})", self._main_file)
        self.on("GET", base + r"/commits/([0-9a-f]+)", self._commit)
        self.on("GET", base + r"/pulls/(\d+)", self._pull)
        self.on("GET", base + r"/issues/(\d+)", self._issue)
        self.on("GET", base + r"/issues/(\d+)/comments" + page, lambda m, b: self._page(self.issue_comments, m))
        self.on(
            "GET",
            base + r"/pulls/(\d+)/comments" + page,
            lambda m, b: self._after("comments", self._page(self.threaded() if self.shown_comments is None else self.shown_comments, m)),
        )
        self.on("GET", base + r"/issues\?state=all&per_page=100&page=(\d+)", lambda m, b: self._plain("issues", self._issues(), m.group(1)))
        self.on(
            "GET",
            base + r"/pulls/(\d+)/commits" + page,
            lambda m, b: self._plain(
                "commits", [self._commit_row(sha) for sha in (self.pull_commits if self.listed is None else self.listed)], m.group(2)
            ),
        )
        self.on("GET", base + r"/pulls/(\d+)/files" + page, lambda m, b: self._plain("files", self.files, m.group(2)))
        self.on("GET", base + r"/pulls/comments/(\d+)", lambda m, b: self._one(self.threaded(), m.group(1)))
        self.on("GET", base + r"/pulls/(\d+)/reviews/(\d+)", lambda m, b: self._one(self.reviews, m.group(2)))
        self.on("GET", base + r"/pulls/(\d+)/reviews" + page, lambda m, b: self._page(self.reviews, m))
        self.on(
            "POST",
            base + r"/issues/(\d+)/comments",
            lambda m, b: self._write(self.issue_comments, {"on": int(m.group(1)), "body": b["body"]}),
        )
        self.on(
            "POST",
            base + r"/pulls/(\d+)/comments/(\d+)/replies",
            lambda m, b: self._write(
                self.review_comments, {"on": int(m.group(1)), "in_reply_to_id": int(m.group(2)), "body": b["body"]}
            ),
        )
        self.on(
            "POST",
            base + r"/pulls/(\d+)/reviews",
            lambda m, b: self._write(
                self.reviews,
                {
                    "on": int(m.group(1)),
                    "body": b["body"],
                    "state": pub._STATES[b["event"]],
                    "commit_id": b["commit_id"],
                    "submitted_at": self.when(),
                },
            ),
        )
        edited = lambda m, b: self._write(self.others, {"on": int(m.group(1)), "body": b.get("body", "")})
        self.on("POST", base + r"/pulls", lambda m, b: self._write(self.others, {"on": 0, "body": b.get("body", "")}))
        self.on("PATCH", base + r"/pulls/(\d+)", edited)
        self.on("PUT", base + r"/pulls/(\d+)/merge", self._merge)
        self.on("GET", base + r"/activity\?ref=([^&]+)&per_page=100", self._activity)
        self.on("PATCH", base + r"/pulls/comments/(\d+)", edited)
        self.on("PUT", base + r"/pulls/(\d+)/reviews/(\d+)", edited)
        self.on("POST", base + r"/issues/(\d+)/labels", lambda m, b: self._write(self.others, {"on": int(m.group(1))}))
        self.on("PATCH", base + r"/issues/(\d+)", lambda m, b: self._write(self.others, {"on": int(m.group(1))}))

    def __call__(self, req: Any, timeout: Optional[float] = None) -> Any:
        self.asking = (req.get_header("Authorization") or "")[len("Bearer ") :]
        return super().__call__(req, timeout)

    def _grant(self, match: Any, body: Any) -> tuple[int, Any]:
        claims = json.loads(support.unpad(self.asking.split(".")[1]))
        return 201, {"token": self.apps[int(claims["iss"])][0]}

    def _author(self) -> str:
        return next(login for token, login in self.apps.values() if token == self.asking)

    def user(self, login: Optional[str]) -> Optional[dict[str, Any]]:
        """An account as GitHub names it: by its login and its id."""
        if not login:
            return None
        return {"login": login, "id": self.ids[login] if login in self.ids else 800000 + zlib.crc32(login.encode("utf-8")) % 100000}

    def stands_on(self) -> Any:
        """The commit main stands on, when the answer about main names one."""
        target = self.main.get("object") if isinstance(self.main, dict) else None
        return target.get("sha") if isinstance(target, dict) else None

    def _main_commit(self, match: Any, body: Any) -> tuple[int, Any]:
        if match.group(1) != self.stands_on():
            return 404, {"message": "Not Found"}
        if self.failing == "main commit":
            return 502, {"message": "Bad Gateway"}
        return 200, {"sha": match.group(1), "tree": {"sha": MAIN_TREE}, **self.commit_told}

    def _main_files(self, match: Any, body: Any) -> tuple[int, Any]:
        """Every file of the commit main stands on, with the folders in between, as the tree of a commit is listed."""
        if match.group(1) != MAIN_TREE:
            return 404, {"message": "Not Found"}
        if self.failing == "main files":
            return 502, {"message": "Bad Gateway"}
        rows = [{"path": path, "mode": "100644", "type": "blob", "sha": sha} for path, sha in sorted(self.held_files.items())]
        rows += [{"path": folder, "mode": "040000", "type": "tree", "sha": "7" * 40} for folder in ("formats", "tools")]
        return 200, {"sha": MAIN_TREE, "tree": rows, "truncated": False, **self.files_told}

    def _main_file(self, match: Any, body: Any) -> tuple[int, Any]:
        """The file that names the bots, as GitHub hands a file out: encoded, and broken into lines. No other file is there."""
        if self.failing == "bots":
            return 502, {"message": "Bad Gateway"}
        if match.group(1) != BOTS_FILE or match.group(2) != self.stands_on() or self.named is None:
            return 404, {"message": "Not Found"}
        text = self.named if isinstance(self.named, str) else json.dumps(self.named)
        packed = base64.encodebytes(text.encode("utf-8")).decode("ascii")
        return 200, {"type": "file", "encoding": "base64", "path": BOTS_FILE, "content": packed, **self.named_told}

    def when(self) -> str:
        """The time of the next review: each one a second after the one before."""
        self.clock += 1
        return f"2027-01-01T00:{self.clock // 60:02d}:{self.clock % 60:02d}Z"

    def _pull(self, match: Any, body: Any) -> tuple[int, Any]:
        number = int(match.group(1))
        head = {"sha": self.head, "ref": self.branch, "repo": {"full_name": self.head_repo}}
        row = {"number": number, "head": head, "user": self.user(self.author), "body": self.pull_body}
        row.update(state=self.state, merged=self.merged, base={"ref": self.base})
        row.update(commits=len(self.pull_commits), review_comments=len([one for one in self.threaded() if one["on"] == number]))
        row.update(self.told)
        return 200, self._shown(row)

    def _commit_row(self, sha: str) -> dict[str, Any]:
        author, committer = self.makers.get(sha, (self.author, WEB_FLOW))
        return {"sha": sha, "author": self.user(author), "committer": self.user(committer)}

    def activity(self) -> list[dict[str, Any]]:
        """GitHub's record of the branch, newest first: its creation at the first commit, then one push a commit."""
        steps = [("branch_creation", "0" * 40, self.pull_commits[0])]
        steps += [("push", before, after) for before, after in zip(self.pull_commits, self.pull_commits[1:])]
        rows = []
        for number, (kind, before, after) in enumerate(steps, 1):
            actor = self.user(self.pushed_by.get(after, self.author))
            rows.append({"id": number, "ref": f"refs/heads/{self.branch}", "activity_type": kind, "actor": actor, "before": before, "after": after})
        return rows[::-1]

    def _activity(self, match: Any, body: Any) -> tuple[int, Any]:
        if self.failing == "activity":
            return 502, {"message": "Bad Gateway"}
        return 200, self.activity() if self.pushes is None else self.pushes

    def _merge(self, match: Any, body: Any) -> tuple[int, Any]:
        """A merge as GitHub takes it: only while the pull request is open, and only at the commit the request names."""
        self.writes += 1
        if self.writes == self.move_head_at:
            self.head = "d" * 40
        what = self.trouble.get(self.writes)
        if what == "server error":
            return 502, {"message": "Bad Gateway"}
        if what == "down":
            raise urllib.error.URLError("connection refused")
        if self.state != "open":
            return 405, {"message": "Pull Request is not mergeable"}
        if body.get("sha") != self.head:
            return 409, {"message": "Head branch was modified. Review and try the merge again."}
        self.state, self.merged = "closed", True
        self.merge_message = f"{body['commit_title']}\n\n{body['commit_message']}"
        self.commits.add(MERGED)
        return 200, self.merge_answer or {"sha": MERGED, "merged": True, "message": "Pull Request successfully merged"}

    def _issue(self, match: Any, body: Any) -> tuple[int, Any]:
        """An issue as GitHub tells it. A pull request is an issue as well, and says so."""
        number = int(match.group(1))
        if number in self.pull_numbers:
            return 200, self._shown({"number": number, "body": self.pull_body, "pull_request": {}})
        if number in self.issue_numbers:
            return 200, self._shown({"number": number, "body": self.issue_body})
        return 404, {"message": "Not Found"}

    def _shown(self, row: dict[str, Any]) -> dict[str, Any]:
        """The answer as it leaves. With `bodiless` set, it comes without its text."""
        return {key: value for key, value in row.items() if key != "body"} if self.bodiless else row

    def _issues(self) -> list[dict[str, Any]]:
        return [{"number": number} for number in self.issue_numbers] + [{"number": number, "pull_request": {}} for number in self.pull_numbers]

    def _plain(self, name: str, rows: list[dict[str, Any]], page: str) -> tuple[int, Any]:
        if self.failing == name:
            return 502, {"message": "Bad Gateway"}
        after = self.meanwhile.pop(name, None)
        if after:
            after()
        start = (int(page) - 1) * pub.PAGE_SIZE
        return 200, rows[start : start + pub.PAGE_SIZE]

    def _after(self, name: str, answer: tuple[int, Any]) -> tuple[int, Any]:
        """The answer as it was made, and then whatever `meanwhile` holds for the list: it happens once the list was read."""
        after = self.meanwhile.pop(name, None)
        if after:
            after()
        return answer

    def _one(self, rows: list[dict[str, Any]], wanted: str) -> tuple[int, Any]:
        found = [row for row in rows if row["id"] == int(wanted)]
        return (200, self._shown(found[0])) if found else (404, {"message": "Not Found"})

    def threaded(self) -> list[dict[str, Any]]:
        """Every review comment: the first comments of the threads and the replies, oldest first."""
        return sorted(self.roots + self.review_comments, key=lambda row: int(row.get("id", 0)))

    def seed_root(self, pr: int, number: int, body: str, login: str = CODEX_LOGIN) -> dict[str, Any]:
        made = {"on": pr, "id": number, "body": body, "user": self.user(login), "html_url": f"https://github.com/{app.REPO}/x/{number}"}
        # GitHub names the review a comment came with in every row. This one came with none that a test hands in.
        made["pull_request_review_id"] = None
        self.roots.append(made)
        return made

    def _commit(self, match: Any, body: Any) -> tuple[int, Any]:
        if self.commit_status:
            return self.commit_status, {"message": "lookup failed"}
        full = [sha for sha in self.commits if sha.startswith(match.group(1))]
        if full == [MERGED]:
            return 200, {"sha": MERGED, "commit": {"message": self.merge_message}}
        return (200, {"sha": full[0]}) if len(full) == 1 else (422, {"message": "No commit found for SHA"})

    def _page(self, store: list[dict[str, Any]], match: Any) -> tuple[int, Any]:
        rows = [row for row in store if row["on"] == int(match.group(1))]
        if self.blank_lists:
            self.blank_lists -= 1
            rows = [{key: value for key, value in row.items() if key != "id"} for row in rows]
        start = (int(match.group(2)) - 1) * pub.PAGE_SIZE
        return 200, rows[start : start + pub.PAGE_SIZE]

    def _row(self, row: dict[str, Any], login: Optional[str] = None) -> dict[str, Any]:
        self.next_id += 1
        author = login or self._author()
        return {**row, "id": self.next_id, "user": self.user(author), "html_url": f"https://github.com/{app.REPO}/x/{self.next_id}"}

    def _write(self, store: list[dict[str, Any]], row: dict[str, Any]) -> tuple[int, Any]:
        """One write, and after it whatever `then` holds for its number: what happens on GitHub in the meantime."""
        try:
            return self._store(store, row)
        finally:
            after = self.then.pop(self.writes, None)
            if after:
                after()

    def _store(self, store: list[dict[str, Any]], row: dict[str, Any]) -> tuple[int, Any]:
        self.writes += 1
        if self.writes == self.move_head_at:
            self.head = "d" * 40
        what = self.trouble.get(self.writes)
        if what == "refused":
            return 422, {"message": "Validation Failed"}
        if what == "server error":
            return 502, {"message": "Bad Gateway"}
        if what == "down":
            raise urllib.error.URLError("connection refused")
        if what == "echo":
            return 201, store[-1]
        made = self._row({**row, "body": row["body"] + " (changed)"} if what == "changed" else row)
        store.append(made)
        if what == "lost":
            raise urllib.error.URLError("connection reset")
        if what == "no id":
            return 201, {key: value for key, value in made.items() if key != "id"}
        return 201, made

    def seed_reply(self, pr: int, parent: int, body: str, login: str = LOGIN) -> dict[str, Any]:
        made = self._row({"on": pr, "in_reply_to_id": parent, "body": body}, login)
        self.review_comments.append(made)
        return made


class OpenGate(pub.Gate):
    """The gate with its judgement of formats left out, for the tests that are about sending.

    It still reads the pull request and compares the head. The formats are
    tested with the gate as it is, in GateTest.
    """

    def replies(self, replies: Any, start: Any) -> list[tuple[str, str]]:
        return []

    def review(self, spec: Any, summary: Any, comments: Any, replies: Any, start: Any) -> list[tuple[str, str]]:
        return []

    def before_verdict(self, spec: Any, comments: Any, start: Any) -> None:
        super().before_verdict({**spec, "event": "COMMENT"}, comments, start)


class PublishCase(support.ConfigCase):
    """Rules from a throwaway file, an installed app and an in-memory GitHub."""

    REAL_GATE = False

    def setUp(self) -> None:
        super().setUp()
        if not self.REAL_GATE:
            patched = mock.patch.object(pub, "Gate", OpenGate)
            patched.start()
            self.addCleanup(patched.stop)
        self.install_app("claude")
        other = support.app_answer(id=CODEX_ID, slug=CODEX_SLUG, name=CODEX_SLUG, html_url=f"https://github.com/apps/{CODEX_SLUG}")
        answer = app.checked_app(other, need_pem=True)
        app.keychain_store("codex", answer["id"], answer.pop("pem"), self.keychain)
        app.save_metadata("codex", answer)
        self.hub = Hub()
        self.gh = FakeGh(["zz-fake-private-one", PRIVATE_NAME])
        self.spoken = self.tmp / "spoken.txt"
        self.spoken.write_text(SPOKEN + "\x1e" + "두 번째로 지어낸 짧지 않은 시험 문장 하나", encoding="utf-8")
        self.rules_file = self.tmp / "rules.json"
        self.write_rules()
        self.rules = pub.Rules.load(self.rules_file, self.gh)
        self.record = self.tmp / "job.posted.json"

    def write_rules(self, drop: Optional[str] = None, **changes: Any) -> None:
        data: dict[str, Any] = {
            "version": 1,
            "categories": {"internal name": [r"ACME-INTERNAL"], "phrase": [r"hidden plan"]},
            "private_repositories": {"owner": app.OWNER},
            "verbatim": {"file": str(self.spoken)},
        }
        data.update(changes)
        if drop:
            del data[drop]
        self.rules_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def publisher(self, dry_run: bool = False) -> Any:
        return pub.Publisher(self.rules, self.hub, self.keychain, dry_run)

    def sent_writes(self) -> list[dict[str, Any]]:
        return [r for r in self.hub.requests if r["method"] != "GET" and "/access_tokens" not in r["path"]]

    def spec(self, **texts: str) -> dict[str, Any]:
        """A review with a summary, two comments on one line and two replies in one thread."""
        said = {"summary": "요약", "first": "첫 의견", "second": "둘째 의견", "reply_a": "답 하나", "reply_b": "답 둘"}
        said.update(texts)
        return {
            "body": said["summary"],
            "event": "COMMENT",
            "commit_id": self.hub.head,
            "comments": [
                {"path": "docs/a.md", "line": 4, "side": "RIGHT", "body": said["first"], "start_line": None, "start_side": None},
                {"path": "docs/a.md", "line": 4, "side": "RIGHT", "body": said["second"]},
            ],
            "thread_replies": [{"comment_id": 501, "body": said["reply_a"]}, {"comment_id": 501, "body": said["reply_b"]}],
        }

    def review(self, spec: Optional[dict[str, Any]] = None, resend: Any = (), dry_run: bool = False) -> dict[str, Any]:
        return pub.submit_review(self.publisher(dry_run), "codex", 7, spec or self.spec(), self.record, resend)


def shown(stop: Any) -> str:
    return str(stop) + "".join(finding.shown() for finding in getattr(stop, "findings", []))


class RulesTest(PublishCase):
    def scan(self, text: str) -> list[Any]:
        return self.rules.scan([pub.Item(1, "text", text)])

    def test_built_in_rules_name_the_rule_and_the_line_and_never_the_text(self) -> None:
        cases = (
            (TOKEN_SAMPLE, "token or private key"),
            (KEY_SAMPLE, "token or private key"),
            (EMAIL_SAMPLE, "e-mail address"),
            (HOME_SAMPLE, "home directory path"),
        )
        for sample, rule in cases:
            found = self.scan(f"first line\nsecond {sample} here\nthird")
            self.assertEqual([(one.rule, one.lines) for one in found], [(rule, (2,))], rule)
            self.assertNotIn(sample, found[0].shown())

    def test_addresses_of_reserved_test_domains_pass(self) -> None:
        for domain in ("example.invalid", "b.example", "example.com", "mail.example.org", "host.test"):
            self.assertEqual(self.scan("mail tester" + "@" + domain), [], domain)
        self.assertEqual(len(self.scan("tester" + "@" + "example.com.attacker.io")), 1)

    def test_the_source_of_both_tools_passes_the_built_in_rules(self) -> None:
        tools = Path(__file__).resolve().parent.parent
        for source in sorted(tools.glob("*/*.py")) + sorted(tools.glob("*/*.md")):
            lines = source.read_text(encoding="utf-8").split("\n")
            hit = [(number, name) for number, line in enumerate(lines, 1) for name, matcher in pub.BUILT_IN if matcher(line)]
            self.assertEqual(hit, [], source.name)

    def test_project_category_private_name_and_spoken_words_are_caught(self) -> None:
        self.assertEqual([one.rule for one in self.scan(f"about {CATEGORY_SAMPLE}")], ["internal name"])
        self.assertEqual([one.rule for one in self.scan(f"see {PRIVATE_NAME.upper()} repo")], ["private repository name"])
        self.assertEqual(self.scan(f"see {PRIVATE_NAME}-site and my-{PRIVATE_NAME}"), [])
        quoted = self.scan("그는 이렇게 썼다: " + SPOKEN[4:30])
        self.assertEqual([one.rule for one in quoted], ["words taken verbatim from a conversation"])
        self.assertEqual(self.scan("같은 뜻을 다른 말로 풀어서 적어 둔 글은 그대로 통과한다"), [])

    def test_a_rules_file_that_is_missing_or_wrong_stops_the_check(self) -> None:
        empty = self.tmp / "empty.txt"
        empty.write_text("짧다", encoding="utf-8")
        cases = {
            "missing": lambda: self.rules_file.unlink(),
            "not json": lambda: self.rules_file.write_text("{"),
            "no verbatim": lambda: self.write_rules(drop="verbatim"),
            "no private list": lambda: self.write_rules(drop="private_repositories"),
            "unknown key": lambda: self.write_rules(extra=1),
            "version": lambda: self.write_rules(version=2),
            "empty categories": lambda: self.write_rules(categories={}),
            "bad pattern": lambda: self.write_rules(categories={"x": ["("]}),
            "built-in name": lambda: self.write_rules(categories={"e-mail address": ["x"]}),
            "owner": lambda: self.write_rules(private_repositories={"owner": "not an account"}),
            "relative verbatim": lambda: self.write_rules(verbatim={"file": "spoken.txt"}),
            "missing verbatim": lambda: self.write_rules(verbatim={"file": str(self.tmp / "none.txt")}),
            "empty verbatim": lambda: self.write_rules(verbatim={"file": str(empty)}),
            "gram": lambda: self.write_rules(verbatim={"file": str(self.spoken), "gram": 2}),
        }
        for name, spoil in cases.items():
            self.write_rules()
            spoil()
            with self.assertRaises(pub.PublishError, msg=name):
                pub.Rules.load(self.rules_file, self.gh)

    def test_a_rules_file_inside_the_repository_is_refused(self) -> None:
        with self.assertRaises(pub.PublishError) as caught:
            pub.Rules.load(pub.REPO_ROOT / "tools" / "publish" / "rules.json", self.gh)
        self.assertIn("outside the repository", str(caught.exception))

    def test_private_repositories_are_read_to_the_last_page(self) -> None:
        gh = FakeGh([f"zz-fake-filler-{number:03d}" for number in range(2 * pub.PAGE_SIZE + 30)] + ["zz-fake-on-page-three"])
        rules = pub.Rules.load(self.rules_file, gh)
        self.assertEqual(len(gh.calls), 3)
        found = rules.scan([pub.Item(1, "text", "the zz-fake-on-page-three repository")])
        self.assertEqual([one.rule for one in found], ["private repository name"])
        exact = FakeGh([f"zz-fake-filler-{number:03d}" for number in range(2 * pub.PAGE_SIZE)])
        pub.Rules.load(self.rules_file, exact)
        self.assertEqual(len(exact.calls), 3)

    def test_a_private_list_that_cannot_be_trusted_stops_the_check(self) -> None:
        def missing(cmd: list[str], **kwargs: Any) -> Any:
            raise FileNotFoundError("gh")

        public = json.dumps([{"name": "zz-fake", "private": False, "owner": {"login": app.OWNER}}])
        cases = {
            "gh fails": FakeGh(["zz-fake-a"], fail=True),
            "gh missing": missing,
            "empty": FakeGh([]),
            "not json": FakeGh([], raw="<html>"),
            "not a list": FakeGh([], raw="{}"),
            "odd row": FakeGh([], raw='[{"name": 1}]'),
            "public row": FakeGh([], raw=public),
            "other owner": FakeGh(["zz-fake-a"], owner="someone-else"),
            "no end": FakeGh([f"zz-fake-{number}" for number in range(pub.PAGE_SIZE * pub.MAX_REPOSITORY_PAGES)]),
        }
        for name, gh in cases.items():
            with self.assertRaises(pub.PublishError, msg=name):
                pub.Rules.load(self.rules_file, gh)


class BotsTest(unittest.TestCase):
    """The file that names the bots, and how an account is held against it."""

    def test_the_file_of_this_repository_names_the_two_bots_apart(self) -> None:
        text = (ROOT / BOTS_FILE).read_text(encoding="utf-8")
        bots = pub.Bots.read(MAIN, text)
        self.assertEqual((bots.commit, bots.login("claude"), bots.login("codex")), (MAIN, LOGIN, CODEX_LOGIN))
        named = json.loads(text)["bots"]
        self.assertEqual(sorted(named), sorted(pub.MERGE_APPROVERS))
        for agent, one in named.items():
            self.assertEqual(bots.account(one), bots.login(agent))
        # The stand-in GitHub of these tests names the bots by other ids, so a run that read this file would show.
        self.assertFalse({one["id"] for one in named.values()} & {CLAUDE_UID, CODEX_UID})

    def test_an_account_is_a_bot_only_by_its_login_and_its_id_together(self) -> None:
        bots = pub.Bots.read(MAIN, json.dumps({"version": 1, "bots": {"claude": {"login": LOGIN, "id": CLAUDE_UID}, "codex": {"login": CODEX_LOGIN, "id": CODEX_UID}}}))
        self.assertEqual(bots.account({"login": LOGIN, "id": CLAUDE_UID, "type": "Bot"}), LOGIN)
        self.assertEqual(bots.account({"login": CODEX_LOGIN, "id": CODEX_UID}), CODEX_LOGIN)
        self.assertEqual(bots.account({"login": "someone-else", "id": 5}), "someone-else")
        for half in (
            {"login": LOGIN, "id": 5},
            {"login": LOGIN, "id": CODEX_UID},
            {"login": CODEX_LOGIN, "id": CLAUDE_UID},
            {"login": "someone-else", "id": CLAUDE_UID},
            {"login": LOGIN.upper(), "id": CLAUDE_UID},
        ):
            with self.assertRaises(pub.PublishError) as stop:
                bots.account(half)
            self.assertIn("carries the login of a bot or its account id, but not both", str(stop.exception))
        # An account that lacks either names nobody. It is not taken for a bot, and not for somebody else.
        for nobody in (None, "x", {}, {"login": LOGIN}, {"id": CLAUDE_UID}, {"login": LOGIN, "id": None}, {"login": LOGIN, "id": str(CLAUDE_UID)}, {"login": LOGIN, "id": True}, {"login": " ", "id": CLAUDE_UID}):
            self.assertIsNone(bots.account(nobody), nobody)
        with self.assertRaises(pub.PublishError):
            bots.login("coordinator")


class RequestTest(unittest.TestCase):
    def test_every_string_of_a_request_has_its_own_place(self) -> None:
        body = {
            "body": "summary",
            "comments": [{"path": "a.md", "line": 3, "body": "one"}, {"path": "a.md", "line": 3, "body": "two"}],
            "came from outside": "value",
        }
        request = pub.make_request(1, "codex", "POST", "/pulls/7/reviews", body)
        texts = list(request.texts())
        places = [place for place, _ in texts]
        self.assertEqual(len(places), len(set(places)))
        self.assertIn(("$.comments[0].body", "one"), texts)
        self.assertIn(("$.comments[1].body", "two"), texts)
        self.assertIn(("$.<key 2>", "value"), texts)
        self.assertIn(("$ key 2", "came from outside"), texts)
        self.assertNotIn("came from outside", " ".join(places))
        self.assertEqual(texts[0][0], "request path")

    def test_the_digest_covers_app_method_path_and_bytes(self) -> None:
        one = pub.make_request(1, "claude", "POST", "/issues/5/comments", {"body": "글"})
        others = (
            dataclasses.replace(one, agent="codex"),
            dataclasses.replace(one, method="PATCH"),
            dataclasses.replace(one, path=one.path.replace("/5/", "/6/")),
            dataclasses.replace(one, data=one.data + b" "),
        )
        self.assertEqual(len({one.digest, *(other.digest for other in others)}), 5)
        self.assertEqual(one.digest, dataclasses.replace(one, seq=9, kind="comment").digest)


class CheckTest(PublishCase):
    def test_a_caught_text_in_any_of_the_five_places_stops_before_the_first_request(self) -> None:
        for place in ("summary", "first", "second", "reply_a", "reply_b"):
            for sample in (CATEGORY_SAMPLE, TOKEN_SAMPLE):
                with self.assertRaises(pub.Blocked) as caught:
                    self.review(self.spec(**{place: f"괜찮은 줄\n{sample}"}))
                self.assertEqual(self.hub.requests, [], place)
                self.assertFalse(self.record.exists(), place)
                self.assertNotIn(sample, shown(caught.exception), place)
                self.assertEqual({one.lines for one in caught.exception.findings}, {(2,)}, place)

    def test_the_check_of_the_requests_covers_the_same_five_places(self) -> None:
        # The check before any lookup is one net; this is the second one, on the bytes that leave.
        for index in range(5):
            texts = ["요약", "첫 의견", "둘째 의견", "답 하나", "답 둘"]
            texts[index] = CATEGORY_SAMPLE
            review = {"body": texts[0], "event": "COMMENT", "commit_id": "a" * 40}
            review["comments"] = [{"path": "a.md", "line": 4, "side": "RIGHT", "body": text} for text in texts[1:3]]
            requests = [
                pub.make_request(seq, "codex", "POST", "/pulls/7/comments/501/replies", {"body": text}, kind="reply", target=7, parent=501)
                for seq, text in enumerate(texts[3:], 1)
            ]
            requests.append(pub.make_request(3, "codex", "POST", "/pulls/7/reviews", review, kind="review", target=7))
            publisher = self.publisher()
            with self.assertRaises(pub.Blocked) as caught:
                publisher.check(requests)
            self.assertEqual(len(caught.exception.findings), 1, index)
            for request in requests:
                with self.assertRaises(pub.PublishError):
                    publisher.send(request)
        self.assertEqual(self.hub.requests, [])

    def test_everything_that_is_sent_was_checked_and_both_comments_on_one_line_leave(self) -> None:
        seen: list[str] = []
        real = self.rules.scan

        def watching(items: Any) -> Any:
            items = list(items)
            seen.extend(item.text for item in items)
            return real(items)

        self.rules.scan = watching  # type: ignore[method-assign]
        report = self.review()
        writes = self.sent_writes()
        self.assertEqual([re.sub(r".*/", "", one["path"]) for one in writes], ["replies", "replies", "reviews"])
        for one in writes:
            for _, text in pub._strings(one["body"]):
                self.assertIn(text, seen)
        review = writes[-1]["body"]
        self.assertEqual([comment["body"] for comment in review["comments"]], ["첫 의견", "둘째 의견"])
        self.assertNotIn("start_line", review["comments"][0])
        self.assertEqual([one["result"] for one in report["sent"]], ["sent", "sent", "sent"])
        self.assertEqual([one["body"] for one in self.hub.review_comments], ["답 하나", "답 둘"])

    def test_a_dry_run_runs_the_same_checks_and_sends_nothing(self) -> None:
        report = self.review(dry_run=True)
        self.assertEqual((report["dry_run"], report["requests"]), (True, 3))
        self.assertNotIn("sent", report)
        self.assertEqual(self.sent_writes(), [])
        self.assertFalse(self.record.exists())
        with self.assertRaises(pub.Blocked):
            self.review(self.spec(second=CATEGORY_SAMPLE), dry_run=True)
        publisher = self.publisher(dry_run=True)
        checked = pub.make_request(1, "codex", "POST", "/issues/1/comments", {"body": "글"})
        publisher.check([checked])
        with self.assertRaises(pub.PublishError) as caught:
            publisher.send(checked)
        self.assertIn("dry run", str(caught.exception))
        self.assertEqual(self.sent_writes(), [])

    def test_a_request_changed_after_the_check_is_not_sent(self) -> None:
        publisher = self.publisher()
        checked = pub.make_request(1, "claude", "POST", "/issues/5/comments", {"body": "검사한 글"}, kind="comment", target=5)
        publisher.check([checked])
        changed = (
            dataclasses.replace(checked, data=json.dumps({"body": "바꾼 글"}).encode("utf-8")),
            dataclasses.replace(checked, path=checked.path.replace("/5/", "/6/")),
            dataclasses.replace(checked, agent="codex"),
            dataclasses.replace(checked, method="PATCH"),
        )
        for request in changed:
            with self.assertRaises(pub.PublishError) as caught:
                publisher.send(request)
            self.assertIn("was not checked", str(caught.exception))
        self.assertEqual(self.sent_writes(), [])
        publisher.send(checked)
        self.assertEqual([one["raw"] for one in self.sent_writes()], [checked.data])

    def test_a_request_that_another_run_checked_is_not_sent(self) -> None:
        request = pub.make_request(1, "claude", "POST", "/issues/5/comments", {"body": "글"})
        self.publisher().check([request])
        with self.assertRaises(pub.PublishError):
            self.publisher().send(request)
        self.assertEqual(self.sent_writes(), [])

    def test_commit_hashes_become_links_and_other_values_stay(self) -> None:
        known = next(iter(self.hub.commits))
        pub.post_comment(self.publisher(), "claude", 5, f"고친 커밋은 `{known[:9]}`이고 `deadbeef1`은 커밋이 아니다\n", self.record)
        body = self.hub.issue_comments[0]["body"]
        self.assertIn(f"[{known[:7]}](https://github.com/{app.REPO}/commit/{known})", body)
        self.assertIn("`deadbeef1`", body)
        self.assertFalse(body.endswith("\n"))

    def test_a_failed_commit_lookup_stops_everything_and_does_not_repeat_the_value(self) -> None:
        self.hub.commit_status = 500
        with self.assertRaises(pub.PublishError) as caught:
            pub.post_comment(self.publisher(), "claude", 5, "커밋 `abcdef123`", self.record)
        self.assertNotIn("abcdef123", str(caught.exception))
        self.assertEqual(self.sent_writes(), [])
        self.assertFalse(self.record.exists())

    def test_caught_input_is_stopped_before_any_lookup(self) -> None:
        with self.assertRaises(pub.Blocked):
            pub.post_comment(self.publisher(), "claude", 5, f"{CATEGORY_SAMPLE} `abcdef123`", self.record)
        self.assertEqual(self.hub.requests, [])

    def test_a_lookup_is_checked_by_its_value_and_its_path_before_it_leaves(self) -> None:
        text = "고친 커밋은 `abcdef123`이다"
        for pattern, place in ((r"^abcdef123$", "lookup value 1"), (r"/commits/abcdef123", "lookup path")):
            self.write_rules(categories={"lookup": [pattern]})
            self.rules = pub.Rules.load(self.rules_file, self.gh)
            self.assertEqual(self.rules.scan([pub.Item(1, "text", text)]), [], pattern)
            with self.assertRaises(pub.Blocked) as caught:
                pub.post_comment(self.publisher(), "claude", 5, text, self.record)
            self.assertEqual([one.place for one in caught.exception.findings], [place])
            self.assertNotIn("abcdef123", shown(caught.exception))
            self.assertEqual(self.hub.requests, [], pattern)
            self.assertFalse(self.record.exists())

    def test_a_list_is_read_only_through_a_checked_path(self) -> None:
        self.write_rules(categories={"lookup": [r"/pulls/7/comments\?per_page"]})
        self.rules = pub.Rules.load(self.rules_file, self.gh)
        with self.assertRaises(pub.Blocked) as caught:
            pub.post_replies(self.publisher(), "claude", 7, [{"comment_id": 501, "body": "답"}], self.record)
        self.assertEqual([one.place for one in caught.exception.findings], ["lookup path"])
        # The list that was caught is not asked for, and nothing is written.
        self.assertEqual([r for r in self.hub.requests if "/pulls/7/comments" in r["path"]], [])
        self.assertEqual(self.sent_writes(), [])


class ResumeTest(PublishCase):
    REPLIES = [{"comment_id": 501, "body": "첫 답"}, {"comment_id": 502, "body": "둘째 답"}, {"comment_id": 503, "body": "셋째 답"}]

    def replies(self, replies: Any = None, resend: Any = (), pr: int = 7) -> dict[str, Any]:
        return pub.post_replies(self.publisher(), "claude", pr, replies or self.REPLIES, self.record, resend)

    def bodies(self) -> list[str]:
        return [row["body"] for row in self.hub.review_comments]

    def test_a_refused_reply_is_sent_on_the_next_run_and_nothing_goes_twice(self) -> None:
        self.hub.trouble[2] = "refused"
        with self.assertRaises(pub.Refused):
            self.replies()
        self.assertEqual(self.bodies(), ["첫 답"])
        report = self.replies()
        self.assertEqual(self.bodies(), ["첫 답", "둘째 답", "셋째 답"])
        self.assertEqual([one["result"] for one in report["sent"]], ["already sent", "sent", "sent"])

    def test_a_reply_whose_answer_was_lost_is_found_and_not_sent_again(self) -> None:
        self.hub.trouble[2] = "lost"
        with self.assertRaises(pub.PublishError):
            self.replies()
        self.assertEqual(self.bodies(), ["첫 답", "둘째 답"])
        report = self.replies()
        self.assertEqual([one["result"] for one in report["sent"]], ["already sent", "found on GitHub", "sent"])
        self.assertEqual(self.bodies(), ["첫 답", "둘째 답", "셋째 답"])
        self.assertEqual([one["github_id"] for one in report["sent"]], [row["id"] for row in self.hub.review_comments])
        kept = self.record.read_text(encoding="utf-8")
        for body in self.bodies():
            self.assertNotIn(body, kept)

    def test_a_post_is_the_apps_own_only_by_its_login_and_its_account_id_together(self) -> None:
        half = "carries the login of a bot or its account id, but not both"
        for number, user in enumerate(({"login": LOGIN, "id": 999999}, {"login": "someone-else[bot]", "id": CLAUDE_UID})):
            with self.subTest(user=user):
                self.hub = Hub()
                self.record = self.tmp / f"half-{number}.posted.json"
                self.hub.trouble[2] = "lost"
                with self.assertRaises(pub.PublishError):
                    self.replies()
                # The reply is there under the login of this app with another id, or under its id with another login.
                own = self.hub.review_comments[1]["user"]
                self.assertEqual(own, {"login": LOGIN, "id": CLAUDE_UID})
                self.hub.review_comments[1]["user"] = user
                with self.assertRaises(pub.PublishError) as stop:
                    self.replies()
                self.assertNotIsInstance(stop.exception, pub.Unknown)
                self.assertIn(half, str(stop.exception))
                self.assertEqual(self.bodies(), ["첫 답", "둘째 답"])
                # An author without an id is not told to be this app: the reply is not taken for its own, and is not sent again.
                self.hub.review_comments[1]["user"] = {"login": LOGIN}
                with self.assertRaises(pub.Unknown) as caught:
                    self.replies()
                self.assertIn("0 matching posts", str(caught.exception))
                self.assertEqual(self.bodies(), ["첫 답", "둘째 답"])
                self.hub.review_comments[1]["user"] = own
                report = self.replies()
                self.assertEqual([one["result"] for one in report["sent"]], ["already sent", "found on GitHub", "sent"])
        # A comment on an issue has no pull request to read: who the bots are is asked only when a post has to be found.
        self.hub = Hub()
        self.record = self.tmp / "comment.posted.json"
        self.hub.trouble[1] = "lost"
        with self.assertRaises(pub.PublishError):
            pub.post_comment(self.publisher(), "claude", 12, "글", self.record)
        self.assertEqual(self.hub.sent("GET", r".*/git/ref/heads/main"), [])
        self.hub.issue_comments[0]["user"] = {"login": LOGIN, "id": 999999}
        with self.assertRaises(pub.PublishError) as stop:
            pub.post_comment(self.publisher(), "claude", 12, "글", self.record)
        self.assertIn(half, str(stop.exception))
        self.hub.issue_comments[0]["user"] = self.hub.user(LOGIN)
        self.hub.named = None
        with self.assertRaises(pub.PublishError) as stop:
            pub.post_comment(self.publisher(), "claude", 12, "글", self.record)
        self.assertIn("the file that names the bots is not in the commit main stands on", str(stop.exception))
        self.hub = Hub()
        self.hub.trouble[1] = "lost"
        self.record = self.tmp / "comment-again.posted.json"
        with self.assertRaises(pub.PublishError):
            pub.post_comment(self.publisher(), "claude", 12, "글", self.record)
        report = pub.post_comment(self.publisher(), "claude", 12, "글", self.record)
        self.assertEqual([one["result"] for one in report["sent"]], ["found on GitHub"])
        self.assertEqual(len(self.hub.issue_comments), 1)
        self.assertEqual(len(self.hub.sent("GET", r".*/contents/" + re.escape(BOTS_FILE) + r"\?ref=" + MAIN)), 1)

    def test_a_reply_that_may_not_have_arrived_waits_until_it_is_named(self) -> None:
        for what in ("down", "server error"):
            self.hub = Hub()
            self.record = self.tmp / f"{what}.posted.json"
            self.hub.trouble[2] = what
            with self.assertRaises(pub.PublishError):
                self.replies()
            with self.assertRaises(pub.Unknown) as caught:
                self.replies()
            self.assertIn("0 matching posts", str(caught.exception))
            self.assertIn("--resend 2", str(caught.exception))
            self.assertEqual(self.bodies(), ["첫 답"], what)
            self.replies(resend=[2])
            self.assertEqual(self.bodies(), ["첫 답", "둘째 답", "셋째 답"], what)

    def test_a_post_counts_as_sent_only_when_the_answer_shows_it_as_sent(self) -> None:
        for what in ("no id", "changed"):
            self.hub = Hub()
            self.record = self.tmp / f"{what}.posted.json"
            self.hub.trouble[1] = what
            with self.assertRaises(pub.Unknown) as caught:
                self.replies()
            self.assertIn("does not show the post as it was sent", str(caught.exception))
            kept = json.loads(self.record.read_text(encoding="utf-8"))["requests"]
            self.assertEqual([(one["seq"], one["state"], one["github_id"]) for one in kept], [(1, "sending", None)], what)
            self.assertEqual(len(self.hub.review_comments), 1, what)
        # A post that is there as it was sent is found by the next run.
        self.hub = Hub()
        self.record = self.tmp / "found.posted.json"
        self.hub.trouble[1] = "no id"
        with self.assertRaises(pub.Unknown):
            self.replies()
        report = self.replies()
        self.assertEqual([one["result"] for one in report["sent"]], ["found on GitHub", "sent", "sent"])
        self.assertEqual([one["github_id"] for one in report["sent"]], [row["id"] for row in self.hub.review_comments])
        # A post that GitHub stored with another text is not taken for it and nothing follows it.
        self.hub = Hub()
        self.record = self.tmp / "other.posted.json"
        self.hub.trouble[1] = "changed"
        with self.assertRaises(pub.Unknown):
            self.replies()
        with self.assertRaises(pub.Unknown) as caught:
            self.replies()
        self.assertIn("0 matching posts", str(caught.exception))
        self.assertEqual(self.bodies(), ["첫 답 (changed)"])

    def test_a_post_without_an_id_never_stands_for_two_requests(self) -> None:
        twice = [{"comment_id": 501, "body": "확인했다"}, {"comment_id": 501, "body": "확인했다"}]
        self.hub.trouble = {1: "no id", 2: "down"}
        with self.assertRaises(pub.Unknown):
            self.replies(twice)
        self.assertEqual(len(self.hub.review_comments), 1)
        with self.assertRaises(pub.PublishError):
            self.replies(twice)
        with self.assertRaises(pub.Unknown) as caught:
            self.replies(twice)
        self.assertIn("0 matching posts", str(caught.exception))
        self.assertIn("--resend 2", str(caught.exception))
        self.assertEqual(len(self.hub.review_comments), 1)
        report = self.replies(twice, resend=[2])
        self.assertEqual([one["github_id"] for one in report["sent"]], [row["id"] for row in self.hub.review_comments])
        self.assertEqual(len({row["id"] for row in self.hub.review_comments}), 2)

    def test_the_record_takes_a_post_as_sent_only_with_its_id(self) -> None:
        record = pub.Record(self.record, {"kind": "replies", "agent": "claude", "target": 7})
        reply = pub.make_request(1, "claude", "POST", "/pulls/7/comments/501/replies", {"body": "답"}, kind="reply", target=7, parent=501)
        record.mark_sending(reply)
        with self.assertRaises(pub.PublishError):
            record.mark_sent(reply, 1001, None)  # Nothing says yet which posts were there before the job.
        record.set_baseline({"reply": 1000})
        for bad in (None, 0, -3, True, "1001", 10.0, 1000, 999):
            record.mark_sending(reply)
            with self.assertRaises(pub.PublishError, msg=repr(bad)):
                record.mark_sent(reply, bad, None)
            self.assertEqual(record.entry(1)["state"], "sending")
            self.assertEqual(record.claimed("reply", 2), set())
        self.assertEqual(record.mark_sent(reply, 1001, None)["state"], "sent")
        self.assertEqual(record.claimed("reply", 2), {1001})
        # The id of one request is never recorded for another one.
        second = pub.make_request(2, "claude", "POST", "/pulls/7/comments/501/replies", {"body": "답"}, kind="reply", target=7, parent=501)
        record.mark_sending(second)
        with self.assertRaises(pub.PublishError):
            record.mark_sent(second, 1001, None)
        self.assertEqual(record.entry(2)["state"], "sending")
        self.assertEqual(record.mark_sent(second, 1002, None)["state"], "sent")
        for odd in ({"reply": True}, {"reply": -1}, {"reply": "1000"}, {}):
            record.set_baseline(odd)
            self.assertFalse(record.is_new(second, 5000), odd)
        record.set_baseline({"reply": 0})
        self.assertTrue(record.is_new(second, 1))
        self.assertFalse(record.is_new(second, True))
        for bad in (None, 0, -3, True, "1", 1.0):
            self.assertFalse(pub._is_id(bad), repr(bad))
        self.assertTrue(pub._is_id(1))
        # A write that returns no post, such as removing a label, has no id to give.
        plain = pub.make_request(3, "claude", "DELETE", "/issues/9/labels/bug")
        record.mark_sending(plain)
        self.assertEqual(record.mark_sent(plain, None, None)["state"], "sent")

    def test_an_answer_that_repeats_another_post_does_not_count_as_sent(self) -> None:
        twice = [{"comment_id": 501, "body": "확인했다"}, {"comment_id": 501, "body": "확인했다"}]
        self.hub.trouble[2] = "echo"
        with self.assertRaises(pub.Unknown) as caught:
            self.replies(twice)
        self.assertIn("does not show the post as it was sent", str(caught.exception))
        kept = json.loads(self.record.read_text(encoding="utf-8"))["requests"]
        self.assertEqual([(one["seq"], one["state"]) for one in kept], [(1, "sent"), (2, "sending")])
        self.assertIsNone(kept[1]["github_id"])
        self.assertEqual(len(self.hub.review_comments), 1)
        with self.assertRaises(pub.Unknown) as caught:
            self.replies(twice)
        self.assertIn("0 matching posts", str(caught.exception))
        report = self.replies(twice, resend=[2])
        self.assertEqual([one["github_id"] for one in report["sent"]], [row["id"] for row in self.hub.review_comments])
        self.assertEqual(len({row["id"] for row in self.hub.review_comments}), 2)

    def test_an_answer_that_names_a_post_from_before_the_job_does_not_count_as_sent(self) -> None:
        self.hub.seed_reply(7, 501, "첫 답")
        self.hub.trouble[1] = "echo"
        with self.assertRaises(pub.Unknown):
            self.replies()
        kept = json.loads(self.record.read_text(encoding="utf-8"))["requests"]
        self.assertEqual([(one["seq"], one["state"], one["github_id"]) for one in kept], [(1, "sending", None)])
        self.assertEqual(len(self.hub.review_comments), 1)

    def test_a_list_with_a_post_that_has_no_id_starts_no_job(self) -> None:
        old = self.hub.seed_reply(7, 501, "첫 답")
        self.hub.blank_lists = 1
        with self.assertRaises(pub.PublishError) as caught:
            self.replies()
        self.assertNotIsInstance(caught.exception, pub.Unknown)
        self.assertIn("without an id", str(caught.exception))
        self.assertEqual(self.sent_writes(), [])
        if self.record.exists():
            self.assertIsNone(json.loads(self.record.read_text(encoding="utf-8"))["baseline"])
        # With a whole list the old post is the starting point and is never taken for a new one.
        self.hub.trouble[1] = "down"
        with self.assertRaises(pub.PublishError):
            self.replies()
        self.assertEqual(json.loads(self.record.read_text(encoding="utf-8"))["baseline"], {"reply": old["id"]})
        with self.assertRaises(pub.Unknown) as caught:
            self.replies()
        self.assertIn("0 matching posts", str(caught.exception))
        self.assertEqual(len(self.hub.review_comments), 1)

    def test_a_list_with_a_post_that_has_no_id_settles_nothing_on_a_later_run(self) -> None:
        self.hub.trouble[1] = "lost"
        with self.assertRaises(pub.PublishError):
            self.replies()
        self.hub.blank_lists = 1
        with self.assertRaises(pub.PublishError) as caught:
            self.replies()
        self.assertIn("without an id", str(caught.exception))
        kept = json.loads(self.record.read_text(encoding="utf-8"))["requests"]
        self.assertEqual([(one["seq"], one["state"]) for one in kept], [(1, "sending")])
        self.assertEqual(len(self.hub.review_comments), 1)
        report = self.replies()
        self.assertEqual([one["result"] for one in report["sent"]], ["found on GitHub", "sent", "sent"])

    def test_a_record_without_a_starting_point_sends_nothing(self) -> None:
        job = {"kind": "replies", "agent": "claude", "target": 7}
        self.record.write_text(json.dumps({"version": pub.RECORD_VERSION, "job": job, "baseline": {}, "requests": []}), encoding="utf-8")
        with self.assertRaises(pub.PublishError) as caught:
            self.replies()
        self.assertIn("before the job", str(caught.exception))
        self.assertEqual(self.sent_writes(), [])

    def test_a_starting_point_that_is_not_a_count_sends_nothing_even_when_resent(self) -> None:
        job = {"kind": "replies", "agent": "claude", "target": 7}
        broken: list[Any] = [None, {"reply": None}, {"reply": False}, {"reply": True}, {"reply": 1.0}, {"reply": "0"}, {"reply": -1}, [], "reply"]
        for baseline in broken:
            kept = json.dumps({"version": pub.RECORD_VERSION, "job": job, "baseline": baseline, "requests": []})
            self.record.write_text(kept, encoding="utf-8")
            for resend in ((), (1,)):
                with self.assertRaises(pub.PublishError) as caught:
                    self.replies(resend=resend)
                self.assertIn("before the job", str(caught.exception))
                self.assertEqual(self.sent_writes(), [], baseline)
                self.assertEqual(self.record.read_text(encoding="utf-8"), kept, baseline)
        # A record file without the key at all is no new job either.
        kept = json.dumps({"version": pub.RECORD_VERSION, "job": job, "requests": []})
        self.record.write_text(kept, encoding="utf-8")
        with self.assertRaises(pub.PublishError):
            self.replies()
        self.assertEqual((self.sent_writes(), self.record.read_text(encoding="utf-8")), ([], kept))
        for value, usable in ((0, True), (7, True), (None, False), (-1, False), (True, False), (False, False), (1.0, False), ("0", False)):
            self.assertIs(pub._is_floor(value), usable, value)

    def test_nothing_before_the_job_is_a_starting_point_too(self) -> None:
        job = {"kind": "replies", "agent": "claude", "target": 7}
        self.record.write_text(json.dumps({"version": pub.RECORD_VERSION, "job": job, "baseline": {"reply": 0}, "requests": []}), encoding="utf-8")
        report = self.replies()
        self.assertEqual([one["result"] for one in report["sent"]], ["sent", "sent", "sent"])
        self.assertEqual(self.bodies(), ["첫 답", "둘째 답", "셋째 답"])

    def test_a_comment_record_with_a_broken_starting_point_sends_nothing(self) -> None:
        job = {"kind": "comment", "agent": "claude", "target": 7}
        for baseline in (None, {"comment": None}, {"comment": False}, {"reply": 0}):
            kept = json.dumps({"version": pub.RECORD_VERSION, "job": job, "baseline": baseline, "requests": []})
            self.record.write_text(kept, encoding="utf-8")
            with self.assertRaises(pub.PublishError) as caught:
                pub.post_comment(self.publisher(), "claude", 7, "글", self.record)
            self.assertIn("before the job", str(caught.exception))
            self.assertEqual((self.sent_writes(), self.record.read_text(encoding="utf-8")), ([], kept), baseline)

    def test_the_same_words_posted_by_the_other_app_are_not_taken_for_this_one(self) -> None:
        self.hub.trouble[1] = "down"
        with self.assertRaises(pub.PublishError):
            self.replies()
        pub.post_replies(self.publisher(), "codex", 7, self.REPLIES[:1], self.tmp / "other.posted.json")
        self.assertEqual([row["user"]["login"] for row in self.hub.review_comments], [CODEX_LOGIN])
        self.assertEqual([row["in_reply_to_id"] for row in self.hub.review_comments], [501])
        self.assertEqual(self.bodies(), ["첫 답"])
        with self.assertRaises(pub.Unknown) as caught:
            self.replies()
        self.assertIn("0 matching posts", str(caught.exception))
        self.assertEqual(len(self.hub.review_comments), 1)

    def test_each_app_writes_with_credentials_of_its_own(self) -> None:
        self.replies(self.REPLIES[:1])
        pub.post_replies(self.publisher(), "codex", 7, self.REPLIES[:1], self.tmp / "other.posted.json")
        self.assertEqual([row["user"]["login"] for row in self.hub.review_comments], [LOGIN, CODEX_LOGIN])
        writes = [one["auth"] for one in self.sent_writes()]
        self.assertEqual(writes, [f"Bearer {support.TOKEN}", f"Bearer {CODEX_TOKEN}"])

    def test_the_same_words_in_two_threads_are_two_posts(self) -> None:
        same = [{"comment_id": 501, "body": "해결을 확인했다"}, {"comment_id": 502, "body": "해결을 확인했다"}]
        self.hub.trouble[2] = "lost"
        with self.assertRaises(pub.PublishError):
            self.replies(same)
        report = self.replies(same)
        self.assertEqual([row["in_reply_to_id"] for row in self.hub.review_comments], [501, 502])
        self.assertEqual(report["sent"][1]["result"], "found on GitHub")
        self.assertEqual(report["sent"][1]["github_id"], self.hub.review_comments[1]["id"])

    def test_the_same_words_twice_in_one_thread_are_told_apart(self) -> None:
        twice = [{"comment_id": 501, "body": "확인했다"}, {"comment_id": 501, "body": "확인했다"}]
        self.hub.trouble[2] = "lost"
        with self.assertRaises(pub.PublishError):
            self.replies(twice)
        report = self.replies(twice)
        self.assertEqual(len(self.hub.review_comments), 2)
        self.assertEqual([one["github_id"] for one in report["sent"]], [row["id"] for row in self.hub.review_comments])

    def test_an_older_post_with_the_same_words_is_not_taken_for_this_one(self) -> None:
        self.hub.seed_reply(7, 501, "첫 답")
        self.hub.trouble[1] = "down"
        with self.assertRaises(pub.PublishError):
            self.replies()
        with self.assertRaises(pub.Unknown) as caught:
            self.replies()
        self.assertIn("0 matching posts", str(caught.exception))
        self.assertEqual(len(self.hub.review_comments), 1)

    def test_two_matching_posts_stop_the_run(self) -> None:
        self.hub.trouble[1] = "lost"
        with self.assertRaises(pub.PublishError):
            self.replies()
        self.hub.seed_reply(7, 501, "첫 답")
        with self.assertRaises(pub.Unknown) as caught:
            self.replies()
        self.assertIn("2 matching posts", str(caught.exception))
        self.assertEqual(len(self.hub.review_comments), 2)

    def test_a_post_by_someone_else_or_in_another_thread_does_not_count(self) -> None:
        self.hub.trouble[1] = "down"
        with self.assertRaises(pub.PublishError):
            self.replies()
        self.hub.seed_reply(7, 501, "첫 답", login="someone-else")
        self.hub.seed_reply(7, 999, "첫 답")
        self.hub.seed_reply(8, 501, "첫 답")
        with self.assertRaises(pub.Unknown) as caught:
            self.replies()
        self.assertIn("0 matching posts", str(caught.exception))

    def test_changed_input_does_not_ride_on_an_old_record(self) -> None:
        self.hub.trouble[2] = "refused"
        with self.assertRaises(pub.Refused):
            self.replies()
        before = len(self.sent_writes())
        changed = [dict(self.REPLIES[0], body="첫 답을 고쳤다")] + self.REPLIES[1:]
        with self.assertRaises(pub.PublishError) as caught:
            self.replies(changed)
        self.assertIn("not the one in the record", str(caught.exception))
        self.assertEqual(len(self.sent_writes()), before)

    def test_a_sent_request_is_not_sent_twice_and_a_record_serves_one_job(self) -> None:
        self.replies()
        with self.assertRaises(pub.PublishError) as caught:
            self.replies(resend=[1])
        self.assertIn("not sent twice", str(caught.exception))
        others = (
            lambda: self.replies(pr=8),
            lambda: pub.post_comment(self.publisher(), "claude", 7, "글", self.record),
            lambda: pub.post_replies(self.publisher(), "codex", 7, self.REPLIES, self.record),
        )
        for other in others:
            with self.assertRaises(pub.PublishError) as caught:
                other()
            self.assertIn("belongs to another job", str(caught.exception))
        self.assertEqual(len(self.hub.review_comments), 3)
        self.assertEqual(self.hub.issue_comments, [])

    def test_sending_needs_a_record_and_a_broken_record_stops_it(self) -> None:
        with self.assertRaises(pub.PublishError):
            pub.post_replies(self.publisher(), "claude", 7, self.REPLIES, None)
        self.record.write_text("{", encoding="utf-8")
        with self.assertRaises(pub.PublishError):
            self.replies()
        self.assertEqual(self.sent_writes(), [])

    def test_a_long_thread_list_is_read_to_its_end_before_a_post_is_adopted(self) -> None:
        for number in range(pub.PAGE_SIZE + 20):
            self.hub.seed_reply(7, 400, f"예전 답 {number}", login="someone-else")
        self.hub.trouble[1] = "lost"
        with self.assertRaises(pub.PublishError):
            self.replies()
        report = self.replies()
        self.assertEqual(report["sent"][0]["result"], "found on GitHub")
        self.assertEqual(len([row for row in self.hub.review_comments if row["user"]["login"] == LOGIN]), 3)


class ReviewTest(PublishCase):
    def test_the_verdict_waits_while_a_reply_is_unsettled(self) -> None:
        self.hub.trouble[2] = "down"
        with self.assertRaises(pub.PublishError):
            self.review()
        self.assertEqual(self.hub.reviews, [])
        with self.assertRaises(pub.Unknown):
            self.review()
        self.assertEqual(self.hub.reviews, [])
        report = self.review(resend=[2])
        self.assertEqual([one["state"] for one in self.hub.reviews], ["COMMENTED"])
        self.assertEqual([one["body"] for one in self.hub.review_comments], ["답 하나", "답 둘"])
        self.assertEqual([one["kind"] for one in report["sent"]], ["reply", "reply", "review"])

    def test_a_review_of_a_commit_that_is_not_the_head_sends_nothing(self) -> None:
        spec = self.spec()
        spec["commit_id"] = "c" * 40
        with self.assertRaises(pub.PublishError) as caught:
            self.review(spec)
        self.assertIn("not the head", str(caught.exception))
        self.assertEqual(self.sent_writes(), [])

    def test_the_head_is_compared_again_just_before_the_verdict(self) -> None:
        self.hub.move_head_at = 2
        with self.assertRaises(pub.PublishError) as caught:
            self.review()
        self.assertIn("moved to another commit", str(caught.exception))
        self.assertEqual(len(self.hub.review_comments), 2)
        self.assertEqual(self.hub.reviews, [])

    def test_a_record_of_a_review_serves_one_head(self) -> None:
        self.hub.move_head_at = 2
        with self.assertRaises(pub.PublishError):
            self.review()
        later = self.spec()
        self.assertEqual(later["commit_id"], "d" * 40)
        with self.assertRaises(pub.PublishError) as caught:
            self.review(later)
        self.assertIn("belongs to another job", str(caught.exception))
        self.assertEqual(self.hub.reviews, [])
        self.assertEqual(len(self.hub.review_comments), 2)
        self.record = self.tmp / "later.posted.json"
        report = self.review(later)
        self.assertEqual([one["result"] for one in report["sent"]], ["sent", "sent", "sent"])
        self.assertEqual([one["commit_id"] for one in self.hub.reviews], ["d" * 40])
        self.assertEqual(len(self.hub.review_comments), 4)

    def test_a_review_record_without_the_starting_point_of_the_verdict_sends_no_reply(self) -> None:
        job = {"kind": "review", "agent": "codex", "target": 7, "head": self.hub.head}
        for baseline in ({"reply": 0}, {"review": 0}, {}):
            kept = {"version": pub.RECORD_VERSION, "job": job, "baseline": baseline, "requests": []}
            self.record.write_text(json.dumps(kept), encoding="utf-8")
            with self.assertRaises(pub.PublishError) as caught:
                self.review()
            self.assertIn("before the job", str(caught.exception))
            self.assertEqual(self.sent_writes(), [], baseline)

    def test_a_review_record_with_a_broken_starting_point_sends_no_reply(self) -> None:
        job = {"kind": "review", "agent": "codex", "target": 7, "head": self.hub.head}
        broken: list[Any] = [None, {"reply": 0, "review": None}, {"reply": 0, "review": False}, {"reply": None, "review": 0}, {"reply": "0", "review": 0}]
        for baseline in broken:
            kept = json.dumps({"version": pub.RECORD_VERSION, "job": job, "baseline": baseline, "requests": []})
            self.record.write_text(kept, encoding="utf-8")
            for resend in ((), (1,), (3,)):
                with self.assertRaises(pub.PublishError) as caught:
                    self.review(resend=resend)
                self.assertIn("before the job", str(caught.exception))
                self.assertEqual(self.sent_writes(), [], baseline)
                self.assertEqual(self.record.read_text(encoding="utf-8"), kept, baseline)

    def test_a_verdict_whose_answer_was_lost_is_found_by_head_state_and_text(self) -> None:
        self.hub.trouble[3] = "lost"
        with self.assertRaises(pub.PublishError):
            self.review()
        self.assertEqual(len(self.hub.reviews), 1)
        report = self.review()
        self.assertEqual(len(self.hub.reviews), 1)
        self.assertEqual(report["sent"][-1]["result"], "found on GitHub")
        self.assertEqual(report["sent"][-1]["github_id"], self.hub.reviews[0]["id"])

    def test_a_review_with_another_verdict_is_not_taken_for_this_one(self) -> None:
        self.hub.trouble[3] = "down"
        with self.assertRaises(pub.PublishError):
            self.review()
        other = {"on": 7, "body": "요약", "state": "APPROVED", "commit_id": self.hub.head}
        self.hub.reviews.append(self.hub._row(other, CODEX_LOGIN))
        with self.assertRaises(pub.Unknown) as caught:
            self.review()
        self.assertIn("0 matching posts", str(caught.exception))

    def test_a_malformed_review_is_refused_before_any_request(self) -> None:
        def spoiled(change: Any) -> dict[str, Any]:
            spec = self.spec()
            change(spec)
            return spec

        cases = {
            "extra key": lambda spec: spec.update(extra=1),
            "event": lambda spec: spec.update(event="MERGE"),
            "short commit": lambda spec: spec.update(commit_id="abc1234"),
            "empty body": lambda spec: spec.update(body="  "),
            "comment without side": lambda spec: spec["comments"][0].pop("side"),
            "comment with extra key": lambda spec: spec["comments"][0].update(position=1),
            "reply with extra key": lambda spec: spec["thread_replies"][0].update(extra=1),
            "reply without body": lambda spec: spec["thread_replies"][0].update(body=""),
            "comments not a list": lambda spec: spec.update(comments={}),
        }
        for name, change in cases.items():
            with self.assertRaises(pub.PublishError, msg=name):
                self.review(spoiled(change))
        self.assertEqual(self.hub.requests, [])


FORMATS_ROOT = Path(pub.fmt.DEFAULT_ROOT)


def first_version() -> Any:
    """The definitions as they were while the first version was the only one."""
    return pub.fmt.Library([pub.fmt.Formats.load(FORMATS_ROOT / "v1")])


def twofold(tmp: Path, kind: str) -> Any:
    """Definitions whose second version reads `kind` as the first one does, so that one text follows both."""
    root = tmp / f"twofold-{kind}"
    shutil.copytree(FORMATS_ROOT, root)
    spec = json.loads((root / "v1" / f"{kind}.json").read_text(encoding="utf-8"))
    (root / "v2" / f"{kind}.json").write_text(json.dumps({**spec, "version": 2}, ensure_ascii=False), encoding="utf-8")
    return pub.fmt.Library.load(root)


class GateTest(PublishCase):
    """The formats as the commands hold texts to them, with the gate as it is."""

    REAL_GATE = True

    def setUp(self) -> None:
        super().setUp()
        self.jobs = 0

    def fresh(self) -> None:
        """Each run is a job of its own: the record of an earlier one must not answer for it."""
        self.jobs += 1
        self.record = self.tmp / f"job-{self.jobs}.posted.json"

    def start(self, name: str = "start.json") -> Path:
        path = self.tmp / name
        pub.start_review(self.publisher(), "codex", 7, path)
        return path

    def good(self, verdict: str = "의견", event: str = "COMMENT", **more: Any) -> dict[str, Any]:
        rows = more.pop("rows", (("R1", "충족"), ("R2", "충족")))
        spec: dict[str, Any] = {"body": summary(verdict, rows=rows), "event": event, "commit_id": self.hub.head, "comments": [], "thread_replies": []}
        spec.update(more)
        return spec

    def approval(self, **more: Any) -> dict[str, Any]:
        return self.good("승인", "APPROVE", **more)

    def at(self, line: int = 4, side: str = "RIGHT", path: str = "docs/a.md", body: Optional[str] = None, **more: Any) -> dict[str, Any]:
        return {"path": path, "line": line, "side": side, "body": inline() if body is None else body, **more}

    def judge(self, spec: dict[str, Any], start: Optional[Path] = None, dry_run: bool = True) -> dict[str, Any]:
        self.fresh()
        return pub.submit_review(self.publisher(dry_run), "codex", 7, spec, self.record, (), start)

    def answer(self, agent: str, replies: Any, start: Optional[Path] = None, dry_run: bool = True) -> dict[str, Any]:
        self.fresh()
        return pub.post_replies(self.publisher(dry_run), agent, 7, replies, self.record, (), start)

    def caught(self, run: Any) -> list[tuple[str, str]]:
        """The findings of a run the formats stop. Nothing may have been written by it."""
        sent = len(self.sent_writes())
        with self.assertRaises(pub.Misformed) as stop:
            run()
        self.assertEqual(len(self.sent_writes()), sent)
        self.assertIn("nothing was sent", str(stop.exception))
        return list(stop.exception.findings)

    def stopped(self, run: Any, saying: str) -> None:
        """A run that stops for another reason than a format. Nothing may have been written by it."""
        sent = len(self.sent_writes())
        with self.assertRaises(pub.PublishError) as stop:
            run()
        self.assertNotIsInstance(stop.exception, pub.Misformed)
        self.assertIn(saying, str(stop.exception))
        self.assertEqual(len(self.sent_writes()), sent)

    def thread(self, number: int = 501, must: bool = True, login: str = CODEX_LOGIN) -> int:
        self.hub.seed_root(7, number, inline(must=must), login)
        return number

    def lookups(self) -> list[str]:
        return [r["path"][len(f"/repos/{app.REPO}") :].split("?")[0] for r in self.hub.requests if r["method"] == "GET" and r["path"].startswith("/repos/")]

    # A review

    def test_a_review_that_follows_the_formats_leaves_with_facts_the_tool_read(self) -> None:
        start = self.start()
        report = self.judge(self.good(comments=[self.at()]), start, dry_run=False)
        self.assertEqual([one["result"] for one in report["sent"]], ["sent"])
        self.assertEqual([(one["state"], one["commit_id"]) for one in self.hub.reviews], [("COMMENTED", HEAD)])
        # What the texts were held against was read from GitHub in this run.
        for path in ("/pulls/7", "/pulls/7/comments", "/pulls/7/files", "/issues"):
            self.assertIn(path, self.lookups())
        # The caller has no place to hand in a fact of its own.
        for key, value in (("blocking", False), ("facts", {"blocking": False}), ("reviewed_head", HEAD), ("policies", {"R1": "필수"})):
            self.stopped(lambda: self.judge({**self.good(), key: value}, start), "keys that are not part of a review")

    def test_without_the_record_of_its_start_a_review_is_not_sent(self) -> None:
        missing = {("summary", "facts | facts_missing")}
        self.assertEqual(set(self.caught(lambda: self.judge(self.good()))), missing)
        self.assertEqual(set(self.caught(lambda: self.judge(self.good(), self.tmp / "none.json"))), missing)
        start = self.start()
        whole = json.loads(start.read_text(encoding="utf-8"))
        self.judge(self.good(), start)
        changes = (
            {"pr": 8},
            {"repo": app.REPO + "-fork"},
            {"version": pub.START_VERSION + 1},
            {"version": True},
            {"head": HEAD[:12]},
            {"body": "x"},
            {"policies": {}},
            {"policies": {"R1": 1}},
        )
        for number, change in enumerate(changes):
            other = self.tmp / f"other-{number}.json"
            other.write_text(json.dumps({**whole, **change}), encoding="utf-8")
            self.assertEqual(set(self.caught(lambda: self.judge(self.good(), other))), missing, change)
        for number, text in enumerate(("", "[]", "{", json.dumps({key: value for key, value in whole.items() if key != "head"}))):
            other = self.tmp / f"broken-{number}.json"
            other.write_text(text, encoding="utf-8")
            self.assertEqual(set(self.caught(lambda: self.judge(self.good(), other))), missing, text)

    def test_the_record_of_a_start_keeps_no_text_and_is_never_replaced(self) -> None:
        dry = pub.start_review(self.publisher(dry_run=True), "codex", 7, self.tmp / "dry.json")
        self.assertEqual((dry["dry_run"], dry["items"], dry["head"]), (True, 2, HEAD))
        self.assertFalse((self.tmp / "dry.json").exists())
        start = self.start()
        kept = json.loads(start.read_text(encoding="utf-8"))
        self.assertEqual(sorted(kept), ["body", "head", "policies", "pr", "repo", "version"])
        self.assertEqual((kept["version"], kept["repo"], kept["pr"], kept["head"]), (pub.START_VERSION, app.REPO, 7, HEAD))
        self.assertEqual(kept["policies"], {"R1": "필수", "R2": "이관 가능"})
        self.assertRegex(kept["body"], r"\A[0-9a-f]{64}\Z")
        for part in ("첫 항목", "시험용 변경"):
            self.assertNotIn(part, start.read_text(encoding="utf-8"))
        before = start.read_bytes()
        self.hub.head = "d" * 40
        self.stopped(lambda: pub.start_review(self.publisher(), "codex", 7, start), "there already")
        self.assertEqual(start.read_bytes(), before)
        # A body whose review request does not follow the format is not one a review can start on.
        self.hub.pull_body = "## 1. 목적\n\n검토 항목이 없는 글이다.\n"
        found = self.caught(lambda: pub.start_review(self.publisher(), "codex", 7, self.tmp / "free.json"))
        self.assertEqual({target for target, _ in found}, {"pull request body"})
        self.assertFalse((self.tmp / "free.json").exists())
        self.assertEqual(self.sent_writes(), [])

    def test_a_body_that_was_only_checked_off_is_the_body_the_review_started_with(self) -> None:
        start = self.start()
        self.hub.pull_body = PR_BODY.replace("- [ ] R1", "- [x] R1")
        self.assertNotEqual(self.hub.pull_body, PR_BODY)
        self.judge(self.good(), start, dry_run=False)
        self.assertEqual(len(self.hub.reviews), 1)
        for changed in (PR_BODY.replace("첫 항목을", "첫 항목만"), PR_BODY.replace("시험용", "다른"), PR_BODY + "\n덧붙인 줄\n", ""):
            self.assertNotEqual(changed, PR_BODY)
            self.hub.pull_body = changed
            self.stopped(lambda: self.judge(self.good(), start, dry_run=False), "not the one the review started with")
        self.assertEqual(len(self.hub.reviews), 1)

    def test_a_body_whose_boxes_left_the_format_is_not_the_body_the_review_started_with(self) -> None:
        start = self.start()
        # With its mark left out, a box reads like one that never had a mark. The format tells the two apart.
        for changed in (PR_BODY.replace("- [ ] R1", "- [] R1"), PR_BODY.replace("- [ ] R2", "- [] R2"), PR_BODY.replace("- [ ] R", "- [] R")):
            self.assertNotEqual(changed, PR_BODY)
            self.hub.pull_body = changed
            self.stopped(lambda: self.judge(self.good(), start, dry_run=False), "not the one the review started with")
            self.stopped(lambda: self.judge(self.approval(), start, dry_run=False), "not the one the review started with")
        # A record made by hand for a body that does not follow the format serves no review, whatever it lists.
        odd = PR_BODY + "\n- [] R9 | 필수 | 형식에 맞지 않는 줄\n"
        formats = pub._formats()
        found, fields = formats.read_body("pr_checklist", odd)
        self.assertTrue(found)
        whole = json.loads(start.read_text(encoding="utf-8"))
        self.assertEqual(fields.get("policies"), whole["policies"])
        made = self.tmp / "start-by-hand.json"
        made.write_text(json.dumps({**whole, "body": pub._body_digest(formats, odd)}), encoding="utf-8")
        self.hub.pull_body = odd
        self.stopped(lambda: self.judge(self.good(), made, dry_run=False), "not the one the review started with")
        self.assertEqual(self.hub.reviews, [])

    def test_the_record_of_the_start_lists_the_items_of_the_body_as_they_are(self) -> None:
        start = self.start()
        whole = json.loads(start.read_text(encoding="utf-8"))
        self.assertEqual(whole["policies"], {"R1": "필수", "R2": "이관 가능"})
        self.judge(self.good(), start)
        # Each record has the digest of the body as it is, and items that are not the body's.
        changes = (
            ({"R2": "이관 가능"}, (("R2", "충족"),)),
            ({"R1": "필수"}, (("R1", "충족"),)),
            ({"R1": "이관 가능", "R2": "이관 가능"}, (("R1", "충족"), ("R2", "충족"))),
            ({"R1": "필수", "R2": "필수"}, (("R1", "충족"), ("R2", "충족"))),
            ({"R1": "필수", "R2": "이관 가능", "R3": "이관 가능"}, (("R1", "충족"), ("R2", "충족"), ("R3", "충족"))),
        )
        for number, (policies, rows) in enumerate(changes):
            other = self.tmp / f"start-items-{number}.json"
            other.write_text(json.dumps({**whole, "policies": policies}), encoding="utf-8")
            for spec in (self.good(rows=rows), self.approval(rows=rows)):
                self.stopped(lambda: self.judge(spec, other, dry_run=False), "not the one the review started with")
        self.assertEqual(self.hub.reviews, [])
        # The same items in another order are the same items.
        other = self.tmp / "start-items-order.json"
        other.write_text(json.dumps({**whole, "policies": {"R2": "이관 가능", "R1": "필수"}}), encoding="utf-8")
        self.judge(self.good(), other, dry_run=False)
        self.assertEqual(len(self.hub.reviews), 1)

    def test_the_body_and_the_head_are_read_once_more_before_the_verdict(self) -> None:
        self.thread(must=False)
        self.hub.seed_reply(7, 501, answered())
        spec = self.good(thread_replies=[{"comment_id": 501, "body": settled()}])

        def body() -> None:
            self.hub.pull_body = PR_BODY.replace("첫 항목을", "첫 항목만")

        def boxes() -> None:
            self.hub.pull_body = PR_BODY.replace("- [ ] R1", "- [] R1")

        def head() -> None:
            self.hub.head = "d" * 40

        changed = "body changed after the review started"
        for number, (change, saying) in enumerate(((body, changed), (boxes, changed), (head, "moved to another commit"))):
            start = self.start(f"start-{number}.json")
            replies = len(self.hub.review_comments)
            self.hub.then[self.hub.writes + 1] = change
            self.fresh()
            with self.assertRaises(pub.PublishError) as stop:
                pub.submit_review(self.publisher(), "codex", 7, spec, self.record, (), start)
            self.assertIn(saying, str(stop.exception))
            self.assertIn("the verdict was not sent", str(stop.exception))
            # The reply had left, and the verdict stayed.
            self.assertEqual((len(self.hub.review_comments), self.hub.reviews), (replies + 1, []))
            self.hub.pull_body, self.hub.head = PR_BODY, HEAD

    def test_a_review_names_the_head_it_started_on(self) -> None:
        start = self.start()
        found = self.caught(lambda: self.judge(self.good(body=summary(head=OLDER)), start))
        self.assertEqual(found, [("summary", "facts | stale_head")])
        # The head moved after the start: the review that started on the old one does not serve the new one.
        self.hub.head = "d" * 40
        self.hub.pull_commits.append("d" * 40)
        later = self.good(body=summary(head="d" * 40))
        self.assertEqual(self.caught(lambda: self.judge(later, start)), [("summary", "facts | stale_head")])
        self.judge(later, self.start("again.json"))
        mixed = self.good(body=summary("승인", head="d" * 40), event="COMMENT")
        self.assertEqual(self.caught(lambda: self.judge(mixed, self.tmp / "again.json")), [("summary", "facts | event_mismatch")])
        rows = (("R1", "충족"),)
        self.assertEqual(self.caught(lambda: self.judge(self.good(body=summary(head="d" * 40, rows=rows)), self.tmp / "again.json")), [("summary", "facts | id_set_mismatch")])

    # An approval

    def test_an_approval_waits_for_every_comment_that_must_be_fixed(self) -> None:
        start = self.start()
        blocked = [("summary", "facts | approval_blocked")]
        self.judge(self.approval(), start)
        # A comment that may be left open does not hold it up.
        self.thread(400, must=False)
        self.judge(self.approval(), start)
        self.thread(501)
        self.assertEqual(self.caught(lambda: self.judge(self.approval(), start)), blocked)
        # The author saying that it was fixed does not close the thread.
        self.hub.seed_reply(7, 501, answered())
        self.assertEqual(self.caught(lambda: self.judge(self.approval(), start)), blocked)
        self.hub.seed_reply(7, 501, settled("미해결"), CODEX_LOGIN)
        self.assertEqual(self.caught(lambda: self.judge(self.approval(), start)), blocked)
        # Words that are not a reviewer's reply do not close it, whoever writes them.
        self.hub.seed_reply(7, 501, "해결했다고 본다.", CODEX_LOGIN)
        self.assertEqual(self.caught(lambda: self.judge(self.approval(), start)), blocked)
        # Someone who did not write the first comment does not close it.
        self.hub.seed_reply(7, 501, settled(), "someone-else[bot]")
        self.assertEqual(self.caught(lambda: self.judge(self.approval(), start)), blocked)
        self.hub.seed_reply(7, 501, settled(), CODEX_LOGIN)
        self.judge(self.approval(), start)
        # A word after that opens it again.
        self.hub.seed_reply(7, 501, answered("미반영", "고치지 않기로 했다"))
        self.assertEqual(self.caught(lambda: self.judge(self.approval(), start)), blocked)
        self.hub.seed_reply(7, 501, settled("이관 동의", issue=12), CODEX_LOGIN)
        self.judge(self.approval(), start)
        # A first comment that cannot be read counts as one that must be fixed.
        self.hub.seed_root(7, 502, "형식 없이 적은 옛 의견")
        self.assertEqual(self.caught(lambda: self.judge(self.approval(), start)), blocked)
        # A review that asks for changes or only comments leaves while threads are open.
        asking = self.good("수정 후 승인", "REQUEST_CHANGES", rows=(("R1", "미충족"), ("R2", "충족")))
        self.judge(asking, start)
        self.judge(self.good(), start)
        # An approval with an item that is not met is held up even with no thread open.
        self.hub.roots.clear()
        self.hub.review_comments.clear()
        self.judge(self.approval(), start)
        self.assertEqual(self.caught(lambda: self.judge(self.approval(rows=(("R1", "미충족"), ("R2", "충족"))), start)), blocked)
        # A first comment that reads as a closing word is still alone in its thread: no one has answered it.
        self.hub.seed_root(7, 503, settled(), CODEX_LOGIN)
        self.assertEqual(self.caught(lambda: self.judge(self.approval(), start)), blocked)

    def test_an_item_is_handed_on_only_to_an_issue_that_exists(self) -> None:
        start = self.start()
        later = lambda name, number: f"- {name} | {issue_link(number)} | 다음 작업에서 다룬다"
        moved = lambda number: self.good(body=summary(rows=(("R1", "충족"), ("R2", "이관")), later=later("R2", number)))
        self.judge(moved(12), start)
        # A number that is no issue of this repository, and the number of a pull request.
        for number in (99, 7):
            self.assertEqual(self.caught(lambda: self.judge(moved(number), start)), [("summary", "facts | unknown_issue")], number)
        # An item that must be met is not handed on, to whatever issue.
        must = self.good(body=summary(rows=(("R1", "이관"), ("R2", "충족")), later=later("R1", 12)))
        self.assertEqual(self.caught(lambda: self.judge(must, start)), [("summary", "facts | invalid_transfer")])

    def test_what_this_review_says_counts_for_its_own_approval(self) -> None:
        start = self.start()
        blocked = [("summary", "facts | approval_blocked")]
        # Its own comment that must be fixed.
        own = [self.at(body=inline(must=True))]
        self.assertEqual(self.caught(lambda: self.judge(self.approval(body=summary("승인", must=1), comments=own), start)), blocked)
        # A summary that does not own up to that comment is wrong about it as well.
        self.assertEqual(self.caught(lambda: self.judge(self.approval(comments=own), start)), blocked + [("summary", "facts | comment_count_mismatch")])
        self.judge(self.approval(comments=[self.at()]), start)
        # Its own reply closes a thread, or leaves it open.
        self.thread(501)
        self.hub.seed_reply(7, 501, answered())
        closing = self.approval(thread_replies=[{"comment_id": 501, "body": settled()}])
        self.judge(closing, start)
        open_still = self.approval(thread_replies=[{"comment_id": 501, "body": settled("미해결")}])
        self.assertEqual(self.caught(lambda: self.judge(open_still, start)), blocked)
        # The last of two replies in one thread is the one that counts.
        twice = [{"comment_id": 501, "body": settled()}, {"comment_id": 501, "body": settled("미해결")}]
        self.assertEqual(self.caught(lambda: self.judge(self.approval(thread_replies=twice), start)), blocked)
        self.judge(self.approval(thread_replies=twice[::-1]), start)
        # Sent for real, the approval leaves after the reply.
        report = self.judge(closing, start, dry_run=False)
        self.assertEqual([one["kind"] for one in report["sent"]], ["reply", "review"])
        self.assertEqual([one["state"] for one in self.hub.reviews], ["APPROVED"])

    def test_the_threads_are_read_once_more_before_an_approval_leaves(self) -> None:
        start = self.start()
        self.thread(501)
        self.hub.seed_reply(7, 501, answered())
        closing = self.approval(thread_replies=[{"comment_id": 501, "body": settled()}])
        happenings = (
            lambda: self.hub.seed_root(7, 900, inline(must=True), "someone-else[bot]"),
            lambda: self.hub.seed_reply(7, 501, answered("미반영", "다시 보니 고칠 수 없다")),
        )
        for happening in happenings:
            replies = len(self.hub.review_comments)
            self.hub.then[self.hub.writes + 1] = happening
            self.fresh()
            with self.assertRaises(pub.PublishError) as stop:
                pub.submit_review(self.publisher(), "codex", 7, closing, self.record, (), start)
            self.assertIn("the approval was not sent", str(stop.exception))
            self.assertEqual(self.hub.reviews, [])
            self.assertGreater(len(self.hub.review_comments), replies)
            self.hub.roots[:] = [root for root in self.hub.roots if root["id"] == 501]
            self.hub.review_comments[:] = self.hub.review_comments[:1]
        # A review that asks for changes is not held up by what happens in between.
        asking = self.good("수정 후 승인", "REQUEST_CHANGES", rows=(("R1", "미충족"), ("R2", "충족")), thread_replies=[{"comment_id": 501, "body": settled("미해결")}])
        self.hub.then[self.hub.writes + 1] = happenings[0]
        self.judge(asking, start, dry_run=False)
        self.assertEqual([one["state"] for one in self.hub.reviews], ["CHANGES_REQUESTED"])

    def test_an_approval_whose_outcome_is_unknown_waits_again_when_a_thread_reopens(self) -> None:
        closing = self.approval(thread_replies=[{"comment_id": 501, "body": settled()}])
        cases = [(what, resend) for what in ("down", "lost") for resend in ((), (2,))]
        for number, (what, resend) in enumerate(cases):
            self.hub.roots.clear()
            self.hub.review_comments.clear()
            self.hub.reviews.clear()
            start = self.start(f"start-again-{number}.json")
            self.thread(501)
            self.hub.seed_reply(7, 501, answered())
            self.fresh()

            def run(again: Iterable[int] = ()) -> dict[str, Any]:
                # One record for every run of this job: a later run takes up where the last one stopped.
                return pub.submit_review(self.publisher(), "codex", 7, closing, self.record, again, start)

            # The reply leaves, and what became of the approval is not known.
            self.hub.trouble[self.hub.writes + 2] = what
            with self.assertRaises(pub.PublishError):
                run()
            reached = 1 if what == "lost" else 0
            self.assertEqual((len(self.hub.review_comments), len(self.hub.reviews)), (2, reached), (what, resend))
            # In between the author takes the fix back.
            late = self.hub.seed_reply(7, 501, answered("미반영", "다시 보니 고칠 수 없다"))
            writes = len(self.sent_writes())
            with self.assertRaises(pub.PublishError) as stop:
                run(resend)
            self.assertIn("the approval was not sent", str(stop.exception), (what, resend))
            # Neither the reply nor the approval left a second time.
            self.assertEqual(len(self.sent_writes()), writes, (what, resend))
            self.assertEqual((len(self.hub.review_comments), len(self.hub.reviews)), (3, reached), (what, resend))
            # With the thread closed again the job ends, and the reply that had left is not sent again.
            self.hub.review_comments.remove(late)
            report = run(() if what == "lost" else (2,))
            self.assertEqual([one["result"] for one in report["sent"]], ["already sent", "found on GitHub" if what == "lost" else "sent"], (what, resend))
            self.assertEqual((len(self.hub.review_comments), [one["state"] for one in self.hub.reviews]), (2, ["APPROVED"]), (what, resend))

    # Replies

    def test_an_authors_reply_names_a_commit_of_the_pull_request_or_an_issue_that_exists(self) -> None:
        self.thread(501)
        ok = lambda body: self.answer("claude", [{"comment_id": 501, "body": body}])
        bad = lambda body, number=501: self.caught(lambda: self.answer("claude", [{"comment_id": number, "body": body}]))
        for body in (answered(), answered(what=commit_link(OLDER)), answered("이관", issue_link(12)), answered("미반영", "범위 밖이라 고치지 않는다")):
            ok(body)
        self.assertEqual(bad(answered(what=commit_link("c" * 40))), [("reply 1", "facts | unknown_commit")])
        self.assertEqual(bad(answered("이관", issue_link(99))), [("reply 1", "facts | unknown_issue")])
        # A pull request is not an issue to hand a comment on to.
        self.assertEqual(bad(answered("이관", issue_link(7))), [("reply 1", "facts | unknown_issue")])
        # Free words, and a reviewer's words from the author.
        for body in ("고쳤다.", settled()):
            self.assertTrue(all(target == "reply 1" and not shown.startswith("facts") for target, shown in bad(body)), body)
        # An answer goes to the first comment of a thread of this pull request.
        reply = self.hub.seed_reply(7, 501, settled("미해결"), CODEX_LOGIN)
        self.assertEqual(bad(answered(), reply["id"]), [("reply 1", "facts | wrong_thread")])
        self.assertEqual(bad(answered(), 999), [("reply 1", "facts | facts_missing")])
        # The second of two is named as the second.
        both = [{"comment_id": 501, "body": answered()}, {"comment_id": 501, "body": answered(what=commit_link("c" * 40))}]
        self.assertEqual(self.caught(lambda: self.answer("claude", both)), [("reply 2", "facts | unknown_commit")])
        report = self.answer("claude", [{"comment_id": 501, "body": answered()}], dry_run=False)
        self.assertEqual([one["result"] for one in report["sent"]], ["sent"])
        self.assertEqual(self.hub.review_comments[-1]["body"], answered())

    def test_a_reviewers_reply_needs_the_start_and_a_thread_of_its_own(self) -> None:
        start = self.start()
        self.thread(501)
        self.hub.seed_reply(7, 501, answered())
        self.hub.seed_root(7, 502, inline(must=True), "someone-else[bot]")
        one = lambda body, number=501: [{"comment_id": number, "body": body}]
        self.answer("codex", one(settled()), start)
        self.answer("codex", one(settled("미해결")), start)
        self.assertEqual(self.caught(lambda: self.answer("codex", one(settled()))), [("reply 1", "facts | facts_missing")])
        self.assertEqual(self.caught(lambda: self.answer("codex", one(settled(), 502), start)), [("reply 1", "facts | wrong_thread")])
        self.assertEqual(self.caught(lambda: self.answer("codex", one(settled(head=OLDER)), start)), [("reply 1", "facts | stale_head")])
        # An author's words from a reviewer are not a reviewer's reply.
        found = self.caught(lambda: self.answer("codex", one(answered()), start))
        self.assertTrue(found and all(not shown.startswith("facts") for _, shown in found))
        # The head moved after the start.
        self.hub.head = "d" * 40
        self.assertEqual(self.caught(lambda: self.answer("codex", one(settled(head="d" * 40)), start)), [("reply 1", "facts | stale_head")])
        self.hub.head = HEAD
        report = self.answer("codex", one(settled()), start, dry_run=False)
        self.assertEqual([one["result"] for one in report["sent"]], ["sent"])
        # The app that opened the pull request answers as its author, whichever app that is.
        self.hub.author = CODEX_LOGIN
        self.hub.seed_root(7, 503, inline(), LOGIN)
        self.answer("codex", one(answered(), 503))
        self.answer("claude", one(settled(), 503), start)

    def test_a_handover_is_agreed_only_for_the_issue_the_author_proposed(self) -> None:
        start = self.start()
        self.thread(501)
        agree = lambda number: self.answer("codex", [{"comment_id": 501, "body": settled("이관 동의", issue=number)}], start)
        mismatch = [("reply 1", "facts | issue_mismatch")]
        # Nothing was proposed yet.
        self.assertEqual(self.caught(lambda: agree(12)), mismatch)
        self.hub.seed_reply(7, 501, answered("이관", issue_link(12)))
        agree(12)
        self.assertEqual(self.caught(lambda: agree(13)), mismatch)
        # The author's latest reply is the one that counts.
        self.hub.seed_reply(7, 501, answered())
        self.assertEqual(self.caught(lambda: agree(12)), mismatch)
        self.hub.seed_reply(7, 501, answered("이관", issue_link(13)))
        agree(13)
        # A proposal by someone who is not the author is none.
        self.hub.seed_reply(7, 501, answered("이관", issue_link(12)), "someone-else[bot]")
        self.assertEqual(self.caught(lambda: agree(12)), mismatch)
        agree(13)
        # Inside a review the same holds.
        spec = self.good(thread_replies=[{"comment_id": 501, "body": settled("이관 동의", issue=12)}])
        self.assertEqual(self.caught(lambda: self.judge(spec, start)), mismatch)

    # Inline comments

    def test_an_inline_comment_stands_on_a_line_of_the_diff(self) -> None:
        start = self.start()
        nowhere = [("inline comment 1", "facts | invalid_location")]
        there = (self.at(1), self.at(4), self.at(2, "LEFT"), self.at(11), self.at(12), self.at(13), self.at(11, "LEFT"))
        for place in there + (self.at(1, "LEFT", "docs/c.md"), self.at(1, path="docs/c.md"), self.at(2, path="docs/c.md")):
            self.judge(self.good(comments=[place]), start)
        gone = (self.at(5), self.at(10), self.at(1, "LEFT"), self.at(10, "LEFT"), self.at(12, "LEFT"), self.at(3, path="docs/c.md"), self.at(2, "LEFT", "docs/c.md"))
        for place in gone + (self.at(4, path="docs/b.bin"), self.at(4, path="docs/none.md")):
            self.assertEqual(self.caught(lambda: self.judge(self.good(comments=[place]), start)), nowhere, place)
        # A line that is no line number is not a place the checker can compare at all.
        self.assertEqual(self.caught(lambda: self.judge(self.good(comments=[self.at(0)]), start)), [("inline comment 1", "facts | facts_missing")])
        # Several lines: one side, one stretch of changes, the start before the end.
        for place in (self.at(4, start_line=2), self.at(4, start_line=1, start_side="RIGHT"), self.at(13, start_line=11)):
            self.judge(self.good(comments=[place]), start)
        ranges = (
            self.at(12, start_line=4),
            self.at(2, start_line=4),
            self.at(4, start_line=4),
            self.at(4, start_line=2, start_side="LEFT"),
            self.at(4, start_side="LEFT"),
            self.at(4, start_line=0),
            self.at(4, start_line="2"),
            # A number that compares equal to a line of the diff is still no line number.
            self.at(4, start_line=2.0),
            self.at(4, start_line=True),
        )
        for place in ranges:
            self.assertEqual(self.caught(lambda: self.judge(self.good(comments=[place]), start)), nowhere, place)
        # The second of two comments is named as the second, and a comment's own words are held to the format too.
        found = self.caught(lambda: self.judge(self.good(comments=[self.at(), self.at(5), self.at(body="형식 없이 적은 의견")]), start))
        self.assertEqual(found[0], ("inline comment 2", "facts | invalid_location"))
        self.assertTrue(found[1:] and all(target == "inline comment 3" and not shown.startswith("facts") for target, shown in found[1:]))

    # The two versions side by side

    def test_a_comment_of_the_first_version_is_answered_in_the_latest(self) -> None:
        start = self.start()
        root = self.hub.seed_root(7, 501, inline_1(must=True), CODEX_LOGIN)
        before = dict(root)
        one = lambda body: [{"comment_id": 501, "body": body}]
        report = self.answer("claude", one(answered()), dry_run=False)
        self.assertEqual([sent["result"] for sent in report["sent"]], ["sent"])
        report = self.answer("codex", one(settled()), start, dry_run=False)
        self.assertEqual([sent["result"] for sent in report["sent"]], ["sent"])
        self.assertEqual([reply["body"] for reply in self.hub.review_comments], [answered(), settled()])
        # The comment is as it was: every write was a reply to it.
        self.assertEqual(self.hub.roots, [before])
        self.assertTrue(all(sent["path"].endswith("/pulls/7/comments/501/replies") for sent in self.sent_writes()))
        # With the reviewer's last word in the latest version the thread is closed for an approval.
        self.judge(self.approval(), start)
        # The other way round: the words of the first version are read, and are no longer written.
        self.thread(502)
        self.hub.seed_reply(7, 502, answered_1())
        found = self.caught(lambda: self.answer("codex", [{"comment_id": 502, "body": settled_1()}], start))
        self.assertTrue(found and {target for target, _ in found} == {"reply 1"})
        self.answer("codex", [{"comment_id": 502, "body": settled()}], start)

    def test_a_text_about_to_be_sent_follows_the_latest_version_of_its_kind(self) -> None:
        start = self.start()
        self.thread(501)
        self.hub.seed_reply(7, 501, answered())
        self.thread(502, must=False)
        still = [{"comment_id": 501, "body": settled("미해결")}]
        # One text of each kind in the latest version: all of them go through.
        self.judge(self.good(comments=[self.at()], thread_replies=still), start)
        self.answer("claude", [{"comment_id": 501, "body": answered()}, {"comment_id": 502, "body": answered("미반영", "설명을 그대로 둔다")}])
        # The same texts with one of the first version among them: none of them leaves.
        mixed = (
            ("summary", self.good(body=summary_1(), comments=[self.at()], thread_replies=still)),
            ("inline comment 2", self.good(comments=[self.at(), self.at(body=inline_1())], thread_replies=still)),
            ("reply 1", self.good(comments=[self.at()], thread_replies=[{"comment_id": 501, "body": settled_1("미해결")}])),
        )
        for target, spec in mixed:
            found = self.caught(lambda: self.judge(spec, start, dry_run=False))
            self.assertTrue(found and {name for name, _ in found} == {target}, (target, found))
        both = [{"comment_id": 501, "body": answered()}, {"comment_id": 502, "body": answered_1("미반영", "설명을 그대로 둔다")}]
        found = self.caught(lambda: self.answer("claude", both, dry_run=False))
        self.assertTrue(found and {name for name, _ in found} == {"reply 2"}, found)
        self.assertEqual((self.hub.reviews, len(self.hub.review_comments), self.sent_writes()), ([], 1, []))

    def test_a_summary_counts_the_rows_and_the_comments_of_its_own_review(self) -> None:
        start = self.start()
        rows = (("R1", "미충족"), ("R2", "미확인"))
        said = lambda **how: summary("수정 후 승인", **{"rows": rows, **how})
        must = self.at(body=inline(must=True))
        send = lambda body, comments=(): self.judge(self.good("수정 후 승인", "REQUEST_CHANGES", body=body, comments=list(comments)), start)
        codes = lambda body, comments=(): [shown.split(" | ")[-1] for _, shown in self.caught(lambda: send(body, comments))]
        send(said(must=1), [must])
        # A comment that may be left as it is does not count.
        send(said(must=1), [must, self.at()])
        send(said())
        # How many rows are not met or not known is read from the rows.
        self.assertEqual(codes(said(must=1).replace("미충족 1개", "미충족 2개"), [must]), ["count_mismatch"])
        self.assertEqual(codes(said(must=1).replace("미확인 1개", "미확인 0개"), [must]), ["count_mismatch"])
        # How many comments must be fixed is read from the comments this review sends.
        self.assertEqual(codes(said(), [must]), ["comment_count_mismatch"])
        self.assertEqual(codes(said(must=2), [must]), ["comment_count_mismatch"])
        self.assertEqual(codes(said(must=1)), ["comment_count_mismatch"])
        self.assertEqual(codes(said(must=1), [self.at()]), ["comment_count_mismatch"])
        # What is not met comes before what is not known, and each in the order the body asks for it.
        first, second = "- R1 | 미충족 | 근거를 확인했다", "- R2 | 미확인 | 근거를 확인했다"
        swapped = said().replace(first, "<one>").replace(second, first).replace("<one>", second)
        self.assertEqual(codes(swapped), ["row_order"])
        both = (("R2", "미충족"), ("R1", "미충족"))
        self.assertEqual(codes(said(rows=both)), ["request_order"])
        send(said(rows=both[::-1]))
        # Only what was met is folded.
        folded = said(rows=(("R1", "미충족"), ("R2", "충족")))
        send(folded)
        row = "- R2 | 충족 | 근거를 확인했다"
        bare = folded.replace(f"<details>\n<summary>충족 1개</summary>\n\n{row}\n\n</details>\n\n", f"{row}\n\n")
        self.assertNotEqual(bare, folded)
        self.assertTrue(codes(bare))

    def test_every_item_asked_for_is_judged_once_on_either_side_of_the_fold(self) -> None:
        start = self.start()
        rows = (("R1", "미충족"), ("R2", "충족"))
        said = lambda rows: summary("수정 후 승인", rows=rows)
        send = lambda body: self.judge(self.good("수정 후 승인", "REQUEST_CHANGES", body=body), start)
        codes = lambda body: [shown.split(" | ")[-1] for _, shown in self.caught(lambda: send(body))]
        send(said(rows))
        # An item left out among the rows that are shown, and one left out of the folded block.
        self.assertEqual(codes(said(rows[1:])), ["id_set_mismatch"])
        self.assertEqual(codes(said(rows[:1])), ["id_set_mismatch"])
        # The same item on both sides of the fold.
        twice = said(rows).replace("- R2 | 충족 | 근거를 확인했다", "- R1 | 충족 | 근거를 확인했다")
        self.assertNotEqual(twice, said(rows))
        self.assertEqual(codes(twice), ["duplicate_id"])
        # A tag of the fold in what a row says, in backticks that are escaped or not. Its name alone folds nothing.
        for tag in ("\\`<details><summary>근거</summary>확인했다</details>\\`", "`<details>`"):
            wrapped = said(rows).replace("- R2 | 충족 | 근거를 확인했다", f"- R2 | 충족 | 태그 {tag}")
            self.assertEqual(codes(wrapped), ["unexpected_line"], tag)
        send(said(rows).replace("- R2 | 충족 | 근거를 확인했다", "- R2 | 충족 | `details` 블록과 `summary` 제목을 확인했다"))

    def test_a_summary_and_a_reply_that_hide_what_they_say_are_not_sent(self) -> None:
        start = self.start()
        codes = lambda run: [shown.split(" | ")[-1] for _, shown in self.caught(run)]
        whole = summary("승인")
        send = lambda body: self.judge(self.approval(body=body), start)
        send(whole)
        # A fold or a comment in a value of the footer: the tag around the footer is the only one it holds.
        for old, new in (("`gpt-6.3-astra`", "`<details>`"), ("`high`", "`<!--`")):
            spoiled = whole.replace(old, new)
            self.assertNotEqual(spoiled, whole)
            self.assertEqual(codes(lambda: send(spoiled)), ["invalid_footer"], new)
        # A comment that is not closed, a definition of a link and a link with no name, none of which shows what it holds.
        # The same written over two lines: a name that a backslash ends the first line of, and a name that is the break alone.
        across = ("> 1. [메모\\\n>    근거]: README.md", "변경 전체를 [\n ](README.md)에서 읽었다.", "변경 전체를 ![\n](test.png)에서 읽었다.")
        # And a definition after a carriage return alone, where a page begins a line and the text as written does not.
        across += ("변경 전체를 읽었다.\r\r[메모]: README.md",)
        for text in ("<!-- 변경 전체를 읽었다.", "[메모]: README.md", "변경 전체를 [](README.md)에서 읽었다.") + across:
            spoiled = whole.replace("변경 전체를 읽었다.", text)
            self.assertNotEqual(spoiled, whole)
            self.assertEqual(codes(lambda: send(spoiled)), ["unexpected_line"], text)
        # A carriage return alone on a blank line before the footer, a line that is left out before the summary is read.
        blank = whole.replace(FOOTER, "\r \n" + FOOTER)
        self.assertNotEqual(blank, whole)
        self.assertEqual(codes(lambda: send(blank)), ["unexpected_line"])
        # A reply that settles a comment while an item of its evidence shows nothing.
        self.thread(501)
        self.hub.seed_reply(7, 501, answered())
        shown = "- 근거: 고친 줄을 확인했다."
        for item in ("[메모]: README.md", "<!-- 테스트도 확인했다."):
            hidden = settled().replace(shown, f"- 근거:\n  - 고친 줄을 확인했다.\n  - {item}")
            self.assertEqual(codes(lambda: self.answer("codex", [{"comment_id": 501, "body": hidden}], start)), ["unexpected_line"], item)
            # Sent along with an approval, it is stopped as a reply and leaves the comment open for the approval.
            both = codes(lambda: self.judge(self.approval(thread_replies=[{"comment_id": 501, "body": hidden}]), start))
            self.assertEqual(both, ["unexpected_line", "approval_blocked"], item)
        self.answer("codex", [{"comment_id": 501, "body": settled()}], start)

    def test_a_text_that_follows_two_versions_stops_a_review(self) -> None:
        start = self.start()
        self.hub.seed_root(7, 501, inline_1(must=True), CODEX_LOGIN)
        self.hub.seed_reply(7, 501, answered_1())
        self.hub.seed_reply(7, 501, settled_1(), CODEX_LOGIN)
        spec = self.approval()
        given = self.tmp / "twofold.json"
        given.write_text(json.dumps(spec), encoding="utf-8")
        # Read by the one version each text follows, the thread is closed.
        self.judge(spec, start)
        # The author's reply is not the last word of the thread, and nothing is read from it: it is told apart all the same.
        for kind in ("inline", "author_reply", "reviewer_reply"):
            with mock.patch.object(pub, "_formats", return_value=twofold(self.tmp, kind)):
                self.fresh()
                with self.assertRaises(pub.fmt.Undecided):
                    pub.submit_review(self.publisher(), "codex", 7, spec, self.record, (), start)
                self.assertFalse(self.record.exists())
                code, out, err = self.run_main("review", "codex", "7", str(given), "--start", str(start))
                self.assertEqual((code, out), (pub.EXIT_STOPPED, ""), kind)
                self.assertIn("more than one version", err)
            self.assertEqual((self.sent_writes(), self.hub.reviews), ([], []), kind)

    def test_a_text_that_follows_two_versions_stops_a_review_whatever_the_review_says(self) -> None:
        start = self.start()
        self.hub.seed_root(7, 501, inline_1(must=True), CODEX_LOGIN)
        self.hub.seed_reply(7, 501, answered_1())
        self.hub.seed_reply(7, 501, settled_1(), CODEX_LOGIN)
        # A comment that is not among the ones that must be fixed, and a thread nobody answered.
        self.hub.seed_root(7, 502, inline_1(), CODEX_LOGIN)
        rows = (("R1", "미충족"), ("R2", "충족"))
        asking = self.good("수정 후 승인", "REQUEST_CHANGES", body=summary("수정 후 승인", rows=rows, must=1), comments=[self.at(body=inline(must=True))])
        saying = self.good(comments=[self.at()])
        answers = [{"comment_id": 502, "body": settled("미해결")}]
        # The new comment that must be fixed settles that the review blocks. The threads are read all the same.
        for spec in (asking, saying):
            self.judge(spec, start)
        self.answer("codex", answers, start)
        for kind in ("inline", "author_reply", "reviewer_reply"):
            with mock.patch.object(pub, "_formats", return_value=twofold(self.tmp, kind)):
                for spec in (asking, saying):
                    self.fresh()
                    with self.assertRaises(pub.fmt.Undecided):
                        pub.submit_review(self.publisher(), "codex", 7, spec, self.record, (), start)
                    self.assertFalse(self.record.exists())
                self.fresh()
                with self.assertRaises(pub.fmt.Undecided):
                    pub.post_replies(self.publisher(), "codex", 7, answers, self.record, (), start)
                self.assertFalse(self.record.exists())
            self.assertEqual((self.sent_writes(), self.hub.reviews), ([], []), kind)

    def test_replies_that_left_before_the_second_version_are_not_written_again(self) -> None:
        start = self.start()
        self.hub.seed_root(7, 501, inline_1(must=True), CODEX_LOGIN)
        self.hub.seed_reply(7, 501, answered_1())
        earlier = self.approval(body=summary_1("승인"), thread_replies=[{"comment_id": 501, "body": settled_1()}])
        mine = lambda: [row["body"] for row in self.hub.review_comments if row["user"]["login"] == CODEX_LOGIN]
        # While the first version was the only one the reply left and the verdict did not arrive.
        self.fresh()
        kept = self.record
        self.hub.trouble[self.hub.writes + 2] = "down"
        with mock.patch.object(pub, "_formats", return_value=first_version()):
            with self.assertRaises(pub.PublishError):
                pub.submit_review(self.publisher(), "codex", 7, earlier, kept, (), start)
        self.assertEqual((mine(), self.hub.reviews), ([settled_1()], []))
        # The same job after the second version came in: its texts are of the first one, so none of them leaves.
        writes = len(self.sent_writes())
        with self.assertRaises(pub.Misformed) as stop:
            pub.submit_review(self.publisher(), "codex", 7, earlier, kept, (), start)
        self.assertEqual({target for target, _ in stop.exception.findings}, {"summary", "reply 1"})
        self.assertEqual((len(self.sent_writes()), mine()), (writes, [settled_1()]))
        # What is left is written in the latest version as a job of its own. The reply that is there is read, not sent.
        self.judge(self.approval(), start, dry_run=False)
        self.assertEqual((mine(), [one["state"] for one in self.hub.reviews]), ([settled_1()], ["APPROVED"]))
        self.assertEqual(self.hub.reviews[0]["body"], summary("승인"))

    def test_a_hash_inside_a_code_block_stays_as_it_was_written(self) -> None:
        start = self.start()
        short = OLDER[:7]
        block = f"\n```suggestion\n새 줄 `{short}`\n```"
        body = inline(f"`{short}`에서 바뀐 설명이다.", block=block)
        self.judge(self.good(comments=[self.at(body=body)]), start, dry_run=False)
        sent = [r for r in self.sent_writes() if r["path"].endswith("/pulls/7/reviews")][0]["body"]["comments"][0]["body"]
        self.assertIn(f"문제: {commit_link(OLDER)}에서 바뀐 설명이다.", sent)
        self.assertTrue(sent.endswith(block))
        # A reply keeps its block as well.
        self.thread(501, must=False)
        reply = answered(why=f"`{short}`에서 고쳤다.") + f"\n```text\n`{short}`\n```"
        self.assertEqual(pub.Publisher(self.rules, self.hub, self.keychain).link_commits("claude", reply).count(commit_link(OLDER)), 1)
        # The rules of what may be public are read inside a block as outside it.
        caught = inline(block=f"\n```suggestion\n{CATEGORY_SAMPLE}\n```")
        writes = len(self.sent_writes())
        with self.assertRaises(pub.Blocked):
            self.judge(self.good(comments=[self.at(body=caught)]), start, dry_run=False)
        self.assertEqual(len(self.sent_writes()), writes)

    # Lookups

    def test_a_lookup_that_fails_stops_the_run_and_is_no_finding(self) -> None:
        start = self.start()
        self.thread(501, must=False)
        self.hub.failing = "issues"
        self.stopped(lambda: self.judge(self.good(), start, dry_run=False), "")
        self.stopped(lambda: self.answer("claude", [{"comment_id": 501, "body": answered()}], dry_run=False), "")
        self.hub.failing = "files"
        self.stopped(lambda: self.judge(self.good(comments=[self.at()]), start, dry_run=False), "")
        self.hub.failing = "commits"
        self.stopped(lambda: self.answer("claude", [{"comment_id": 501, "body": answered()}], dry_run=False), "")
        self.hub.failing = ""
        # A list that makes no sense is not read as "nothing is open".
        odd = (
            lambda: self.hub.seed_reply(7, 777, answered()),
            lambda: self.hub.roots.append({"on": 7, "id": 600, "body": 5, "user": self.hub.user(CODEX_LOGIN)}),
            lambda: self.hub.roots.append({"on": 7, "id": 601, "body": inline(), "user": None}),
            lambda: self.hub.files.append({"filename": "docs/d.md", "patch": 5}),
            lambda: self.hub.issue_numbers.append("12"),
            lambda: self.hub.pull_commits.append("abc"),
        )
        for number, spoil in enumerate(odd):
            kept = (list(self.hub.roots), list(self.hub.review_comments), list(self.hub.files), list(self.hub.issue_numbers), list(self.hub.pull_commits))
            spoil()
            run = lambda: self.judge(self.approval(comments=[self.at()]), start, dry_run=False)
            if number == 5:
                run = lambda: self.answer("claude", [{"comment_id": 501, "body": answered()}], dry_run=False)
            self.stopped(run, "unexpected form")
            self.hub.roots[:], self.hub.review_comments[:], self.hub.files[:], self.hub.issue_numbers[:], self.hub.pull_commits[:] = kept
        self.judge(self.approval(comments=[self.at()]), start)

    # call

    def test_call_does_not_post_a_review_a_comment_on_a_line_or_a_reply(self) -> None:
        paths = (
            ("/pulls/7/reviews", {"body": summary(), "event": "APPROVE", "commit_id": HEAD}),
            ("/pulls/7/comments", {"body": inline(), "path": "docs/a.md", "line": 4, "side": "RIGHT", "commit_id": HEAD}),
            ("/pulls/7/comments/501/replies", {"body": answered()}),
        )
        for path, body in paths:
            for dry_run in (False, True):
                with self.assertRaises(pub.PublishError) as stop:
                    pub.call(self.publisher(dry_run), "codex", "POST", path, body, self.record)
                self.assertIn("not on the list", str(stop.exception))
        self.assertEqual(self.hub.requests, [])

    def test_an_edit_through_call_keeps_the_format_the_text_followed(self) -> None:
        def edit(method: str, path: str, body: Any, dry_run: bool = False) -> dict[str, Any]:
            self.fresh()
            return pub.call(self.publisher(dry_run), "claude", method, path, body, self.record)

        checked = PR_BODY.replace("- [ ] R1", "- [x] R1")
        free = "형식 없이 적은 글이다."
        # The body of a pull request.
        edit("PATCH", "/pulls/7", {"body": checked})
        edit("PATCH", "/pulls/7", {"title": "새 제목"})
        found = self.caught(lambda: edit("PATCH", "/pulls/7", {"body": free}))
        self.assertTrue(found and {target for target, _ in found} == {"pull request body"})
        self.assertEqual(self.caught(lambda: edit("PATCH", "/pulls/7", {"body": free}, dry_run=True)), found)
        # A text taken away, or something that is no text in its place, leaves the format as well.
        for gone in ("", None, 0, False, [], {"body": checked}):
            found = self.caught(lambda: edit("PATCH", "/pulls/7", {"body": gone}))
            self.assertTrue(found and {target for target, _ in found} == {"pull request body"}, gone)
        # A text from before the formats is read by the standard of its time.
        self.hub.pull_body = "옛 자유 형식 본문"
        edit("PATCH", "/pulls/7", {"body": free})
        edit("PATCH", "/pulls/7", {"body": None})
        self.hub.pull_body = None
        edit("PATCH", "/pulls/7", {"body": free})
        # An answer with something else where the text should be is not taken for an empty text.
        for odd in (0, False, [], 5, {"text": checked}):
            self.hub.pull_body = odd
            self.stopped(lambda: edit("PATCH", "/pulls/7", {"body": free}), "unexpected form")
        self.hub.pull_body = None
        # A comment on a line and a reply.
        self.thread(501)
        reply = self.hub.seed_reply(7, 501, answered())
        old = self.hub.seed_root(7, 400, "옛 자유 형식 의견")
        edit("PATCH", "/pulls/comments/501", {"body": inline("다시 적은 설명이다.", must=True)})
        edit("PATCH", f"/pulls/comments/{reply['id']}", {"body": answered("미반영", "고치지 않는다")})
        edit("PATCH", f"/pulls/comments/{old['id']}", {"body": free})
        for number, text in ((501, free), (501, answered()), (501, None), (reply["id"], free), (reply["id"], inline()), (reply["id"], None)):
            found = self.caught(lambda: edit("PATCH", f"/pulls/comments/{number}", {"body": text}))
            self.assertTrue(found and {target for target, _ in found} == {"comment"}, (number, text))
        # The summary of a review.
        self.hub.reviews.append({"on": 7, "id": 3001, "body": summary(), "state": "COMMENTED", "commit_id": HEAD, "user": self.hub.user(CODEX_LOGIN)})
        self.hub.reviews.append({"on": 7, "id": 3002, "body": "옛 자유 형식 요약", "state": "COMMENTED", "commit_id": HEAD, "user": self.hub.user(CODEX_LOGIN)})
        edit("PUT", "/pulls/7/reviews/3001", {"body": summary(later="없다.")})
        edit("PUT", "/pulls/7/reviews/3002", {"body": free})
        for text in (free, None):
            found = self.caught(lambda: edit("PUT", "/pulls/7/reviews/3001", {"body": text}))
            self.assertTrue(found and {target for target, _ in found} == {"summary"}, text)
        # A text that cannot be read for the comparison stops the edit.
        self.stopped(lambda: edit("PATCH", "/pulls/comments/999", {"body": free}), "")
        # An answer that comes without the text is not taken for an empty text either.
        self.hub.pull_body = PR_BODY
        self.hub.bodiless = True
        for method, path in (("PATCH", "/pulls/7"), ("PATCH", "/pulls/comments/501"), ("PATCH", f"/pulls/comments/{reply['id']}"), ("PUT", "/pulls/7/reviews/3001")):
            for text in (free, None, checked):
                self.stopped(lambda: edit(method, path, {"body": text}), "unexpected form")
        self.hub.bodiless = False

    def test_an_edit_through_call_keeps_the_version_the_text_followed(self) -> None:
        def edit(path: str, text: str) -> dict[str, Any]:
            self.fresh()
            return pub.call(self.publisher(), "claude", "PATCH" if "/comments/" in path else "PUT", path, {"body": text}, self.record)

        def refused(path: str, text: str, name: str) -> None:
            found = self.caught(lambda: edit(path, text))
            self.assertTrue(found and {target for target, _ in found} == {name}, (path, found))

        old, new = self.hub.seed_root(7, 501, inline_1(must=True), CODEX_LOGIN), self.hub.seed_root(7, 502, inline(must=True), CODEX_LOGIN)
        mine = self.hub.seed_reply(7, 501, answered_1()), self.hub.seed_reply(7, 502, answered())
        theirs = self.hub.seed_reply(7, 501, settled_1(), CODEX_LOGIN), self.hub.seed_reply(7, 502, settled(), CODEX_LOGIN)
        pairs = (
            (old["id"], inline_1("다시 적은 설명이다.", must=True), new["id"], inline("다시 적은 설명이다.", must=True)),
            (mine[0]["id"], answered_1("미반영", "고치지 않는다"), mine[1]["id"], answered("미반영", "고치지 않는다")),
            (theirs[0]["id"], settled_1("미해결"), theirs[1]["id"], settled("미해결")),
        )
        for first, first_text, latest, latest_text in pairs:
            # A text is corrected in the version it was written in, and is not moved to the other one.
            edit(f"/pulls/comments/{first}", first_text)
            edit(f"/pulls/comments/{latest}", latest_text)
            refused(f"/pulls/comments/{first}", latest_text, "comment")
            refused(f"/pulls/comments/{latest}", first_text, "comment")
        for number, body in ((3001, summary_1()), (3002, summary())):
            self.hub.reviews.append({"on": 7, "id": number, "body": body, "state": "COMMENTED", "commit_id": HEAD, "user": self.hub.user(CODEX_LOGIN)})
        edit("/pulls/7/reviews/3001", summary_1(later="없다."))
        edit("/pulls/7/reviews/3002", summary(later="없다."))
        refused("/pulls/7/reviews/3001", summary(), "summary")
        refused("/pulls/7/reviews/3002", summary_1(), "summary")
        # A text that follows two versions is not given one of them for the edit.
        with mock.patch.object(pub, "_formats", return_value=twofold(self.tmp, "inline")):
            self.fresh()
            sent = len(self.sent_writes())
            with self.assertRaises(pub.fmt.Undecided):
                pub.call(self.publisher(), "claude", "PATCH", f"/pulls/comments/{old['id']}", {"body": inline_1(must=True)}, self.record)
            self.assertEqual(len(self.sent_writes()), sent)

    def test_the_body_of_a_pull_request_keeps_its_format_by_the_path_of_an_issue_as_well(self) -> None:
        def edit(path: str, body: Any, dry_run: bool = False) -> dict[str, Any]:
            self.fresh()
            return pub.call(self.publisher(dry_run), "claude", "PATCH", path, body, self.record)

        checked = PR_BODY.replace("- [ ] R1", "- [x] R1")
        free = "형식 없이 적은 글이다."
        # A pull request is an issue as well: its body can be reached by this path.
        edit("/issues/7", {"body": checked})
        for gone in (free, "", None, 0, False, [], {"body": checked}):
            found = self.caught(lambda: edit("/issues/7", {"body": gone}))
            self.assertTrue(found and {target for target, _ in found} == {"pull request body"}, gone)
            self.assertEqual(self.caught(lambda: edit("/issues/7", {"body": gone}, dry_run=True)), found, gone)
        # An edit that leaves the text alone asks nothing.
        asked = self.lookups().count("/issues/7")
        edit("/issues/7", {"title": "새 제목"})
        edit("/issues/7", {"state": "closed"})
        self.assertGreater(asked, 0)
        self.assertEqual(self.lookups().count("/issues/7"), asked)
        # An issue that is no pull request has no format to keep.
        for text in (free, "", None):
            edit("/issues/12", {"body": text})
        self.assertIn("/issues/12", self.lookups())
        # Not even when its text happens to read like the body of a pull request.
        self.hub.issue_body = PR_BODY
        edit("/issues/12", {"body": free})
        self.hub.issue_body = "이슈 본문"
        # A pull request from before the formats is read by the standard of its time.
        self.hub.pull_body = "옛 자유 형식 본문"
        edit("/issues/7", {"body": free})
        self.hub.pull_body = None
        edit("/issues/7", {"body": free})
        # What cannot be read stops the edit: an issue that is not there, and an answer without the text.
        self.hub.pull_body = PR_BODY
        self.stopped(lambda: edit("/issues/999", {"body": free}), "")
        self.hub.bodiless = True
        for path in ("/issues/7", "/issues/12"):
            self.stopped(lambda: edit(path, {"body": checked}), "unexpected form")
        self.hub.bodiless = False
        for odd in (0, False, [], 5, {"text": checked}):
            self.hub.pull_body = self.hub.issue_body = odd
            for path in ("/issues/7", "/issues/12"):
                self.stopped(lambda: edit(path, {"body": checked}), "unexpected form")

    def test_a_new_pull_request_follows_the_format_with_nothing_checked(self) -> None:
        new = lambda body, dry_run=False: pub.call(self.publisher(dry_run), "claude", "POST", "/pulls", {"title": "feat: 시험", "head": "feat/x", "base": "main", "body": body}, self.record)
        self.assertEqual(self.caught(lambda: new(PR_BODY.replace("- [ ] R1", "- [x] R1"))), [("pull request body", "facts | invalid_mark")])
        for body in ("형식 없이 적은 글이다.", "", None):
            found = self.caught(lambda: new(body))
            self.assertTrue(found and {target for target, _ in found} == {"pull request body"}, body)
        self.assertEqual(self.caught(lambda: new("형식 없이 적은 글이다.", dry_run=True))[0][0], "pull request body")
        report = new(PR_BODY)
        self.assertEqual([one["result"] for one in report["sent"]], ["sent"])
        self.assertEqual([r["body"]["body"] for r in self.sent_writes()], [PR_BODY])

    # The command line

    def run_main(self, *argv: str) -> tuple[Optional[int], str, str]:
        out, err = io.StringIO(), io.StringIO()
        tokens = lambda agent, *more, **named: CODEX_TOKEN if agent == "codex" else support.TOKEN
        code: Optional[int]
        with mock.patch.object(pub.Rules, "load", return_value=self.rules), mock.patch.object(app, "_open", self.hub):
            with mock.patch.object(app, "installation_token", side_effect=tokens):
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    try:
                        code = pub.main(list(argv))
                    except SystemExit as stop:
                        code = stop.code if isinstance(stop.code, int) else 1
        return code, out.getvalue(), err.getvalue()

    def test_the_commands_take_the_record_of_the_start_and_tell_a_format_from_a_stop(self) -> None:
        start = self.tmp / "start.json"
        code, out, err = self.run_main("review-start", "codex", "7", str(start), "--dry-run")
        self.assertEqual((code, err, start.exists()), (pub.EXIT_OK, "", False))
        code, out, err = self.run_main("review-start", "codex", "7", str(start))
        self.assertEqual((code, err), (pub.EXIT_OK, ""))
        self.assertEqual((json.loads(out)["items"], json.loads(out)["head"], json.loads(start.read_text(encoding="utf-8"))["pr"]), (2, HEAD, 7))
        code, out, err = self.run_main("review-start", "codex", "7", str(start))
        self.assertEqual((code, out), (pub.EXIT_STOPPED, ""))
        self.assertIn("there already", err)
        # A review: without the record, with it, and with a comment that stands nowhere.
        good, off = self.tmp / "good.json", self.tmp / "off.json"
        good.write_text(json.dumps(self.good(comments=[self.at()])), encoding="utf-8")
        off.write_text(json.dumps(self.good(comments=[self.at(5)])), encoding="utf-8")
        code, out, err = self.run_main("review", "codex", "7", str(off), "--dry-run")
        self.assertEqual((code, out), (pub.EXIT_BLOCKED, ""))
        self.assertEqual(
            err.splitlines(),
            [
                "  inline comment 1 | facts | invalid_location",
                "  summary | facts | facts_missing",
                "blocked: 2 place(s) do not follow the format; nothing was sent",
            ],
        )
        code, out, err = self.run_main("review", "codex", "7", str(off), "--start", str(start), "--dry-run")
        self.assertEqual((code, err.splitlines()[0]), (pub.EXIT_BLOCKED, "  inline comment 1 | facts | invalid_location"))
        self.assertEqual(self.run_main("review", "codex", "7", str(off), "--start", str(start))[0], pub.EXIT_BLOCKED)
        self.assertEqual(self.run_main("review", "codex", "7", str(good), "--start", str(start), "--dry-run")[0], pub.EXIT_OK)
        self.assertEqual(self.sent_writes(), [])
        self.assertFalse((self.tmp / "good.json.posted.json").exists())
        code, out, err = self.run_main("review", "codex", "7", str(good), "--start", str(start))
        self.assertEqual((code, err, [one["state"] for one in self.hub.reviews]), (pub.EXIT_OK, "", ["COMMENTED"]))
        # Replies: the author needs no record, a reviewer does.
        self.thread(501)
        mine, theirs = self.tmp / "mine.json", self.tmp / "theirs.json"
        mine.write_text(json.dumps([{"comment_id": 501, "body": answered()}]), encoding="utf-8")
        theirs.write_text(json.dumps([{"comment_id": 501, "body": settled()}]), encoding="utf-8")
        self.assertEqual(self.run_main("replies", "claude", "7", str(mine), "--dry-run")[0], pub.EXIT_OK)
        code, out, err = self.run_main("replies", "codex", "7", str(theirs), "--dry-run")
        self.assertEqual((code, err.splitlines()[0]), (pub.EXIT_BLOCKED, "  reply 1 | facts | facts_missing"))
        self.assertEqual(self.run_main("replies", "codex", "7", str(theirs), "--start", str(start), "--dry-run")[0], pub.EXIT_OK)
        # A lookup that fails is a stop, not a format that was not followed.
        self.hub.failing = "issues"
        code, out, err = self.run_main("replies", "codex", "7", str(theirs), "--start", str(start))
        self.assertEqual((code, out), (pub.EXIT_STOPPED, ""))
        self.assertTrue(err.startswith("error: "))
        # call no longer takes the three paths.
        body = self.tmp / "body.json"
        body.write_text(json.dumps({"body": answered()}), encoding="utf-8")
        code, out, err = self.run_main("call", "claude", "POST", "/pulls/7/comments/501/replies", "--input", str(body))
        self.assertEqual((code, out), (pub.EXIT_STOPPED, ""))
        self.assertIn("not on the list", err)


MESSAGE = "feat(publish): 시험용 변경 추가 (#7)\n\n시험용 변경을 더했다.\n둘째 줄이다.\n"
ASKED = {"sha": HEAD, "merge_method": "squash", "commit_title": "feat(publish): 시험용 변경 추가 (#7)", "commit_message": "시험용 변경을 더했다.\n둘째 줄이다."}


def checked_off(*names: str) -> str:
    body = PR_BODY
    for name in names:
        body = body.replace(f"- [ ] {name} ", f"- [x] {name} ")
    return body


class MergeTest(PublishCase):
    """The merge command: what it reads before it asks, and the one request it sends."""

    REAL_GATE = True

    def setUp(self) -> None:
        super().setUp()
        self.jobs = 0
        self.merge_path = re.escape(f"/repos/{app.REPO}") + r"/pulls/7/merge"

    def started(self, agent: str = "codex") -> Path:
        self.jobs += 1
        path = self.tmp / f"start-{self.jobs}.json"
        pub.start_review(self.publisher(), agent, 7, path)
        return path

    def reviewed(self, start: Path, verdict: str = "승인", event: str = "APPROVE", **more: Any) -> dict[str, Any]:
        """A review an app sends through the tool, as it does for real. The other app sends it unless one is named."""
        self.jobs += 1
        agent = more.pop("agent", "codex")
        rows, later = more.pop("rows", (("R1", "충족"), ("R2", "충족"))), more.pop("later", "없다.")
        spec: dict[str, Any] = {"body": summary(verdict, head=self.hub.head, rows=rows, later=later), "event": event, "commit_id": self.hub.head}
        spec.update(comments=[], thread_replies=[], **more)
        pub.submit_review(self.publisher(), agent, 7, spec, self.tmp / f"review-{self.jobs}.posted.json", (), start)
        return self.hub.reviews[-1]

    def seeded(self, state: str, login: str, commit: str = HEAD, body: str = "") -> dict[str, Any]:
        """A review that is on GitHub without having gone through the tool, handed in after every one before it."""
        made = self.hub._row({"on": 7, "body": body, "state": state, "commit_id": commit, "submitted_at": self.hub.when()}, login)
        self.hub.reviews.append(made)
        return made

    def ready(self, agent: str = "codex") -> Path:
        """A pull request an app approved at its head, with the boxes checked off since."""
        start = self.started(agent)
        self.reviewed(start, agent=agent)
        self.hub.pull_body = checked_off("R1", "R2")
        return start

    def merge(self, start: Optional[Path], message: str = MESSAGE, sha: str = HEAD, agent: str = "claude", dry_run: bool = False) -> dict[str, Any]:
        return pub.merge(self.publisher(dry_run), agent, 7, message, sha, start)

    def passes(self, start: Path) -> None:
        """Nothing stands in the way. A dry run runs the same checks and leaves the pull request as it is."""
        before = len(self.sent_writes())
        self.assertEqual(self.merge(start, dry_run=True)["dry_run"], True)
        self.assertEqual(len(self.sent_writes()), before)

    def held(self, start: Optional[Path], *saying: str, **how: Any) -> list[str]:
        """The reasons a merge waits. Nothing may have been written by the run."""
        before = len(self.sent_writes())
        with self.assertRaises(pub.Held) as stop:
            self.merge(start, **how)
        self.assertEqual(len(self.sent_writes()), before)
        self.assertIn("nothing was sent", str(stop.exception))
        for part in saying:
            self.assertTrue(any(part in reason for reason in stop.exception.reasons), (part, stop.exception.reasons))
        return list(stop.exception.reasons)

    def stopped(self, run: Any, saying: str) -> None:
        """A run that stops before it can tell. Nothing may have been written by it."""
        before = len(self.sent_writes())
        with self.assertRaises(pub.PublishError) as stop:
            run()
        self.assertNotIsInstance(stop.exception, pub.Held)
        self.assertIn(saying, str(stop.exception))
        self.assertEqual(len(self.sent_writes()), before)

    def thread(self, number: int = 501, must: bool = True, login: str = CODEX_LOGIN) -> int:
        self.hub.seed_root(7, number, inline(must=must), login)
        return number

    # The request

    def test_an_approved_pull_request_is_merged_by_one_squash_request_at_that_commit(self) -> None:
        start = self.ready()
        self.passes(start)
        report = self.merge(start)
        sent = self.hub.sent("PUT", self.merge_path)
        self.assertEqual([one["body"] for one in sent], [ASKED])
        self.assertEqual(sent[0]["auth"], f"Bearer {support.TOKEN}")
        self.assertEqual([one for one in self.sent_writes() if one["method"] != "POST"], sent)
        self.assertEqual((report["merged"], report["commit"], report["message"], report["head"]), (True, MERGED, "matches", HEAD))
        self.assertTrue(self.hub.merged)
        # Once merged it is not open, so a second run asks for nothing.
        self.held(start, "not open")
        self.assertEqual(len(self.hub.sent("PUT", self.merge_path)), 1)

    def test_only_the_app_that_merges_asks_and_only_for_a_whole_hash(self) -> None:
        start = self.ready()
        self.hub.requests.clear()
        self.stopped(lambda: self.merge(start, agent="codex"), "only the claude app merges")
        self.stopped(lambda: self.merge(start, sha=HEAD[:12]), "the full hash")
        self.assertEqual(self.hub.requests, [])

    def test_call_refuses_a_merge_before_anything_is_sent(self) -> None:
        self.ready()
        self.hub.requests.clear()
        for dry_run in (True, False):
            for method in ("PUT", "POST", "PATCH"):
                with self.assertRaises(pub.PublishError) as stop:
                    pub.call(self.publisher(dry_run), "claude", method, "/pulls/7/merge", ASKED, self.record, ())
                self.assertIn("the merge command", str(stop.exception))
        self.assertEqual(self.hub.requests, [])
        self.assertFalse(self.record.exists())
        self.assertFalse(self.hub.merged)

    # The pull request

    def test_a_pull_request_that_is_closed_or_goes_elsewhere_is_not_merged(self) -> None:
        start = self.ready()
        self.hub.state = "closed"
        self.held(start, "not open")
        self.hub.state, self.hub.merged = "open", True
        self.held(start, "not open")
        self.hub.merged = False
        for base in ("develop", "release/main", "", None):
            self.hub.base = base
            self.held(start, "does not go into main")
        self.hub.base = "main"
        self.passes(start)

    def test_a_head_that_moved_after_the_approval_is_not_merged_in_its_place(self) -> None:
        start = self.ready()
        self.hub.head = NEWER
        self.hub.pull_commits.append(NEWER)
        self.held(start, "the head of the pull request is not the commit named")
        reasons = self.held(start, "the record of the review's start is of another commit", "no approval of this commit", sha=NEWER)
        self.assertFalse(any("the head of the pull request" in reason for reason in reasons))

    def test_a_head_that_moves_while_the_merge_is_asked_for_ends_the_run(self) -> None:
        start = self.ready()
        self.hub.move_head_at = self.hub.writes + 1
        with self.assertRaises(pub.Refused):
            self.merge(start)
        # One request, naming the approved commit. It is not asked again for the new head.
        self.assertEqual([one["body"]["sha"] for one in self.hub.sent("PUT", self.merge_path)], [HEAD])
        self.assertFalse(self.hub.merged)

    # The approval

    def test_registering_another_app_does_not_make_it_an_approver(self) -> None:
        slug = "test-coordinator"
        login = f"{slug}[bot]"
        with mock.patch.dict(app.AGENTS, {"coordinator": {"name": slug}}):
            metadata = support.app_answer(id=4444, slug=slug, name=slug, html_url=f"https://github.com/apps/{slug}")
            app.save_metadata("coordinator", metadata)
            start = self.started()
            self.hub.pull_body = checked_off("R1", "R2")
            self.seeded("APPROVED", login, body=summary("승인"))
            self.held(start, "no approval of this commit", dry_run=True)
            self.held(start, "no approval of this commit")

            # The same approval from the independent app counts. The third app can still block it.
            self.seeded("APPROVED", CODEX_LOGIN, body=summary("승인"))
            self.passes(start)
            self.seeded("CHANGES_REQUESTED", login)
            self.held(start, "asks for changes")
            self.seeded("DISMISSED", login)
            self.held(start, "was dismissed")
            self.seeded("APPROVED", login, body=summary("승인"))
            self.passes(start)
            self.hub.pushed_by = {HEAD: CODEX_LOGIN}
            self.held(start, "every designated approver", "no approval of this commit")

    def test_an_independent_approval_needs_no_metadata_for_other_apps(self) -> None:
        with mock.patch.dict(app.AGENTS, {"coordinator": {"name": "test-coordinator"}}):
            for author, reviewer in ((LOGIN, "codex"), (CODEX_LOGIN, "claude")):
                with self.subTest(reviewer=reviewer):
                    self.hub.author = author
                    self.hub.reviews.clear()
                    self.hub.pull_body = PR_BODY
                    self.passes(self.ready(reviewer))

    def test_only_an_approval_by_an_app_with_no_hand_in_it_at_this_commit_counts(self) -> None:
        start = self.started()
        self.hub.pull_body = checked_off("R1", "R2")
        none = "no approval of this commit from a designated approver who had no hand in it"
        own = "an app approved a pull request it opened, made a commit of or pushed to"
        self.assertFalse(any(own in reason for reason in self.held(start, none)))
        # An account that is no app of this project.
        self.seeded("APPROVED", "someone-else[bot]")
        self.assertFalse(any(own in reason for reason in self.held(start, none)))
        # The app that opened the pull request.
        self.seeded("APPROVED", LOGIN)
        self.held(start, none, own)
        # The other app, but only with a comment, or for an older commit.
        self.seeded("COMMENTED", CODEX_LOGIN)
        self.seeded("APPROVED", CODEX_LOGIN, OLDER)
        self.held(start, none)
        self.hub.pull_body = PR_BODY
        self.reviewed(start)
        self.hub.pull_body = checked_off("R1", "R2")
        self.passes(start)

    def test_an_app_that_opened_the_pull_request_or_made_a_commit_does_not_approve_it(self) -> None:
        start = self.ready()
        own = "an app approved a pull request it opened, made a commit of or pushed to"
        both = "every designated approver opened the pull request, made a commit of it or pushed to its branch"
        for role in (0, 1):
            made = [LOGIN, WEB_FLOW]
            made[role] = CODEX_LOGIN
            self.hub.makers = {OLDER: (made[0], made[1])}
            self.held(start, own, both, "no approval of this commit")
        self.hub.makers = {}
        self.passes(start)
        # A commit that does not say who made it leaves the question open.
        for author, committer in ((None, WEB_FLOW), (LOGIN, None)):
            self.hub.makers = {HEAD: (author, committer)}
            self.held(start, "a commit does not name the account that made it", "no approval of this commit")
        self.hub.makers = {}
        # The pull request is the approving app's own: the other app had no hand in it and is the one left to approve.
        self.hub.author = CODEX_LOGIN
        reasons = self.held(start, own, "no approval of this commit")
        self.assertFalse(any(both in reason for reason in reasons))
        # Opening it is a hand in it, even when somebody else made and pushed every commit.
        self.hub.makers = {sha: ("someone-else", WEB_FLOW) for sha in self.hub.pull_commits}
        self.hub.pushed_by = {sha: "someone-else" for sha in self.hub.pull_commits}
        self.held(start, own, "no approval of this commit")

    def test_the_app_that_merges_approves_a_pull_request_of_the_other_app(self) -> None:
        # The other way round: the other app opened the pull request, made its commits and pushed them.
        self.hub.author = CODEX_LOGIN
        start = self.ready("claude")
        self.assertEqual(self.hub.reviews[-1]["user"]["login"], LOGIN)
        self.passes(start)
        # With a hand of its own in it, the approval of the app that merges does not count either.
        for change in ({"makers": {OLDER: (LOGIN, WEB_FLOW)}}, {"pushed_by": {HEAD: LOGIN}}):
            for name, value in change.items():
                setattr(self.hub, name, value)
            self.held(start, "an app approved a pull request it opened, made a commit of or pushed to", "every designated approver", "no approval of this commit")
            self.hub.makers, self.hub.pushed_by = {}, {}
        report = self.merge(start)
        self.assertEqual((report["merged"], report["head"]), (True, HEAD))
        self.assertEqual(len(self.hub.sent("PUT", self.merge_path)), 1)

    def test_an_app_gives_no_verdict_on_what_it_opened_and_approves_nothing_it_had_a_hand_in(self) -> None:
        start = self.started()
        opened = "an app gives no verdict on a pull request it opened"
        hand = "an app does not approve a pull request it made a commit of or pushed to"
        ask = (("R1", "미충족"), ("R2", "충족"))
        # Its own pull request: GitHub would refuse the verdict only after the replies had left.
        self.hub.author = CODEX_LOGIN
        self.stopped(lambda: self.reviewed(start), opened)
        self.stopped(lambda: self.reviewed(start, "수정 후 승인", "REQUEST_CHANGES", rows=ask), opened)
        self.stopped(lambda: self.reviewed(start, agent="codex"), opened)
        pub.Gate(self.publisher(), "codex", 7).may_judge("COMMENT")
        # The other app's pull request, with one commit the reviewing app made or pushed: GitHub would take the approval.
        self.hub.author = LOGIN
        for change in ({"makers": {OLDER: (CODEX_LOGIN, WEB_FLOW)}}, {"makers": {OLDER: (LOGIN, CODEX_LOGIN)}}, {"pushed_by": {OLDER: CODEX_LOGIN}}):
            for name, value in change.items():
                setattr(self.hub, name, value)
            self.stopped(lambda: self.reviewed(start), hand)
            pub.Gate(self.publisher(), "codex", 7).may_judge("REQUEST_CHANGES")
            self.hub.makers, self.hub.pushed_by = {}, {}
        # What cannot be told is not taken for "no hand in it".
        for change in ({"makers": {HEAD: (None, WEB_FLOW)}}, {"pushed_by": {HEAD: None}}, {"head_repo": app.REPO + "-fork"}):
            for name, value in change.items():
                setattr(self.hub, name, value)
            self.stopped(lambda: self.reviewed(start), "cannot be told; the approval was not sent")
            self.hub.makers, self.hub.pushed_by, self.hub.head_repo = {}, {}, app.REPO
        # A list of commits that does not reach the head names not everyone who made one.
        whole = self.hub.activity()
        for commits in ([OLDER], []):
            self.hub.pushes, self.hub.pull_commits = whole, commits
            self.stopped(lambda: self.reviewed(start), "does not end at the head")
        self.hub.pushes, self.hub.pull_commits = None, [OLDER, HEAD]
        self.assertEqual(self.hub.reviews, [])
        # Both ways it goes through: each app approves what the other one opened.
        self.reviewed(start)
        self.hub.author = CODEX_LOGIN
        self.reviewed(self.started("claude"), agent="claude")
        self.assertEqual([(one["user"]["login"], one["state"]) for one in self.hub.reviews], [(CODEX_LOGIN, "APPROVED"), (LOGIN, "APPROVED")])

    def test_an_app_that_pushed_to_the_branch_does_not_approve_it(self) -> None:
        start = self.ready()
        own = "an app approved a pull request it opened, made a commit of or pushed to"
        untold = "who pushed to the branch of the pull request cannot be told"
        # The commits are the author's, but the other app put one of them on the branch.
        for sha in (OLDER, HEAD):
            self.hub.pushed_by = {sha: CODEX_LOGIN}
            self.held(start, own, "no approval of this commit")
        # Someone who is no app of this project moved the branch: that stands in nobody's way.
        self.hub.pushed_by = {HEAD: "someone-else"}
        self.passes(start)
        self.assertIn("/activity?ref=refs/heads/feat/x&per_page=100", [one["path"][len(f"/repos/{app.REPO}") :] for one in self.hub.requests])
        # What cannot be told: a push without an account, a branch of another repository, a list that may go on,
        # and a list that does not show how the branch came to its head.
        self.hub.pushed_by = {HEAD: None}
        self.held(start, untold, "no approval of this commit")
        self.hub.pushed_by = {}
        self.hub.head_repo = app.REPO + "-fork"
        self.held(start, untold)
        self.hub.head_repo = app.REPO
        for branch in (None, "", 7):
            self.hub.branch = branch
            self.held(start, untold)
        self.hub.branch = "feat/x"
        whole = self.hub.activity()
        self.hub.pushes = whole[1:]
        self.held(start, untold)
        self.hub.pushes = []
        self.held(start, untold)
        self.hub.pushes = whole + [dict(whole[-1], id=number) for number in range(3, pub.PAGE_SIZE + 1)]
        self.assertEqual(len(self.hub.pushes), pub.PAGE_SIZE)
        self.held(start, untold)
        self.hub.pushes = self.hub.pushes[:-1]
        self.passes(start)
        # A list that is not of this branch, or no list at all, is not read as one.
        for rows in ([dict(whole[0], ref="refs/heads/other")] + whole[1:], {"message": "x"}, ["x"]):
            self.hub.pushes = rows  # type: ignore[assignment]
            self.stopped(lambda: self.merge(start), "a list from GitHub has an unexpected form")
        self.hub.pushes = None
        self.hub.failing = "activity"
        self.stopped(lambda: self.merge(start), "Bad Gateway")

    def test_the_last_verdict_of_every_reviewer_is_the_one_that_counts(self) -> None:
        start = self.ready()
        asks, gone = "asks for changes", "was dismissed"
        self.seeded("CHANGES_REQUESTED", "reviewer-a")
        self.held(start, asks)
        # A comment afterwards changes no verdict.
        self.seeded("COMMENTED", "reviewer-a")
        self.held(start, asks)
        self.seeded("APPROVED", "reviewer-a")
        self.passes(start)
        self.seeded("DISMISSED", "reviewer-a")
        self.held(start, gone)
        self.seeded("APPROVED", "reviewer-a")
        self.passes(start)
        # The approval of the other app itself, withdrawn or turned around.
        self.hub.reviews[0]["state"] = "DISMISSED"
        self.held(start, gone, "no approval of this commit")
        self.hub.reviews[0]["state"] = "APPROVED"
        self.passes(start)
        self.seeded("CHANGES_REQUESTED", CODEX_LOGIN)
        self.held(start, asks, "no approval of this commit")

    def test_a_list_of_commits_that_is_not_whole_tells_nothing(self) -> None:
        start = self.ready()
        whole = "the list of commits is not the whole of the pull request"
        # The first commit is the approving app's own, and the list leaves it out or repeats the head in its place.
        self.hub.makers = {OLDER: (CODEX_LOGIN, WEB_FLOW)}
        self.held(start, "an app approved a pull request it opened, made a commit of or pushed to")
        for listed in ([HEAD], [HEAD, HEAD], [OLDER, OLDER, HEAD]):
            self.hub.listed = listed
            self.stopped(lambda: self.merge(start), whole)
            self.stopped(lambda: self.merge(start, dry_run=True), whole)
        # The approval is stopped the same way, before a reply or the verdict leaves.
        self.hub.listed, again = [HEAD], self.started()
        self.stopped(lambda: self.reviewed(again), whole)
        self.hub.listed = None
        self.stopped(lambda: self.reviewed(again), "an app does not approve a pull request it made a commit of or pushed to")
        # A pull request that does not say how many commits it has leaves every list in doubt.
        self.hub.makers = {}
        for count in (None, "2", True, 3):
            self.hub.told = {"commits": count}
            self.stopped(lambda: self.merge(start), whole)
            self.stopped(lambda: self.reviewed(again), whole)
        self.hub.told = {}
        self.passes(start)
        self.assertEqual(len(self.hub.reviews), 1)

    def test_the_last_verdict_is_the_one_handed_in_last_whatever_its_id(self) -> None:
        start = self.ready()
        asks = "asks for changes"
        approval = self.hub.reviews[0]
        # Handed in after the approval, with an id below it: sorted by id, the approval would come last.
        later = self.seeded("CHANGES_REQUESTED", CODEX_LOGIN)
        later["id"] = approval["id"] - 1
        self.held(start, asks, "no approval of this commit")
        # The other way round: the approval is the later one, whatever the ids say.
        later["submitted_at"], approval["submitted_at"] = approval["submitted_at"], later["submitted_at"]
        self.passes(start)
        # Two verdicts of one reviewer at the same time: which came last cannot be told.
        later["submitted_at"] = approval["submitted_at"]
        self.stopped(lambda: self.merge(start), "which verdict a reviewer handed in last cannot be told")
        # A verdict without a time, or with one that is no time. A review that is no verdict needs none.
        odd_list = "a list from GitHub has an unexpected form"
        for odd in (None, "", "2027-01-01", "2027-13-01T00:00:00Z", 1798761600):
            later["submitted_at"] = odd
            self.stopped(lambda: self.merge(start), odd_list)
        # A day no month holds, an hour no day holds, and digits that are not the ten of ASCII: written like a time and sorted like one.
        for odd in ("2027-02-31T00:00:00Z", "2027-02-29T00:00:00Z", "2027-01-01T24:00:00Z", "２０２７-01-01T00:00:00Z", "2027-01-0１T00:00:00Z"):
            later["submitted_at"] = odd
            self.stopped(lambda: self.merge(start), odd_list)
            approval["submitted_at"], kept = odd, approval["submitted_at"]
            later["submitted_at"] = "2027-02-28T23:59:59Z"
            self.stopped(lambda: self.merge(start), odd_list)
            approval["submitted_at"] = kept
        # The day a leap year adds is a day: handed in then, the request for changes is the last word.
        later["submitted_at"] = "2028-02-29T00:00:00Z"
        self.held(start, asks, "no approval of this commit")
        # A state that is neither a verdict nor known to be none leaves the reviewer's last word untold.
        for state in ("", "APPROVED ", "approved", "SOMETHING_NEW"):
            later["state"] = state
            self.stopped(lambda: self.merge(start), odd_list)
        # A review that only comments and one that was not handed in yet change nothing, and need no time.
        later["submitted_at"] = None
        for state in ("COMMENTED", "PENDING"):
            later["state"] = state
            self.passes(start)

    def test_a_login_that_is_blank_names_no_account(self) -> None:
        start = self.ready()
        untold = "who pushed to the branch of the pull request cannot be told"
        unnamed = "a commit does not name the account that made it"
        again = self.started()
        for blank in (" ", "\t", "some one", " someone", "someone\n"):
            self.hub.pushed_by = {HEAD: blank}
            self.held(start, untold, "no approval of this commit")
            self.stopped(lambda: self.reviewed(again), "cannot be told; the approval was not sent")
            self.hub.pushed_by = {}
            for made in ((blank, WEB_FLOW), (LOGIN, blank)):
                self.hub.makers = {HEAD: made}
                self.held(start, unnamed, "no approval of this commit")
                self.stopped(lambda: self.reviewed(again), "cannot be told; the approval was not sent")
            self.hub.makers = {}
            # The one who opened the pull request, and a reviewer.
            self.hub.author = blank
            self.stopped(lambda: self.merge(start), "GitHub's answer about the pull request has an unexpected form")
            self.hub.author = LOGIN
            odd = self.seeded("APPROVED", blank)
            self.stopped(lambda: self.merge(start), "a list from GitHub has an unexpected form")
            self.hub.reviews.remove(odd)
        self.passes(start)
        self.assertEqual(len(self.hub.reviews), 1)

    def test_a_hand_that_was_found_counts_while_another_part_of_the_record_is_missing(self) -> None:
        start = self.ready()
        own = "an app approved a pull request it opened, made a commit of or pushed to"
        both = "every designated approver opened the pull request, made a commit of it or pushed to its branch"
        untold = "who pushed to the branch of the pull request cannot be told"
        unnamed = "a commit does not name the account that made it"
        hand = "an app does not approve a pull request it made a commit of or pushed to"
        again = self.started()
        # The approving app pushed the head, and the row of the first push names nobody.
        self.hub.pushed_by = {HEAD: CODEX_LOGIN, OLDER: None}
        self.held(start, untold, both, own, "no approval of this commit")
        self.stopped(lambda: self.reviewed(again), hand)
        # The same with the commits: it made the first one, and the head does not say who committed it.
        self.hub.pushed_by = {}
        self.hub.makers = {OLDER: (CODEX_LOGIN, WEB_FLOW), HEAD: (LOGIN, None)}
        self.held(start, unnamed, both, own, "no approval of this commit")
        self.stopped(lambda: self.reviewed(again), hand)
        # Nothing found against the approving app, and a part missing: it is not taken for "no hand in it" either.
        self.hub.makers = {HEAD: (LOGIN, None)}
        reasons = self.held(start, unnamed, "no approval of this commit")
        self.assertFalse(any(own in reason or both in reason for reason in reasons))
        self.hub.makers = {}
        self.passes(start)

    # The threads

    def test_every_thread_needs_a_reply(self) -> None:
        start = self.ready()
        self.thread(501, must=False)
        self.thread(502, must=False)
        self.hub.seed_reply(7, 501, answered())
        self.held(start, "1 review thread(s) have no reply")
        self.hub.seed_reply(7, 502, answered("미반영", "설명을 그대로 둔다"))
        self.passes(start)

    def test_a_first_comment_that_cannot_be_read_must_be_fixed(self) -> None:
        start = self.ready()
        self.hub.seed_root(7, 501, "형식 없이 남긴 의견이다.")
        self.hub.seed_reply(7, 501, answered())
        self.held(start, "a comment that must be fixed before the merge is open")
        self.hub.seed_reply(7, 501, settled(), CODEX_LOGIN)
        self.passes(start)

    def test_a_comment_that_must_be_fixed_is_closed_only_by_the_last_word_of_its_author(self) -> None:
        start = self.ready()
        open_ = "a comment that must be fixed before the merge is open"
        self.thread(501)
        self.hub.seed_reply(7, 501, answered())
        self.held(start, open_)
        # Someone else says it is settled, or the reviewer says it is not, or says so without the format.
        self.hub.seed_reply(7, 501, settled(), "someone-else[bot]")
        self.held(start, open_)
        self.hub.seed_reply(7, 501, settled("미해결"), CODEX_LOGIN)
        self.held(start, open_)
        self.hub.seed_reply(7, 501, "해결했다고 본다.", CODEX_LOGIN)
        self.held(start, open_)
        self.hub.seed_reply(7, 501, settled(), CODEX_LOGIN)
        self.passes(start)
        # The author answers once more that it was not taken up: the reviewer's word is no longer the last.
        self.hub.seed_reply(7, 501, answered("미반영", "설명을 그대로 둔다"))
        self.held(start, open_)
        self.assertEqual(self.hub.sent("PUT", self.merge_path), [])

    def test_a_handover_holds_only_for_the_issue_the_author_proposed_and_that_exists(self) -> None:
        start = self.ready()
        self.thread(501)
        agree = lambda number: self.hub.seed_reply(7, 501, settled("이관 동의", issue=number), CODEX_LOGIN)
        propose = lambda number: self.hub.seed_reply(7, 501, answered("이관", issue_link(number)))
        other, nothing, absent = "is not the one the author proposed", "proposes no issue", "is not an issue of this repository"
        propose(12)
        agree(12)
        self.passes(start)
        agree(13)
        self.held(start, other)
        # The author's last reply is the one that counts, and it proposes nothing.
        self.hub.seed_reply(7, 501, answered())
        agree(12)
        self.held(start, nothing)
        # The same number in both, but no such issue: a number nobody has, and the number of a pull request.
        for number in (99, 7):
            propose(number)
            agree(number)
            self.held(start, absent)
        propose(13)
        agree(13)
        self.passes(start)
        # A thread that need not be fixed is read the same way.
        self.thread(601, must=False)
        self.hub.seed_reply(7, 601, answered())
        self.hub.seed_reply(7, 601, settled("이관 동의", issue=12), CODEX_LOGIN)
        self.held(start, "thread 601", nothing)

    # The two versions side by side

    def test_a_comment_and_its_last_word_are_each_read_by_their_own_version(self) -> None:
        start = self.ready()
        open_ = "a comment that must be fixed before the merge is open"
        # A comment of the latest version whose reviewer settled it in the first one, before the second came in.
        self.thread(501)
        self.hub.seed_reply(7, 501, answered())
        self.hub.seed_reply(7, 501, settled_1(head=OLDER), CODEX_LOGIN)
        self.held(start, open_)
        self.hub.seed_reply(7, 501, settled_1("미해결"), CODEX_LOGIN)
        self.held(start, open_)
        self.hub.seed_reply(7, 501, settled_1(), CODEX_LOGIN)
        self.passes(start)
        # And a comment of the first version settled in the latest one.
        self.hub.seed_root(7, 502, inline_1(must=True), CODEX_LOGIN)
        self.hub.seed_reply(7, 502, answered_1())
        self.held(start, open_)
        self.hub.seed_reply(7, 502, settled(head=OLDER), CODEX_LOGIN)
        self.held(start, open_)
        self.hub.seed_reply(7, 502, settled(), CODEX_LOGIN)
        self.passes(start)
        self.assertEqual(self.hub.sent("PUT", self.merge_path), [])

    def test_a_text_that_follows_two_versions_stops_the_merge(self) -> None:
        start = self.ready()
        self.hub.seed_root(7, 501, inline_1(must=True), CODEX_LOGIN)
        self.hub.seed_reply(7, 501, answered_1())
        self.hub.seed_reply(7, 501, settled_1(), CODEX_LOGIN)
        self.passes(start)
        message = self.tmp / "message.txt"
        message.write_text(MESSAGE, encoding="utf-8")
        # The author's reply is not the last word of the thread, and nothing is read from it: it is told apart all the same.
        for kind in ("inline", "author_reply", "reviewer_reply"):
            with mock.patch.object(pub, "_formats", return_value=twofold(self.tmp, kind)):
                for dry_run in (True, False):
                    with self.assertRaises(pub.fmt.Undecided):
                        self.merge(start, dry_run=dry_run)
                code, out, err = self.run_main("merge", "claude", "7", str(message), "--sha", HEAD, "--start", str(start))
                self.assertEqual((code, out), (pub.EXIT_STOPPED, ""), kind)
                self.assertIn("more than one version", err)
            self.assertEqual(self.hub.sent("PUT", self.merge_path), [], kind)

    def test_an_approval_judges_every_item_once_on_either_side_of_the_fold(self) -> None:
        start = self.started()
        rows = (("R1", "충족"), ("R2", "이관"))
        handed = f"- R2 | {issue_link(12)} | 다음 작업에서 다룬다"
        approval = self.reviewed(start, rows=rows, later=handed)
        self.hub.pull_body = checked_off("R1")
        self.passes(start)
        whole = approval["body"]
        wrong = "the approval does not hold as it stands: "
        # An item left out among the rows that are shown, and one left out of the folded block.
        approval["body"] = summary("승인", rows=rows[:1])
        self.held(start, wrong + "facts | id_set_mismatch")
        approval["body"] = summary("승인", rows=rows[1:], later=handed)
        self.held(start, wrong + "facts | id_set_mismatch")
        # The same item on both sides of the fold.
        approval["body"] = whole.replace("- R1 | 충족 | 근거를 확인했다", "- R2 | 충족 | 근거를 확인했다")
        self.assertNotEqual(approval["body"], whole)
        self.assertTrue(any(reason.startswith(wrong) and reason.endswith("duplicate_id") for reason in self.held(start)))
        # A tag of the fold in what a row says, in backticks that are escaped or not. Its name alone folds nothing.
        for tag in ("\\`<details><summary>근거</summary>확인했다</details>\\`", "`<details>`"):
            approval["body"] = whole.replace("- R1 | 충족 | 근거를 확인했다", f"- R1 | 충족 | 태그 {tag}")
            self.assertNotEqual(approval["body"], whole)
            self.assertTrue(any(reason.startswith(wrong) and reason.endswith("unexpected_line") for reason in self.held(start)), tag)
        approval["body"] = whole.replace("- R1 | 충족 | 근거를 확인했다", "- R1 | 충족 | `details` 블록과 `summary` 제목을 확인했다")
        self.assertNotEqual(approval["body"], whole)
        self.passes(start)
        approval["body"] = whole
        self.passes(start)
        self.assertEqual(self.hub.sent("PUT", self.merge_path), [])

    def test_an_approval_counts_the_comments_that_came_with_it(self) -> None:
        start = self.ready()
        approval = self.hub.reviews[-1]
        # A comment that must be fixed and came with the approval itself: the approval said there was none.
        self.hub.seed_root(7, 501, inline(must=True), CODEX_LOGIN)["pull_request_review_id"] = approval["id"]
        self.hub.seed_reply(7, 501, answered())
        self.hub.seed_reply(7, 501, settled(), CODEX_LOGIN)
        self.held(start, "the approval does not hold as it stands: facts | comment_count_mismatch")
        # The same comment from an earlier review does not count against it, and neither does one that came with no review.
        self.hub.roots[-1]["pull_request_review_id"] = approval["id"] + 1000
        self.passes(start)
        self.hub.roots[-1]["pull_request_review_id"] = None
        self.passes(start)

    def test_a_comment_that_does_not_say_which_review_it_came_with_holds_an_approval_that_counts(self) -> None:
        start = self.ready()
        untold = "which review a comment that must be fixed came with cannot be told"
        self.thread(501)
        self.hub.seed_reply(7, 501, answered())
        self.hub.seed_reply(7, 501, settled(), CODEX_LOGIN)
        self.passes(start)
        # The row leaves the review out: the comment may be one the approval came with, and the approval counted none.
        del self.hub.roots[-1]["pull_request_review_id"]
        self.assertEqual(self.held(start), [untold + ", so what the approval counts cannot be read against it"])
        # A comment that need not be fixed is not counted, whatever review it came with.
        self.hub.roots[-1]["body"] = inline()
        self.passes(start)
        self.hub.roots[-1]["body"] = inline(must=True)
        # An approval of the first version counts no comments, so nothing is read against the review of one.
        self.hub.reviews[-1]["body"] = summary_1("승인")
        self.passes(start)
        self.assertEqual(self.hub.sent("PUT", self.merge_path), [])

    def test_a_lookup_that_fails_or_comes_back_incomplete_sends_nothing(self) -> None:
        start = self.ready()
        self.thread(501)
        self.hub.seed_reply(7, 501, answered("이관", issue_link(12)))
        self.hub.seed_reply(7, 501, settled("이관 동의", issue=12), CODEX_LOGIN)
        self.passes(start)
        # Whether the issue a comment is handed on to exists cannot be told.
        for name in ("issues", "commits"):
            self.hub.failing = name
            self.stopped(lambda: self.merge(start), "Bad Gateway")
        self.hub.failing = ""
        # Lists whose rows lack what the checks read: the reviews, then the threads.
        self.hub.blank_lists = 1
        self.stopped(lambda: self.merge(start), "a list from GitHub has an unexpected form")
        self.hub.roots.append({"on": 7, "id": 777, "user": self.hub.user(CODEX_LOGIN)})
        self.stopped(lambda: self.merge(start), "a list from GitHub has an unexpected form")
        self.hub.roots.pop()
        # Commits that do not end at the head, and a pull request that does not say what it is.
        self.hub.pull_commits = [OLDER]
        self.stopped(lambda: self.merge(start), "does not end at the head")
        self.hub.pull_commits = [OLDER, HEAD]
        self.hub.bodiless = True
        self.held(start, "the pull request body is not the one the review started with")
        self.hub.bodiless = False
        # No record of the review's start, or one of another pull request.
        for record in (None, self.tmp / "none.json"):
            self.stopped(lambda: self.merge(record), "the record the approving review started with")
        self.passes(start)

    def test_a_list_of_review_comments_that_is_not_whole_tells_nothing(self) -> None:
        start = self.ready()
        whole = "the list of review comments is not the whole of the pull request's"
        # A first comment that must be fixed and has no reply, and a list that comes back without it.
        self.thread(501)
        self.held(start, "1 review thread(s) have no reply", "a comment that must be fixed before the merge is open")
        self.hub.shown_comments = []
        self.stopped(lambda: self.merge(start), whole)
        self.stopped(lambda: self.merge(start, dry_run=True), whole)
        # A reply that is missing from the list, and a comment the pull request does not count.
        self.hub.seed_reply(7, 501, answered())
        self.hub.seed_reply(7, 501, settled(), CODEX_LOGIN)
        self.hub.shown_comments = None
        self.passes(start)
        self.hub.shown_comments = self.hub.threaded()[:-1]
        self.stopped(lambda: self.merge(start), whole)
        self.hub.shown_comments = None
        # A first comment with no reply that is missing, and a reply of another thread that comes twice:
        # the count is the pull request's, the comments are not.
        self.thread(502)
        rows = [row for row in self.hub.threaded() if row["id"] != 502]
        self.hub.shown_comments = rows + rows[-1:]
        self.assertEqual(len(self.hub.shown_comments), len(self.hub.threaded()))
        self.stopped(lambda: self.merge(start), whole)
        self.stopped(lambda: self.merge(start, dry_run=True), whole)
        self.hub.shown_comments = None
        self.held(start, "1 review thread(s) have no reply", "a comment that must be fixed before the merge is open")
        self.hub.seed_reply(7, 502, answered())
        self.hub.seed_reply(7, 502, settled(), CODEX_LOGIN)
        self.passes(start)
        # Every comment is there and one of them comes twice: that is not the pull request's list either.
        rows = self.hub.threaded()
        self.hub.shown_comments = rows + rows[-1:]
        self.stopped(lambda: self.merge(start), whole)
        self.hub.shown_comments = None
        self.passes(start)
        for count in (None, "6", True, 5, 7):
            self.hub.told = {"review_comments": count}
            self.stopped(lambda: self.merge(start), whole)
        self.hub.told = {}
        self.passes(start)

    def test_what_hides_a_verdict_or_its_evidence_holds_the_merge(self) -> None:
        start = self.ready()
        self.passes(start)
        approval = self.hub.reviews[-1]
        whole = approval["body"]
        wrong = "the approval does not hold as it stands: "
        # The summary of the approval is read again as it stands on GitHub, with the check a new one is held to.
        spoiled = (
            ("`gpt-6.3-astra`", "`<details>`", "invalid_footer"),
            ("변경 전체를 읽었다.", "<!-- 변경 전체를 읽었다.", "unexpected_line"),
            ("변경 전체를 읽었다.", "[메모]: README.md", "unexpected_line"),
            ("변경 전체를 읽었다.", "> 1. [메모\\\n>    근거]: README.md", "unexpected_line"),
            ("변경 전체를 읽었다.", "변경 전체를 [\n ](README.md)에서 읽었다.", "unexpected_line"),
            ("변경 전체를 읽었다.", "변경 전체를 ![\n](test.png)에서 읽었다.", "unexpected_line"),
            ("변경 전체를 읽었다.", "변경 전체를 읽었다.\r\r[메모]: README.md", "unexpected_line"),
            ("`gpt-6.3-astra`", "`a\r\r[메모]: README.md\r\rb`", "invalid_footer"),
            (FOOTER, "\r \n" + FOOTER, "unexpected_line"),
            ("- R1 | 충족 | 근거를 확인했다", "- R1 | 충족 | <sub>근거를 확인했다</sub>", "unexpected_line"),
        )
        for old, new, code in spoiled:
            approval["body"] = whole.replace(old, new)
            self.assertNotEqual(approval["body"], whole)
            self.assertTrue(any(reason.startswith(wrong) and reason.endswith(code) for reason in self.held(start)), new)
        approval["body"] = whole
        self.passes(start)
        # A last word that calls a comment settled while an item of its evidence shows nothing leaves the comment open.
        open_ = "a comment that must be fixed before the merge is open"
        self.thread(501)
        self.hub.seed_reply(7, 501, answered())
        shown = "- 근거: 고친 줄을 확인했다."
        for item in ("[메모]: README.md", "<!-- 테스트도 확인했다."):
            hidden = settled().replace(shown, f"- 근거:\n  - 고친 줄을 확인했다.\n  - {item}")
            self.assertNotEqual(hidden, settled())
            reply = self.hub.seed_reply(7, 501, hidden, CODEX_LOGIN)
            self.held(start, open_)
            # An approval is not sent over it either.
            before = len(self.hub.reviews)
            with self.assertRaises(pub.PublishError):
                self.reviewed(self.started())
            self.assertEqual(len(self.hub.reviews), before)
        self.hub.seed_reply(7, 501, settled(), CODEX_LOGIN)
        self.passes(start)

    def test_a_comment_that_must_be_fixed_is_settled_for_the_head_only(self) -> None:
        start = self.ready()
        moved = "1 comment(s) that must be fixed were settled at a commit that is not the head"
        open_ = "a comment that must be fixed before the merge is open"
        # Settled at an earlier commit: what was settled there is not what would be merged.
        self.thread(501)
        self.hub.seed_reply(7, 501, answered())
        self.hub.seed_reply(7, 501, settled(head=OLDER), CODEX_LOGIN)
        self.held(start, moved, open_)
        self.hub.seed_reply(7, 501, settled(), CODEX_LOGIN)
        self.passes(start)
        # A handover agreed on at an earlier commit is read the same way.
        self.thread(502)
        self.hub.seed_reply(7, 502, answered("이관", issue_link(12)))
        self.hub.seed_reply(7, 502, settled("이관 동의", head=OLDER, issue=12), CODEX_LOGIN)
        self.held(start, moved, open_)
        self.hub.seed_reply(7, 502, settled("이관 동의", issue=12), CODEX_LOGIN)
        self.passes(start)
        # A comment that need not be fixed holds nothing up, wherever it was settled.
        self.thread(601, must=False)
        self.hub.seed_reply(7, 601, answered())
        self.hub.seed_reply(7, 601, settled(head=OLDER), CODEX_LOGIN)
        self.passes(start)
        # An approval is not sent either while a comment that must be fixed stands settled at another commit.
        self.hub.seed_reply(7, 502, settled("이관 동의", head=OLDER, issue=12), CODEX_LOGIN)
        before = len(self.hub.reviews)
        with self.assertRaises(pub.PublishError):
            self.reviewed(self.started())
        self.assertEqual(len(self.hub.reviews), before)

    def test_a_pull_request_that_changes_while_it_is_checked_is_not_merged(self) -> None:
        start = self.ready()
        changed = "the pull request changed while the merge was being checked"
        self.passes(start)
        body = self.hub.pull_body
        # Each of these happens while the last list is read, after everything else passed.
        changes = (
            ("base", "release"),
            ("state", "closed"),
            ("branch", "feat/y"),
            ("head", NEWER),
            ("pull_body", body.replace("시험용 변경이다.", "범위를 넓힌 변경이다.")),
            ("pull_body", checked_off("R1")),
            ("author", "someone-else"),
            ("told", {"commits": 3}),
            ("told", {"review_comments": 1}),
        )
        for name, value in changes:
            kept = getattr(self.hub, name)
            for dry_run in (True, False):
                self.hub.meanwhile["issues"] = lambda name=name, value=value: setattr(self.hub, name, value)
                self.stopped(lambda: self.merge(start, dry_run=dry_run), changed)
                self.assertEqual(self.hub.meanwhile, {})
                setattr(self.hub, name, kept)
        self.assertEqual(self.hub.sent("PUT", self.merge_path), [])
        # Left as it was, it is merged by the one request.
        self.hub.meanwhile["issues"] = lambda: None
        self.assertEqual(self.merge(start)["merged"], True)
        self.assertEqual(len(self.hub.sent("PUT", self.merge_path)), 1)

    def test_a_verdict_or_a_reply_that_changes_while_it_is_checked_stops_the_merge(self) -> None:
        start = self.ready()
        changed = "the pull request changed while the merge was being checked"
        self.thread(501)
        self.hub.seed_reply(7, 501, answered())
        closing = self.hub.seed_reply(7, 501, settled(), CODEX_LOGIN)
        approval, first = self.hub.reviews[0], self.hub.roots[0]
        said = first["body"]
        self.passes(start)

        def dismissed() -> None:
            approval["state"] = "DISMISSED"

        def asked() -> None:
            self.seeded("CHANGES_REQUESTED", "someone-else")

        def reopened() -> None:
            closing["body"] = settled("미해결")

        def edited() -> None:
            first["body"] = inline("다른 문제를 적었다.", must=True)

        def added_late() -> None:
            # Not while the issues are read: once the threads were read for the last time, before the pull request is.
            self.hub.meanwhile["comments"] = lambda: self.hub.seed_root(7, 900, inline(), "someone-else[bot]")

        # Each of these happens while the list of issues is read, after the verdicts and the threads were judged.
        # The head and the body stay as they were, and so does the number of comments in all but the last.
        for happening in (dismissed, asked, reopened, edited, added_late):
            for dry_run in (True, False):
                self.hub.meanwhile["issues"] = happening
                self.stopped(lambda: self.merge(start, dry_run=dry_run), changed)
                self.assertEqual(self.hub.meanwhile, {})
                approval["state"], closing["body"], first["body"] = "APPROVED", settled(), said
                del self.hub.reviews[1:]
                del self.hub.roots[1:]
        self.assertEqual(self.hub.sent("PUT", self.merge_path), [])
        # A review that only comments is no verdict: handed in meanwhile, it changes nothing that was judged.
        self.hub.meanwhile["issues"] = lambda: self.seeded("COMMENTED", "someone-else")
        self.assertEqual(self.merge(start)["merged"], True)
        self.assertEqual(len(self.hub.sent("PUT", self.merge_path)), 1)

    def test_a_comment_whose_author_is_not_named_tells_nothing(self) -> None:
        start = self.ready()
        odd_list = "a list from GitHub has an unexpected form"
        for blank in (" ", "\t", "some one", " someone", "someone\n"):
            # The first comment and the reply that settles it carry the same name, which names nobody.
            self.hub.seed_root(7, 501, inline(must=True), blank)
            self.hub.seed_reply(7, 501, answered())
            self.hub.seed_reply(7, 501, settled(), blank)
            self.stopped(lambda: self.merge(start), odd_list)
            self.stopped(lambda: self.merge(start, dry_run=True), odd_list)
            # Only the reply, then only the first comment.
            self.hub.roots[0]["user"] = self.hub.user(CODEX_LOGIN)
            self.stopped(lambda: self.merge(start), odd_list)
            self.hub.roots[0]["user"], self.hub.review_comments[-1]["user"] = self.hub.user(blank), self.hub.user(CODEX_LOGIN)
            self.stopped(lambda: self.merge(start), odd_list)
            self.hub.roots.clear()
            self.hub.review_comments.clear()
        # An approval is not sent on such a list either.
        self.hub.seed_root(7, 501, inline(must=True), " ")
        before = len(self.hub.reviews)
        self.stopped(lambda: self.reviewed(self.started()), odd_list)
        self.assertEqual(len(self.hub.reviews), before)
        self.hub.roots.clear()
        self.passes(start)

    def test_an_approval_is_not_sent_on_a_list_of_review_comments_that_is_not_whole(self) -> None:
        whole = "the list of review comments is not the whole of the pull request's"
        # Two comments that must be fixed: one was settled at an earlier commit, the other waits for the reviewer's word.
        self.thread(501)
        self.hub.seed_reply(7, 501, answered())
        self.hub.seed_reply(7, 501, settled(head=OLDER), CODEX_LOGIN)
        self.thread(502)
        self.hub.seed_reply(7, 502, answered())
        start = self.started()
        closing: dict[str, Any] = {"body": summary("승인", head=self.hub.head), "event": "APPROVE", "commit_id": self.hub.head}
        closing.update(comments=[], thread_replies=[{"comment_id": 502, "body": settled()}])

        def send(name: str) -> Any:
            return pub.submit_review(self.publisher(), "codex", 7, closing, self.tmp / f"{name}.posted.json", (), start)

        def without_501() -> list[dict[str, Any]]:
            return [row for row in self.hub.threaded() if 501 not in (row["id"], row.get("in_reply_to_id"))]

        # Read whole, the thread that was settled elsewhere holds the approval up.
        before = len(self.sent_writes())
        with self.assertRaises(pub.Misformed):
            send("whole")
        self.assertEqual(len(self.sent_writes()), before)
        # With that thread left out, and with the rest repeated to make up the count, nothing is told: not even the reply leaves.
        rest = without_501()
        padded = (rest * 3)[: len(self.hub.threaded())]
        self.assertEqual(len(padded), len(self.hub.threaded()))
        for number, shown in enumerate((rest, padded)):
            self.hub.shown_comments = shown
            self.stopped(lambda: send(f"short-{number}"), whole)
        self.assertEqual(self.hub.reviews, [])
        # A review that only comments or asks for changes rests on no thread and leaves all the same.
        self.hub.shown_comments = rest
        self.reviewed(start, "의견", "COMMENT")
        self.reviewed(start, "수정 후 승인", "REQUEST_CHANGES", rows=(("R1", "미충족"), ("R2", "충족")))
        self.assertEqual([one["state"] for one in self.hub.reviews], ["COMMENTED", "CHANGES_REQUESTED"])
        self.hub.shown_comments = None
        # Right before the verdict the list is read against the pull request once more. Both threads are closed
        # at the head once the reply of this run is there, and from then on the list comes without one of them.
        self.hub.seed_reply(7, 501, settled(), CODEX_LOGIN)

        def short() -> list[dict[str, Any]]:
            return without_501()

        def padded_late() -> list[dict[str, Any]]:
            return (without_501() * 3)[: len(self.hub.threaded())]

        for name, shown in (("late-short", short), ("late-padded", padded_late)):
            replies = len(self.hub.review_comments)
            self.hub.then[self.hub.writes + 1] = lambda shown=shown: setattr(self.hub, "shown_comments", shown())
            with self.assertRaises(pub.PublishError) as stop:
                send(name)
            self.assertIn(whole, str(stop.exception))
            self.assertIn("the approval was not sent", str(stop.exception))
            # The reply had left by then and stays. The approval did not leave.
            self.assertEqual(len(self.hub.review_comments), replies + 1)
            self.assertEqual([one["state"] for one in self.hub.reviews], ["COMMENTED", "CHANGES_REQUESTED"])
            self.hub.shown_comments = None
            # The author answers once more, so the next run has a reply to send again.
            self.hub.seed_reply(7, 502, answered())
        self.assertEqual(len(padded_late()), len(self.hub.threaded()))

    # The body and its boxes

    def test_the_body_is_the_one_the_approval_judged(self) -> None:
        start = self.ready()
        changed = "the pull request body is not the one the review started with"
        self.hub.pull_body = checked_off("R1", "R2").replace("시험용 변경이다.", "범위를 넓힌 변경이다.")
        self.held(start, changed)
        self.hub.pull_body = checked_off("R1", "R2") + "- [x] R3 | 필수 | 나중에 더한 항목이다\n"
        self.held(start, changed)
        self.hub.pull_body = checked_off("R1", "R2").replace("- [x] R2 | 이관 가능 |", "- [x] R2 | 필수 |")
        self.held(start, changed)
        # The approval as it stands on GitHub no longer judges an item that must be met.
        self.hub.pull_body = checked_off("R1", "R2")
        whole = self.hub.reviews[-1]["body"]
        self.hub.reviews[-1]["body"] = "\n".join(line for line in whole.split("\n") if not line.startswith("- R1 |"))
        self.held(start, "the approval does not hold as it stands")
        self.hub.reviews[-1]["body"] = whole.replace("- R1 | 충족 |", "- R1 | 미충족 |")
        self.held(start, "the approval does not hold as it stands")
        self.hub.reviews[-1]["body"] = whole
        self.passes(start)

    def test_the_boxes_are_checked_for_what_was_met_and_a_handover_is_not_done(self) -> None:
        boxes = "the items checked off in the body are not the ones the approval found met"
        start = self.ready()
        for marks in ((), ("R1",), ("R2",)):
            self.hub.pull_body = checked_off(*marks)
            self.held(start, boxes)
        self.hub.pull_body = checked_off("R1", "R2")
        self.passes(start)
        # A later approval hands the second item on: its box stays empty, and is not counted as done.
        self.hub.pull_body = PR_BODY
        later = f"- R2 | {issue_link(12)} | 다음 작업에서 다룬다"
        self.reviewed(start, rows=(("R1", "충족"), ("R2", "이관")), later=later)
        self.hub.pull_body = checked_off("R1", "R2")
        self.held(start, boxes)
        self.hub.pull_body = checked_off("R1")
        self.passes(start)
        self.merge(start)
        self.assertTrue(self.hub.merged)

    # The message

    def test_the_title_names_this_pull_request_and_the_message_no_co_author(self) -> None:
        start = self.ready()
        self.hub.requests.clear()
        ends = "the title of the commit message must end with (#7)"
        form = "a title, an empty line and a body"
        cases = (
            (MESSAGE.replace(" (#7)", ""), ends),
            (MESSAGE.replace("(#7)", "(#8)"), ends),
            (MESSAGE.replace("(#7)", "(#7) 추가"), ends),
            (MESSAGE.replace("(#7)", "(#77)"), ends),
            (MESSAGE + "\nCo-authored-by: Someone <someone@example.com>\n", "names a co-author"),
            (MESSAGE + "\n  co-AUTHORED-by : Someone <someone@example.com>\n", "names a co-author"),
            ("feat(publish): 시험용 변경 추가 (#7)\n", form),
            ("feat(publish): 시험용 변경 추가 (#7)\n시험용 변경을 더했다.\n", form),
            ("feat(publish): 시험용 변경 추가 (#7)\n\n\n", form),
            ("\n\n시험용 변경을 더했다.\n", form),
            (MESSAGE.replace("\n", "\r\n"), form),
        )
        for message, saying in cases:
            self.stopped(lambda: self.merge(start, message=message), saying)
        # The message is read before anything else is.
        self.assertEqual(self.hub.requests, [])

    def test_a_message_the_rules_catch_is_not_sent(self) -> None:
        start = self.ready()
        self.hub.requests.clear()
        for message in (MESSAGE.replace("시험용 변경을 더했다.", f"시험용 {CATEGORY_SAMPLE} 변경"), MESSAGE.replace("시험용 변경 추가", PHRASE_SAMPLE)):
            with self.assertRaises(pub.Blocked) as caught:
                self.merge(start, message=message)
            self.assertNotIn(CATEGORY_SAMPLE, shown(caught.exception))
            self.assertNotIn(PHRASE_SAMPLE, shown(caught.exception))
        self.assertEqual(self.hub.requests, [])
        self.assertFalse(self.hub.merged)

    # The answer

    def test_a_merge_whose_outcome_is_not_known_is_not_asked_for_again(self) -> None:
        start = self.ready()
        self.hub.trouble = {self.hub.writes + 1: "server error"}
        with self.assertRaises(pub.PublishError) as stop:
            self.merge(start)
        self.assertNotIsInstance(stop.exception, (pub.Held, pub.Refused))
        self.assertIn("its outcome is not known", str(stop.exception))
        self.assertEqual(len(self.hub.sent("PUT", self.merge_path)), 1)

    def test_an_answer_that_does_not_say_merged_is_not_taken_for_one(self) -> None:
        for number, answer in enumerate(({"merged": False, "message": "x"}, {"merged": True}, {"merged": True, "sha": MERGED[:7]}, ["merged"])):
            with self.subTest(number=number):
                self.hub = Hub()
                start = self.ready()
                self.hub.merge_answer = answer
                with self.assertRaises(pub.PublishError) as stop:
                    self.merge(start)
                self.assertIn("look at the pull request before anything else", str(stop.exception))

    def test_the_message_of_the_commit_that_was_made_is_told(self) -> None:
        start = self.ready()
        self.hub.commit_status = 502
        self.assertEqual(self.merge(start)["message"], "not read")
        self.hub = Hub()
        start = self.ready()
        real = self.hub._merge

        def rewritten(match: Any, body: Any) -> tuple[int, Any]:
            answer = real(match, body)
            self.hub.merge_message += "\n\nCo-authored-by: someone"
            return answer

        self.hub.routes = [(method, pattern, rewritten if handler == real else handler) for method, pattern, handler in self.hub.routes]
        self.assertEqual(self.merge(start)["message"], "differs")

    # The bots

    HALF = "carries the login of a bot or its account id, but not both"
    NONE = "no approval of this commit from a designated approver who had no hand in it"
    OWN = "an app approved a pull request it opened, made a commit of or pushed to"

    def only_claude(self) -> None:
        """Leave this environment with the one app: the other is not registered here and may not be acted as."""
        app.keychain_delete("codex", app.load_metadata("codex")["id"], self.keychain)
        app.metadata_path("codex").unlink()
        self.stop_following()
        self.allow_bots("claude")

    def asked_of_main(self) -> list[str]:
        """What the runs asked GitHub about main and its files, in the order they asked."""
        base = f"/repos/{app.REPO}"
        return [one["path"][len(base) :] for one in self.hub.sent("GET", re.escape(base) + r"/(git|contents)/.*")]

    def test_who_the_bots_are_is_read_from_the_commit_main_stands_on(self) -> None:
        ref, tree = "/git/ref/heads/main", f"/git/trees/{MAIN_TREE}?recursive=1"
        start = self.ready()
        self.hub.requests.clear()
        self.passes(start)
        # Main is asked about before the pull request is read, once a run, and the file is the one of the commit it stands on.
        self.assertEqual(self.asked_of_main(), [ref, f"/contents/{BOTS_FILE}?ref={MAIN}", f"/git/commits/{MAIN}", tree])
        gets = [one["path"] for one in self.hub.requests if one["method"] == "GET" and not one["path"].endswith("/installation")]
        self.assertTrue(gets[0].endswith(ref) and gets[1].endswith(f"/contents/{BOTS_FILE}?ref={MAIN}"), gets[:2])
        # The file of this checkout names other accounts and is not asked: the approval that counted is of the one GitHub named.
        checkout = json.loads((ROOT / BOTS_FILE).read_text(encoding="utf-8"))["bots"]
        self.assertEqual(self.hub.reviews[-1]["user"], {"login": CODEX_LOGIN, "id": CODEX_UID})
        self.assertNotIn(CODEX_UID, [one["id"] for one in checkout.values()])
        # Nor is the app registered here: once main names another account, its approval counts for nothing and that account's does.
        other = "another-reviewer[bot]"
        self.hub.ids[other] = 700003
        self.hub.named["bots"]["codex"] = self.hub.user(other)
        self.held(start, self.NONE)
        self.seeded("APPROVED", other, body=summary("승인"))
        self.passes(start)
        # When main moves, the file is asked for at the commit it moved to. No run keeps what another one read.
        del self.hub.reviews[-1]
        self.hub.named["bots"]["codex"] = self.hub.user(CODEX_LOGIN)
        self.hub.main["object"]["sha"] = MAIN_LATER
        self.hub.requests.clear()
        self.passes(start)
        self.assertEqual(self.asked_of_main(), [ref, f"/contents/{BOTS_FILE}?ref={MAIN_LATER}", f"/git/commits/{MAIN_LATER}", tree])
        # An answer that does not name the commit main stands on tells nothing, and neither does a lookup that fails.
        good = self.hub.main
        for answer in (
            {"ref": "refs/heads/main", "object": {"sha": MAIN, "type": "tag"}},
            {"ref": "refs/heads/main", "object": {"sha": MAIN[:12], "type": "commit"}},
            {"ref": "refs/heads/maintenance", "object": {"sha": MAIN, "type": "commit"}},
            {"ref": "refs/heads/main"},
            [good],
        ):
            self.hub.main = answer
            for dry_run in (True, False):
                self.stopped(lambda: self.merge(start, dry_run=dry_run), "GitHub's answer about main has an unexpected form")
        self.hub.main = good
        for failing in ("main", "bots"):
            self.hub.failing = failing
            with self.assertRaises(pub.PublishError) as stop:
                self.merge(start)
            self.assertNotIsInstance(stop.exception, pub.Held)
            self.assertNotIn("is not in the commit", str(stop.exception))
        self.hub.failing = ""
        self.assertEqual(self.hub.sent("PUT", self.merge_path), [])
        # A review reads main as well. It looks at the files of the tool only to approve.
        self.hub = Hub()
        start = self.started()
        self.reviewed(start, "의견", "COMMENT")
        self.assertEqual(self.asked_of_main(), [ref, f"/contents/{BOTS_FILE}?ref={MAIN}"])
        self.hub.requests.clear()
        self.reviewed(start)
        self.assertEqual(self.asked_of_main(), [ref, f"/contents/{BOTS_FILE}?ref={MAIN}", f"/git/commits/{MAIN}", tree])

    def test_a_tool_that_is_not_the_one_main_holds_judges_no_approval_and_no_merge(self) -> None:
        other = "the tool that is running is not the one in the commit main stands on"
        definition = next(name for name in sorted(RUNNING) if name.startswith("formats/"))
        changes: list[dict[str, Optional[str]]] = [{name: "0" * 40} for name in TOOL_FILES]
        changes += [
            {definition: "0" * 40},
            # A definition this checkout has and main lacks, and the other way round, in a version that is there and in one that is not.
            {definition: None},
            {"formats/v1/loosened.json": "0" * 40},
            {"formats/v99/review.json": "0" * 40},
            {TOOL_FILES[0]: None},
        ]

        def differing(change: dict[str, Optional[str]]) -> None:
            held = {**RUNNING, **change}
            self.hub.held_files = {name: sha for name, sha in held.items() if sha is not None}

        start = self.started()
        for change in changes:
            with self.subTest(approval=change):
                differing(change)
                self.stopped(lambda: self.reviewed(start), other)
                self.assertEqual(self.hub.reviews, [])
        # The names git gives the files of this checkout are the ones the tool compares: with those on main, it judges.
        differing({})
        self.reviewed(start)
        self.hub.pull_body = checked_off("R1", "R2")
        self.passes(start)
        for change in changes:
            with self.subTest(merge=change):
                differing(change)
                for dry_run in (True, False):
                    self.stopped(lambda: self.merge(start, dry_run=dry_run), other)
        # What is no part of the tool may differ: a document, a test, a case of a format, the file that names the bots.
        aside = ("README.md", "formats/README.md", "formats/v1/cases/review.json", "tools/publish/README.md", "tools/publish/test_asf_publish.py", BOTS_FILE)
        differing({name: "0" * 40 for name in aside})
        self.passes(start)
        # A list of files that is not whole, or is not of that commit, tells nothing.
        for told, saying in (
            ({"files_told": {"truncated": True}}, "the list of the files of a commit is not whole"),
            ({"files_told": {"truncated": None}}, "the list of the files of a commit is not whole"),
            ({"files_told": {"sha": "0" * 40}}, "the list of the files of a commit is not whole"),
            ({"files_told": {"tree": [{"path": TOOL_FILES[0], "type": "blob"}]}}, "the list of the files of a commit is not whole"),
            ({"commit_told": {"sha": "0" * 40}}, "GitHub's answer about a commit has an unexpected form"),
            ({"commit_told": {"tree": {"sha": MAIN_TREE[:7]}}}, "GitHub's answer about a commit has an unexpected form"),
            ({"failing": "main commit"}, ""),
            ({"failing": "main files"}, ""),
        ):
            for name, value in told.items():
                setattr(self.hub, name, value)
            for dry_run in (True, False):
                self.stopped(lambda: self.merge(start, dry_run=dry_run), saying)
            self.hub.files_told, self.hub.commit_told, self.hub.failing = {}, {}, ""
        self.assertEqual(self.hub.sent("PUT", self.merge_path), [])
        self.assertEqual(self.merge(start)["merged"], True)
        # Only an approval and a merge are judged by the tool of main: what only comments or asks for changes leaves all the same.
        self.hub = Hub()
        start = self.started()
        differing({TOOL_FILES[0]: "0" * 40})
        self.reviewed(start, "의견", "COMMENT")
        self.reviewed(start, "수정 후 승인", "REQUEST_CHANGES", rows=(("R1", "미충족"), ("R2", "충족")))
        self.assertEqual([one["state"] for one in self.hub.reviews], ["COMMENTED", "CHANGES_REQUESTED"])

    def test_a_checkout_whose_tool_was_changed_judges_no_approval_and_no_merge(self) -> None:
        other = "the tool that is running is not the one in the commit main stands on"
        definition = next(name for name in sorted(RUNNING) if name.startswith("formats/"))
        start = self.started()
        # The tool takes a copy of its files for its own, laid out as in the repository. Main holds what this checkout does.
        root = self.tmp.resolve() / "checkout"
        for name in RUNNING:
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, root / name)
        moved = [(module, "__file__", str(root / name)) for module, name in zip((pub, pub.app, pub.fmt), TOOL_FILES)]
        moved += [(pub, "REPO_ROOT", root), (pub.fmt, "DEFAULT_ROOT", root / "formats")]
        for module, name, value in moved:
            patched = mock.patch.object(module, name, value)
            patched.start()
            self.addCleanup(patched.stop)

        def appended(name: str) -> Callable[[], None]:
            kept = (root / name).read_bytes()
            (root / name).write_bytes(kept + b"\n")
            return lambda: (root / name).write_bytes(kept)

        def added(name: str) -> Callable[[], None]:
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text("{}", encoding="utf-8")
            return (root / name).unlink

        def removed(name: str) -> Callable[[], None]:
            kept = (root / name).read_bytes()
            (root / name).unlink()
            return lambda: (root / name).write_bytes(kept)

        # One byte more in a tool or a definition, a definition of its own, and one it lacks.
        changes = [(appended, name) for name in (*TOOL_FILES, definition)]
        changes += [(added, "formats/v1/loosened.json"), (added, "formats/v99/review.json"), (removed, definition)]
        for change, name in changes:
            with self.subTest(approval=(change.__name__, name)):
                undo = change(name)
                self.stopped(lambda: self.reviewed(start), other)
                self.assertEqual(self.hub.reviews, [])
                undo()
        self.reviewed(start)
        self.hub.pull_body = checked_off("R1", "R2")
        self.passes(start)
        for change, name in changes:
            with self.subTest(merge=(change.__name__, name)):
                undo = change(name)
                for dry_run in (True, False):
                    self.stopped(lambda: self.merge(start, dry_run=dry_run), other)
                undo()
        # What the checker does not read is no part of the tool: a case of a format, a document next to the definitions.
        added("formats/v1/cases/extra.json")
        added("formats/notes.json")
        self.passes(start)
        # A tool that was loaded from outside the repository is not one of its files at all.
        with mock.patch.object(pub.fmt, "__file__", str(self.tmp / "asf_formats.py")):
            for dry_run in (True, False):
                self.stopped(lambda: self.merge(start, dry_run=dry_run), "the files of the tool that is running could not be read")
        self.assertEqual(self.hub.sent("PUT", self.merge_path), [])
        self.assertEqual(self.merge(start)["merged"], True)

    def test_without_the_file_or_with_two_bots_under_one_login_or_one_id_nothing_is_judged(self) -> None:
        missing = "the file that names the bots is not in the commit main stands on"
        twice = "the file that names the bots gives two of them one login or one account id"
        odd = "the file that names the bots has an unexpected form"
        unread = "GitHub's answer about a file of main has an unexpected form"
        claude, codex = {"login": LOGIN, "id": CLAUDE_UID}, {"login": CODEX_LOGIN, "id": CODEX_UID}

        def naming(first: Any = claude, second: Any = codex, **more: Any) -> dict[str, Any]:
            return {"version": 1, "bots": {"claude": first, "codex": second}, **more}

        once = json.dumps(naming())
        files: list[tuple[Any, str]] = [
            (None, missing),
            (naming(second={**codex, "login": LOGIN}), twice),
            (naming(second={**codex, "login": LOGIN.upper()}), twice),
            (naming(second={**codex, "id": CLAUDE_UID}), twice),
            (naming(second=claude), twice),
            (naming(first=codex), twice),
            # A file that does not name each bot by one login and one account id, and nothing else.
            ({"version": 1, "bots": {"claude": claude}}, odd),
            ({"version": 1, "bots": {"claude": claude, "codex": codex, "coordinator": {"login": "third[bot]", "id": 700003}}}, odd),
            (naming(second={"login": CODEX_LOGIN}), odd),
            (naming(second={"id": CODEX_UID}), odd),
            (naming(second={**codex, "id": str(CODEX_UID)}), odd),
            (naming(second={**codex, "id": 0}), odd),
            (naming(second={**codex, "id": True}), odd),
            (naming(second={**codex, "id": float(CODEX_UID)}), odd),
            (naming(second={**codex, "login": "some one"}), odd),
            (naming(second={**codex, "login": ""}), odd),
            (naming(second={**codex, "app": 4343}), odd),
            (naming(second=[CODEX_LOGIN, CODEX_UID]), odd),
            ({"version": 2, "bots": {"claude": claude, "codex": codex}}, odd),
            ({"version": True, "bots": {"claude": claude, "codex": codex}}, odd),
            ({"bots": {"claude": claude, "codex": codex}}, odd),
            (naming(approvers=["claude"]), odd),
            ([naming()], odd),
            # A key that comes twice: the second would replace the first unseen.
            (once.replace('"codex":', '"codex": {"login": "someone-else[bot]", "id": 700003}, "codex":'), odd),
            (once[:-1], odd),
            ("", odd),
        ]
        start = self.ready()
        self.passes(start)
        again = self.started()
        for file, saying in files:
            with self.subTest(file=file):
                self.hub.named = file
                for dry_run in (True, False):
                    self.stopped(lambda: self.merge(start, dry_run=dry_run), saying)
                self.stopped(lambda: self.reviewed(again), saying)
                self.stopped(lambda: self.reviewed(again, "의견", "COMMENT"), saying)
        # A file that does not come whole as text is none either: a folder, a link, one too large to be handed out.
        self.hub.named = naming()
        for told in ({"type": "dir"}, {"type": "symlink"}, {"encoding": "none", "content": ""}, {"content": "!!"}, {"content": None}, {"content": base64.b64encode(b"\xff\xfe").decode("ascii")}):
            with self.subTest(told=told):
                self.hub.named_told = told
                for dry_run in (True, False):
                    self.stopped(lambda: self.merge(start, dry_run=dry_run), unread)
                self.stopped(lambda: self.reviewed(again), unread)
        self.hub.named_told = {}
        self.assertEqual(self.hub.sent("PUT", self.merge_path), [])
        self.assertEqual(len(self.hub.reviews), 1)
        self.passes(start)
        # Replies are not sent either while nobody can be told apart.
        self.thread(501)
        replies = [{"comment_id": 501, "body": answered()}]
        for file, saying in files[:3]:
            self.hub.named = file
            self.stopped(lambda: pub.post_replies(self.publisher(), "claude", 7, replies, self.tmp / "replies.posted.json"), saying)
        self.assertEqual(self.hub.review_comments, [])

    def test_where_only_the_app_that_merges_is_registered_both_bots_are_still_judged(self) -> None:
        self.only_claude()
        self.assertEqual((app.allowed_bots(), app.is_registered("claude"), app.is_registered("codex")), (("claude",), True, False))
        message = self.tmp / "squash.txt"
        message.write_text(MESSAGE, encoding="utf-8")
        # The other bot reviewed where its own app is registered. Here its approval is what GitHub shows of it.
        start = self.started("claude")
        self.hub.pull_body = checked_off("R1", "R2")
        self.seeded("APPROVED", "someone-else[bot]", body=summary("승인"))
        self.held(start, self.NONE)
        self.seeded("APPROVED", CODEX_LOGIN, body=summary("승인"))
        self.passes(start)
        # Its hand in the pull request is told as well, from one commit in the middle.
        for change in ({"makers": {OLDER: (CODEX_LOGIN, WEB_FLOW)}}, {"makers": {OLDER: (LOGIN, CODEX_LOGIN)}}, {"pushed_by": {OLDER: CODEX_LOGIN}}):
            for name, value in change.items():
                setattr(self.hub, name, value)
            for dry_run in (True, False):
                self.held(start, self.OWN, "every designated approver", self.NONE, dry_run=dry_run)
            self.hub.makers, self.hub.pushed_by = {}, {}
        # So is an account that is the other bot by half.
        self.hub.pushed_by = {OLDER: "someone-else"}
        self.hub.ids["someone-else"] = CODEX_UID
        self.stopped(lambda: self.merge(start), self.HALF)
        self.hub.pushed_by = {}
        args = ("merge", "claude", "7", str(message), "--sha", HEAD, "--start", str(start))
        code, out, err = self.run_main(*args, "--dry-run")
        self.assertEqual((code, err, json.loads(out)["dry_run"]), (pub.EXIT_OK, "", True))
        code, out, err = self.run_main(*args)
        self.assertEqual((code, err, json.loads(out)["merged"]), (pub.EXIT_OK, "", True))
        self.assertEqual([one["body"] for one in self.hub.sent("PUT", self.merge_path)], [ASKED])
        # The other way round: the other bot opened the pull request, and the app registered here approves and merges it.
        self.hub = Hub()
        self.hub.author = CODEX_LOGIN
        start = self.ready("claude")
        self.assertEqual(self.hub.reviews[-1]["user"], {"login": LOGIN, "id": CLAUDE_UID})
        self.passes(start)
        for change in ({"makers": {OLDER: (LOGIN, WEB_FLOW)}}, {"pushed_by": {OLDER: LOGIN}}):
            for name, value in change.items():
                setattr(self.hub, name, value)
            self.held(start, self.OWN, "every designated approver", self.NONE)
            self.stopped(lambda: self.reviewed(self.started("claude"), agent="claude"), "an app does not approve a pull request it made a commit of or pushed to")
            self.hub.makers, self.hub.pushed_by = {}, {}
        self.assertEqual(self.merge(start)["merged"], True)

    def test_an_account_that_is_a_bot_by_its_login_or_its_account_id_alone_stops_the_run(self) -> None:
        opener, stranger = "contributor", "someone-else[bot]"
        # The login of a bot under another id, and the id of a bot under another login.
        halves = [(login, {login: 999999}) for login in (LOGIN, CODEX_LOGIN)]
        halves += [(stranger, {stranger: number}) for number in (CLAUDE_UID, CODEX_UID)]
        places: dict[str, Callable[[str], Any]] = {
            "opened the pull request": lambda who: setattr(self.hub, "author", who),
            "made a commit": lambda who: self.hub.makers.update({OLDER: (who, WEB_FLOW)}),
            "committed a commit": lambda who: self.hub.makers.update({OLDER: (opener, who)}),
            "pushed": lambda who: self.hub.pushed_by.update({OLDER: who}),
            "approved": lambda who: self.seeded("APPROVED", who, body=summary("승인")),
            "reviewed": lambda who: self.seeded("COMMENTED", who),
            "commented": lambda who: self.hub.seed_root(7, 501, inline(), who),
        }
        for who, ids in halves:
            for place, put in places.items():
                with self.subTest(who=who, ids=ids, place=place):
                    # Somebody who is no bot opened the pull request, made its commits and pushed them. The other app approved it.
                    self.hub = Hub()
                    self.hub.author = opener
                    self.hub.makers = {sha: (opener, WEB_FLOW) for sha in self.hub.pull_commits}
                    self.hub.pushed_by = {sha: opener for sha in self.hub.pull_commits}
                    start = self.ready()
                    self.passes(start)
                    again = self.started()
                    self.hub.ids.update(ids)
                    put(who)
                    for dry_run in (True, False):
                        self.stopped(lambda: self.merge(start, dry_run=dry_run), self.HALF)
                    self.assertEqual(self.hub.sent("PUT", self.merge_path), [])
                    # An approval rests on who opened the pull request, made its commits and pushed them, and on its threads.
                    if place not in ("approved", "reviewed"):
                        sent = len(self.hub.reviews)
                        self.stopped(lambda: self.reviewed(again), self.HALF)
                        self.assertEqual(len(self.hub.reviews), sent)
                    if place == "commented":
                        replies = [{"comment_id": 501, "body": answered()}]
                        self.stopped(lambda: pub.post_replies(self.publisher(), "claude", 7, replies, self.tmp / "replies.posted.json"), self.HALF)
        # An account that names no id at all is not told to be anyone: what it did is not known to be nobody's.
        self.hub = Hub()
        start = self.ready()
        self.hub.ids[WEB_FLOW] = None
        self.held(start, "a commit does not name the account that made it", self.NONE)
        self.hub.ids = {LOGIN: None, CODEX_LOGIN: CODEX_UID}
        self.stopped(lambda: self.merge(start), "GitHub's answer about the pull request has an unexpected form")

    def test_the_app_that_writes_is_the_account_main_names_for_its_bot(self) -> None:
        other = "the app registered here is not the account main names for this bot"
        start = self.started()
        # Main names another account for the bot this app is registered as: under the name it has here it would review as somebody else.
        self.hub.named["bots"]["codex"] = {"login": "renamed-reviewer[bot]", "id": CODEX_UID}
        self.stopped(lambda: self.reviewed(start), other)
        self.stopped(lambda: self.reviewed(start, "의견", "COMMENT"), other)
        self.assertEqual(self.hub.reviews, [])
        self.hub.named["bots"]["codex"] = {"login": CODEX_LOGIN, "id": CODEX_UID}
        self.reviewed(start)
        self.hub.pull_body = checked_off("R1", "R2")
        self.passes(start)
        # The app that merges is held to the same, and so is one that only answers.
        self.hub.named["bots"]["claude"] = {"login": "renamed-merger[bot]", "id": CLAUDE_UID}
        for dry_run in (True, False):
            self.stopped(lambda: self.merge(start, dry_run=dry_run), other)
        self.assertEqual(self.hub.sent("PUT", self.merge_path), [])
        self.thread(501)
        replies = [{"comment_id": 501, "body": answered()}]
        self.stopped(lambda: pub.post_replies(self.publisher(), "claude", 7, replies, self.tmp / "replies.posted.json"), other)
        self.assertEqual(self.hub.review_comments, [])

    def blocked_by_others(self, start: Path) -> None:
        """A reviewer main does not name as a bot asks for changes, or has its approval dismissed, after the approval that counts."""
        for login in ("someone-else", "someone-else[bot]"):
            for state, saying in (("CHANGES_REQUESTED", "the last verdict of 1 reviewer(s) asks for changes"), ("DISMISSED", "the last verdict of 1 reviewer(s) was dismissed")):
                self.seeded(state, login)
                for dry_run in (True, False):
                    self.assertEqual(self.held(start, dry_run=dry_run), [saying])
                # Its next verdict takes the place of that one. An approval of its own counts for nothing, and stands against nothing.
                self.seeded("APPROVED", login, body=summary("승인"))
                self.passes(start)
        self.assertEqual(self.hub.sent("PUT", self.merge_path), [])

    def test_the_last_verdict_of_a_reviewer_who_is_no_approver_holds_the_merge_back(self) -> None:
        with self.subTest(registered="both apps"):
            start = self.ready()
            self.passes(start)
            self.blocked_by_others(start)
            self.assertEqual(self.merge(start)["merged"], True)
        with self.subTest(registered="the app that merges"):
            self.only_claude()
            self.hub = Hub()
            start = self.started("claude")
            self.hub.pull_body = checked_off("R1", "R2")
            self.seeded("APPROVED", CODEX_LOGIN, body=summary("승인"))
            self.passes(start)
            self.blocked_by_others(start)
            self.assertEqual(self.merge(start)["merged"], True)

    def test_either_bot_approves_what_the_other_opened_and_neither_what_it_had_a_hand_in(self) -> None:
        hand = "an app does not approve a pull request it made a commit of or pushed to"
        opened = "an app gives no verdict on a pull request it opened"
        # Both bots may be acted as in this environment, and both apps are registered in it.
        self.assertEqual(set(app.allowed_bots()), {"claude", "codex"})
        self.assertTrue(app.is_registered("claude") and app.is_registered("codex"))
        for opener, agent, approver in ((LOGIN, "codex", CODEX_LOGIN), (CODEX_LOGIN, "claude", LOGIN)):
            with self.subTest(opener=opener, approver=approver):
                self.hub = Hub()
                self.hub.author = opener
                start = self.ready(agent)
                self.assertEqual(self.hub.reviews[-1]["user"], self.hub.user(approver))
                # The bot that approved had no hand in the pull request: whichever of the two opened it, the approval counts.
                self.passes(start)
                # One commit in the middle is a hand in it, whether the bot made it, committed it or pushed it.
                for change in ({"makers": {OLDER: (approver, WEB_FLOW)}}, {"makers": {OLDER: (opener, approver)}}, {"pushed_by": {OLDER: approver}}):
                    for name, value in change.items():
                        setattr(self.hub, name, value)
                    for dry_run in (True, False):
                        self.held(start, self.OWN, self.NONE, dry_run=dry_run)
                    self.stopped(lambda: self.reviewed(self.started(agent), agent=agent), hand)
                    self.hub.makers, self.hub.pushed_by = {}, {}
                # So is opening it, whoever made and pushed the commits.
                self.hub.author = approver
                self.hub.makers = {sha: (opener, WEB_FLOW) for sha in self.hub.pull_commits}
                self.hub.pushed_by = {sha: opener for sha in self.hub.pull_commits}
                for dry_run in (True, False):
                    self.held(start, self.OWN, self.NONE, dry_run=dry_run)
                self.stopped(lambda: self.reviewed(self.started(agent), agent=agent), opened)
                self.hub.author, self.hub.makers, self.hub.pushed_by = opener, {}, {}
                self.assertEqual(self.hub.sent("PUT", self.merge_path), [])
                report = self.merge(start)
                self.assertEqual((report["merged"], report["head"]), (True, HEAD))
                self.assertEqual(len(self.hub.sent("PUT", self.merge_path)), 1)

    # The command line

    def run_main(self, *argv: str) -> tuple[Optional[int], str, str]:
        out, err = io.StringIO(), io.StringIO()
        code: Optional[int]
        with mock.patch.object(pub.Rules, "load", return_value=self.rules), mock.patch.object(app, "_open", self.hub):
            with mock.patch.object(app, "installation_token", return_value=support.TOKEN):
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    try:
                        code = pub.main(list(argv))
                    except SystemExit as stop:
                        code = stop.code if isinstance(stop.code, int) else 1
        return code, out.getvalue(), err.getvalue()

    def test_merge_needs_the_registration_of_the_app_that_merges_and_of_no_other(self) -> None:
        start = self.ready()
        message = self.tmp / "squash.txt"
        message.write_text(MESSAGE, encoding="utf-8")
        args = ("merge", "claude", "7", str(message), "--sha", HEAD, "--start", str(start))
        path = app.metadata_path("claude")
        saved = path.rename(self.tmp / path.name)
        for flags in (("--dry-run",), ()):
            with self.subTest(flags=flags):
                code, out, err = self.run_main(*args, *flags)
                self.assertEqual((code, out), (pub.EXIT_STOPPED, ""))
                self.assertIn("no app is registered for 'claude'", err)
                self.assertEqual(self.hub.sent("PUT", self.merge_path), [])
        saved.rename(path)
        # Who the other approver is comes from main: its app need not be registered where the merge runs.
        app.metadata_path("codex").unlink()
        code, out, err = self.run_main(*args, "--dry-run")
        self.assertEqual((code, err, json.loads(out)["dry_run"]), (pub.EXIT_OK, "", True))
        self.assertEqual(self.hub.sent("PUT", self.merge_path), [])
        code, out, err = self.run_main(*args)
        self.assertEqual((code, err, json.loads(out)["merged"]), (pub.EXIT_OK, "", True))
        self.assertEqual(len(self.hub.sent("PUT", self.merge_path)), 1)

    def test_the_command_takes_the_message_the_commit_and_the_start_record(self) -> None:
        start = self.ready()
        message = self.tmp / "squash.txt"
        message.write_text(MESSAGE, encoding="utf-8")
        args = ("merge", "claude", "7", str(message), "--sha", HEAD, "--start", str(start))
        self.assertEqual(self.run_main(*args[:4])[0], pub.EXIT_USAGE)
        self.assertEqual(self.run_main(*args[:6])[0], pub.EXIT_USAGE)
        self.assertEqual(self.run_main(*args, "--record", "kept.json")[0], pub.EXIT_USAGE)
        self.assertEqual(self.hub.sent("PUT", self.merge_path), [])
        # What stands in the way is told, one reason a line, without the texts that were read.
        self.thread(501)
        code, out, err = self.run_main(*args)
        self.assertEqual((code, out), (pub.EXIT_BLOCKED, ""))
        reasons = ("1 review thread(s) have no reply", "a comment that must be fixed before the merge is open", "the approval does not hold as it stands: facts | approval_blocked")
        self.assertEqual(err, "".join(f"  {reason}\n" for reason in reasons) + "blocked: the merge waits for 3 reason(s); nothing was sent\n")
        self.assertNotIn(inline(must=True).split("\n")[2], err)
        self.hub.roots.clear()
        code, out, err = self.run_main(*args, "--dry-run")
        self.assertEqual((code, err, json.loads(out)["dry_run"]), (pub.EXIT_OK, "", True))
        self.assertEqual(self.hub.sent("PUT", self.merge_path), [])
        code, out, err = self.run_main(*args)
        report = json.loads(out)
        self.assertEqual((code, err), (pub.EXIT_OK, ""))
        self.assertEqual((report["merged"], report["commit"], report["message"]), (True, MERGED, "matches"))
        self.assertEqual([one["body"] for one in self.hub.sent("PUT", self.merge_path)], [ASKED])


class CallTest(PublishCase):
    def call(self, method: str, path: str, body: Any = None, resend: Any = (), dry_run: bool = False) -> dict[str, Any]:
        return pub.call(self.publisher(dry_run), "claude", method, path, body, self.record, resend)

    def test_a_plain_text_write_is_checked_and_sent(self) -> None:
        report = self.call("POST", "/issues/9/labels", {"labels": ["type:test"]})
        self.assertEqual([one["body"] for one in self.sent_writes()], [{"labels": ["type:test"]}])
        self.assertEqual(report["sent"][0]["result"], "sent")
        self.assertEqual(self.call("POST", "/issues/9/labels", {"labels": ["type:test"]})["sent"][0]["result"], "already sent")
        self.assertEqual(len(self.sent_writes()), 1)

    def test_values_keys_and_the_path_are_all_checked(self) -> None:
        encoded = urllib.parse.quote(PHRASE_SAMPLE, safe="")
        self.assertNotIn(PHRASE_SAMPLE, encoded)
        cases = (
            ("POST", "/issues/9/labels", {"labels": ["fine", CATEGORY_SAMPLE]}, "$.labels[1]"),
            ("PATCH", "/issues/9", {"title": "fine", CATEGORY_SAMPLE: "x"}, "$ key 1"),
            ("PATCH", "/issues/9", {"milestone": {"nested": [TOKEN_SAMPLE]}}, "$.milestone.<key 0>[0]"),
            ("DELETE", f"/issues/9/labels/{encoded}", None, "request path"),
        )
        for method, path, body, place in cases:
            with self.assertRaises(pub.Blocked) as caught:
                self.call(method, path, body)
            self.assertEqual([one.place for one in caught.exception.findings], [f"request 1: {place}"])
            for sample in (CATEGORY_SAMPLE, PHRASE_SAMPLE, encoded, TOKEN_SAMPLE):
                self.assertNotIn(sample, shown(caught.exception))
        self.assertEqual(self.hub.requests, [])
        self.assertFalse(self.record.exists())

    def test_the_path_that_leaves_is_the_path_that_was_checked(self) -> None:
        calls = (
            ("POST", "/issues/9/labels", {"labels": ["type:test"]}),
            ("DELETE", "/issues/9/labels/type:test", None),
            ("PATCH", "/issues/9", {"title": "새 제목"}),
        )
        self.hub.on("DELETE", re.escape(f"/repos/{app.REPO}") + r"/issues/9/labels/[^/]+", lambda m, b: (200, []))
        for number, (method, path, body) in enumerate(calls, 1):
            self.record = self.tmp / f"call-{number}.posted.json"
            with mock.patch.object(self.rules, "scan", wraps=self.rules.scan) as scan:
                self.call(method, path, body)
            checked = [item.text for found in scan.call_args_list for item in found.args[0] if item.place == "request 1: request path"]
            sent = self.sent_writes()[-1]["path"]
            self.assertEqual(sent, f"/repos/{app.REPO}{path}")
            self.assertEqual([text.split("\n")[0] for text in checked], [sent])
        self.assertEqual(len(self.sent_writes()), len(calls))

    def test_a_path_that_would_change_on_its_way_out_is_refused(self) -> None:
        # Read as a URL, the path loses the tab, and the name that the check could not see comes back together.
        split = CATEGORY_SAMPLE[:4] + "\t" + CATEGORY_SAMPLE[4:]
        self.assertEqual(self.rules.scan([pub.Item(1, "text", split)]), [])
        for dry_run in (True, False):
            for method, path in (("DELETE", f"/issues/9/labels/{split}"), ("PATCH", f"/labels/{split}")):
                with self.assertRaises(pub.PublishError) as caught:
                    self.call(method, path, {"new_name": "fine"} if method == "PATCH" else None, dry_run=dry_run)
                self.assertNotIsInstance(caught.exception, pub.Blocked)
                self.assertIn("would change on its way out", str(caught.exception))
                self.assertNotIn(CATEGORY_SAMPLE[:4], str(caught.exception))
        self.assertEqual(self.hub.requests, [])
        self.assertFalse(self.record.exists())

    def test_a_path_is_compared_again_at_the_moment_it_is_sent(self) -> None:
        publisher = self.publisher()
        request = pub.make_request(1, "claude", "DELETE", "/issues/9/labels/a\tb")
        publisher._passed.add(request.digest)
        with self.assertRaises(pub.PublishError) as caught:
            publisher.send(request)
        self.assertIn("would change on its way out", str(caught.exception))
        refused = pub.make_request(1, "claude", "DELETE", "/issues/9/labels/a%20b")
        publisher._passed.add(refused.digest)
        with self.assertRaises(pub.PublishError) as caught:
            publisher.send(refused)
        self.assertIn("not one the app may call", str(caught.exception))
        self.assertEqual(self.hub.requests, [])

    def test_git_objects_file_contents_and_reads_are_refused(self) -> None:
        refused = (
            ("POST", "/git/blobs"),
            ("POST", "/git/refs"),
            ("PUT", "/contents/README.md"),
            ("GET", "/issues/9"),
            ("POST", "/issues/9/comments?x=1"),
            ("DELETE", "/labels/bug"),
            ("POST", "/../other/issues"),
            ("POST", f"/repos/{app.REPO}/issues"),
        )
        for method, path in refused:
            with self.assertRaises(pub.PublishError, msg=path):
                self.call(method, path, {"content": "aGVsbG8="})
        with self.assertRaises(pub.PublishError):
            self.call("POST", "/issues", ["not", "an", "object"])
        self.assertEqual(self.hub.requests, [])

    def test_a_call_with_an_unknown_outcome_cannot_be_looked_up(self) -> None:
        self.hub.trouble[1] = "down"
        with self.assertRaises(pub.PublishError):
            self.call("PATCH", "/issues/9", {"title": "새 제목"})
        with self.assertRaises(pub.Unknown) as caught:
            self.call("PATCH", "/issues/9", {"title": "새 제목"})
        self.assertIn("cannot be looked up", str(caught.exception))
        self.assertEqual(self.hub.others, [])
        self.call("PATCH", "/issues/9", {"title": "새 제목"}, resend=[1])
        self.assertEqual(len(self.hub.others), 1)


class BranchCase(PublishCase):
    """A local clone with a branch, and a bare repository that stands in for GitHub."""

    def setUp(self) -> None:
        super().setUp()
        self.local = self.tmp / "local"
        self.local.mkdir()
        git(self.local, "init", "-q", "-b", "main")
        (self.local / "keep.txt").write_text("keep\n", encoding="utf-8")
        (self.local / f"{CATEGORY_SAMPLE}-old.md").write_text("old\n", encoding="utf-8")
        git(self.local, "add", "-A")
        git(self.local, "commit", "-q", "-m", "base")
        self.bare = self.tmp / "remote.git"
        subprocess.run(["git", "clone", "-q", "--bare", str(self.local), str(self.bare)], check=True, capture_output=True)
        self.mirror = support.MirrorGitHub(self.bare)
        git(self.local, "checkout", "-q", "-b", "feat/check")

    def commit(self, message: str, **files: Any) -> str:
        for name, content in files.items():
            target = self.local / name
            if content is None:
                git(self.local, "rm", "-q", name)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                target.write_bytes(content)
            else:
                target.write_text(content, encoding="utf-8")
        git(self.local, "add", "-A")
        git(self.local, "commit", "-q", "-m", message)
        return git(self.local, "rev-parse", "HEAD")

    def push(self, dry_run: bool = False, allow: Any = (), branch: str = "feat/check", runner: Any = None, **more: Any) -> dict[str, Any]:
        publisher = pub.Publisher(self.rules, self.mirror, runner or self.keychain, dry_run)
        return pub.push(publisher, "claude", str(self.local), branch, allow, **more)

    def git_writes(self) -> list[dict[str, Any]]:
        return [r for r in self.mirror.requests if r["method"] != "GET" and "/git/" in r["path"]]


class PushTest(BranchCase):
    def blocked(self, **how: Any) -> Any:
        with self.assertRaises(pub.Blocked) as caught:
            self.push(**how)
        self.assertEqual(self.git_writes(), [])
        self.assertIsNone(self.mirror.has("refs/heads/feat/check"))
        return caught.exception

    def test_clean_commits_are_published_and_a_dry_run_publishes_nothing(self) -> None:
        self.commit("docs: 첫 글", **{"docs/a.md": "내용\n"})
        self.commit("docs: 둘째 글", **{"docs/b.md": "둘째\n", "keep.txt": "keep\nmore\n"})
        report = self.push(dry_run=True)
        self.assertEqual((report["dry_run"], report["commits"]), (True, 2))
        self.assertEqual(self.git_writes(), [])
        self.assertIsNone(self.mirror.has("refs/heads/feat/check"))
        report = self.push()
        self.assertEqual(len(report["pushed"]["commits"]), 2)
        self.assertEqual(git(self.bare, "rev-parse", "feat/check^{tree}"), git(self.local, "rev-parse", "feat/check^{tree}"))

    def test_a_problem_in_the_last_commit_message_alone_stops_before_the_first_object(self) -> None:
        self.commit("docs: 첫 글", **{"docs/a.md": "내용\n"})
        self.commit(f"docs: 둘째 글\n\n{CATEGORY_SAMPLE}", **{"docs/b.md": "둘째\n"})
        stop = self.blocked()
        self.assertEqual([(one.place, one.lines) for one in stop.findings], [("commit 2 of 2: message", (3,))])
        self.assertNotIn(CATEGORY_SAMPLE, shown(stop))

    def test_text_that_a_later_commit_removes_is_still_caught(self) -> None:
        self.commit("docs: 초안", **{"docs/a.md": f"첫 줄\n초안 {TOKEN_SAMPLE}\n"})
        self.commit("docs: 고침", **{"docs/a.md": "첫 줄\n고친 글\n"})
        stop = self.blocked()
        self.assertEqual([(one.place, one.lines) for one in stop.findings], [("commit 1 of 2: docs/a.md", (2,))])

    def test_a_caught_path_is_reported_by_position_only(self) -> None:
        self.commit("docs: 추가", **{f"docs/{CATEGORY_SAMPLE}.md": f"{PHRASE_SAMPLE}\n", "docs/b.md": f"{PHRASE_SAMPLE}\n"})
        stop = self.blocked()
        places = sorted((one.place, one.rule) for one in stop.findings)
        expected = [
            ("commit 1 of 1: docs/b.md", "phrase"),
            ("commit 1 of 1: file 1", "phrase"),
            ("commit 1 of 1: path 1", "internal name"),
        ]
        self.assertEqual(places, expected)
        self.assertNotIn(CATEGORY_SAMPLE, shown(stop))

    def test_a_removed_path_and_the_branch_name_are_checked(self) -> None:
        self.commit("docs: 정리", **{f"{CATEGORY_SAMPLE}-old.md": None})
        stop = self.blocked()
        self.assertEqual([one.place for one in stop.findings], ["commit 1 of 1: path 1"])
        git(self.local, "checkout", "-q", "-b", f"feat/{CATEGORY_SAMPLE}", "main")
        (self.local / "new.md").write_text("새 글\n", encoding="utf-8")
        git(self.local, "add", "-A")
        git(self.local, "commit", "-q", "-m", "docs: 새 글")
        self.mirror.requests.clear()
        with self.assertRaises(pub.Blocked) as caught:
            self.push(branch=f"feat/{CATEGORY_SAMPLE}")
        self.assertEqual([one.place for one in caught.exception.findings], ["branch name"])
        self.assertEqual(self.mirror.requests, [])

    def test_the_branch_name_is_checked_in_every_form_in_which_it_leaves(self) -> None:
        self.commit("docs: 글", **{"docs/a.md": "내용\n"})
        for pattern in (r"^refs/heads/feat/check", r"/git/ref/heads/feat/check", r"/git/refs/heads/feat/check"):
            self.write_rules(categories={"lookup": [pattern]})
            self.rules = pub.Rules.load(self.rules_file, self.gh)
            self.assertEqual(self.rules.scan([pub.Item(1, "text", "feat/check")]), [], pattern)
            with self.assertRaises(pub.Blocked) as caught:
                self.push()
            self.assertEqual([(one.place, one.lines) for one in caught.exception.findings][0][0], "branch name")
            self.assertEqual(self.mirror.requests, [], pattern)

    def test_the_branch_name_leaves_only_in_forms_that_were_checked(self) -> None:
        self.commit("docs: 첫 글", **{"docs/a.md": "내용\n"})
        self.push()
        created = self.mirror.has("refs/heads/feat/check")
        git(self.local, "fetch", "-q", str(self.bare), "feat/check")
        git(self.local, "reset", "-q", "--hard", created)
        self.commit("docs: 둘째 글", **{"docs/b.md": "둘째\n"})
        self.push()
        self.assertNotEqual(self.mirror.has("refs/heads/feat/check"), created)
        forms = set(pub.branch_forms("feat/check"))
        carrying = 0
        for request in self.mirror.requests:
            texts = [request["path"]] + [text for _, text in pub._strings(request["body"])]
            for text in texts:
                if "feat/check" in text:
                    carrying += 1
                    self.assertIn(text, forms)
        self.assertEqual({request["method"] for request in self.mirror.requests if "feat/check" in request["path"]}, {"GET", "PATCH"})
        self.assertGreaterEqual(carrying, 4)

    def test_a_link_is_checked_by_its_stored_target_and_is_not_followed(self) -> None:
        outside = self.tmp / "outside.txt"
        outside.write_text(TOKEN_SAMPLE, encoding="utf-8")
        os.symlink("../outside.txt", self.local / "fine-link")
        self.commit("chore: 링크")
        self.assertEqual(self.push(dry_run=True)["commits"], 1)
        os.symlink(HOME_SAMPLE, self.local / "notes-link")
        self.commit("chore: 둘째 링크")
        stop = self.blocked()
        self.assertEqual([one.place for one in stop.findings], ["commit 2 of 2: notes-link (link target)"])

    def test_a_file_that_is_not_text_needs_the_hash_of_its_content(self) -> None:
        blob = bytes(range(256))
        self.commit("chore: 그림", **{"img.dat": blob})
        stop = self.blocked()
        digest = hashlib.sha256(blob).hexdigest()
        self.assertEqual([one.place for one in stop.findings], ["commit 1 of 1: img.dat"])
        self.assertIn(digest, stop.findings[0].rule)
        self.blocked(allow=[hashlib.sha256(b"other").hexdigest()])
        with self.assertRaises(pub.PublishError):
            self.push(allow=["img.dat"])
        self.assertEqual(self.push(dry_run=True, allow=[digest])["commits"], 1)
        self.commit("chore: 그림 교체", **{"img.dat": blob + b"x"})
        stop = self.blocked(allow=[digest])
        self.assertEqual([one.place for one in stop.findings], ["commit 2 of 2: img.dat"])

    def test_only_the_checked_commits_are_handed_to_the_push(self) -> None:
        first = self.commit("docs: 첫 글", **{"docs/a.md": "내용\n"})
        with mock.patch.object(app, "push", wraps=app.push) as real:
            self.push()
        self.assertEqual(real.call_args.kwargs["expected_commits"], [first])
        self.assertEqual(real.call_args.kwargs["expected_base"], git(self.local, "rev-parse", "main"))

    def test_the_default_branch_is_refused_like_in_the_registration_tool(self) -> None:
        with self.assertRaises(pub.PublishError):
            self.push(branch="main")
        self.assertEqual(self.mirror.requests, [])


REAL_ORIGINS = pub.ORIGINS


class SyncTest(BranchCase):
    BRANCH = "refs/heads/feat/check"
    FOLLOWS = "refs/remotes/origin/feat/check"

    def setUp(self) -> None:
        super().setUp()
        git(self.local, "remote", "add", "origin", str(self.bare))
        here = mock.patch.object(pub, "ORIGINS", (str(self.bare),))
        here.start()
        self.addCleanup(here.stop)
        self.kept = self.local / ".git" / "asf" / "pushed" / "feat%2Fcheck.json"
        # A file that is there already: a fetch that wrote it over would leave it in place with other bytes.
        self.fetched = self.local / ".git" / "FETCH_HEAD"
        self.left: Optional[bytes] = b"left by an earlier fetch\n"
        self.fetched.write_bytes(self.left)
        # However a test ends, stopped or not, the tool has written nothing over that file.
        self.addCleanup(lambda: self.assertEqual(self.fetched.read_bytes() if self.fetched.exists() else None, self.left))

    def two(self) -> tuple[str, str]:
        first = self.commit("docs: 첫 글", **{"docs/a.md": "내용\n"})
        second = self.commit("docs: 둘째 글\n\n본문 한 줄", **{"docs/b.md": "둘째\n", "keep.txt": "keep\nmore\n"})
        return first, second

    def sync(self, dry_run: bool = False, runner: Any = None, **more: Any) -> dict[str, Any]:
        publisher = pub.Publisher(self.rules, self.mirror, runner or self.keychain, dry_run)
        return pub.sync(publisher, "claude", str(self.local), "feat/check", **more)

    def refs(self) -> dict[str, str]:
        rows = git(self.local, "for-each-ref", "--format=%(refname) %(objectname)").splitlines()
        return dict(row.split(" ") for row in rows)

    def state(self) -> tuple[Any, ...]:
        """Everything a run that stops must leave as it was."""
        quiet = lambda *args: subprocess.run([*support.GIT, "-C", str(self.local), *args], capture_output=True).stdout.decode()
        return (
            self.refs(),
            quiet("status", "--porcelain", "--untracked-files=all"),
            quiet("symbolic-ref", "-q", "HEAD"),
            quiet("config", "--get-regexp", r"^branch\."),
            self.fetched.read_bytes() if self.fetched.exists() else None,
            self.kept.read_text(encoding="utf-8") if self.kept.exists() else None,
        )

    def stops(self, saying: str, **how: Any) -> str:
        before, sent = self.state(), len(self.mirror.requests)
        with self.assertRaises(pub.PublishError) as caught:
            self.sync(**how)
        self.assertIn(saying, str(caught.exception))
        self.assertEqual(self.state(), before)
        self.assertEqual([r for r in self.mirror.requests[sent:] if r["method"] != "GET" and "/access_tokens" not in r["path"]], [])
        return str(caught.exception)

    def rewrite(self, change: Any) -> None:
        data = json.loads(self.kept.read_text(encoding="utf-8"))
        change(data)
        self.kept.write_text(json.dumps(data), encoding="utf-8")

    def remote_commit(self, message: str = "docs: 남이 올린 글") -> str:
        """Someone else publishes one more commit on the branch."""
        parent = self.mirror.has(self.BRANCH)
        tree = git(self.bare, "rev-parse", f"{parent}^{{tree}}")
        env = {**os.environ, "GIT_AUTHOR_NAME": "x", "GIT_AUTHOR_EMAIL": "x@example.invalid", "GIT_COMMITTER_NAME": "x", "GIT_COMMITTER_EMAIL": "x@example.invalid"}
        made = git(self.bare, "commit-tree", tree, "-p", str(parent), "-m", message, env=env)
        git(self.bare, "update-ref", self.BRANCH, made)
        return made

    def test_the_branch_moves_onto_the_published_commits_and_the_local_ones_are_kept(self) -> None:
        first, second = self.two()
        pushed = self.push()["pushed"]
        remote = self.mirror.has(self.BRANCH)
        self.assertNotEqual(remote, second)
        # Without the file, too: it must not come into being.
        self.fetched.unlink()
        self.left = None
        report = self.sync()
        backup = f"refs/asf/backup/feat/check/{second}"
        self.assertEqual((report["was"], report["now"], report["commits"]), (second, remote, 2))
        self.assertEqual((report["backup"], report["upstream"]), ({"ref": backup, "commit": second}, "origin/feat/check"))
        refs = self.refs()
        self.assertEqual((refs[self.BRANCH], refs[backup], refs[self.FOLLOWS]), (remote, second, remote))
        self.assertEqual(git(self.local, "rev-parse", "--abbrev-ref", "feat/check@{upstream}"), "origin/feat/check")
        self.assertEqual(git(self.local, "status", "--porcelain", "--untracked-files=all"), "")
        self.assertEqual(git(self.local, "symbolic-ref", "HEAD"), self.BRANCH)
        self.assertFalse((self.local / ".git" / "FETCH_HEAD").exists())
        self.assertEqual([one["remote"] for one in pushed["commits"]], [git(self.local, "rev-parse", "HEAD~1"), remote])
        # The next push sends new commits only.
        self.assertEqual(self.push(dry_run=True)["commits"], 0)
        third = self.commit("docs: 셋째 글", **{"docs/c.md": "셋째\n"})
        self.assertEqual(self.push(dry_run=True)["commits"], 1)
        self.assertEqual([one["local"] for one in self.push()["pushed"]["commits"]], [third])
        self.assertEqual(git(self.bare, "rev-parse", "feat/check~1"), remote)

    def test_a_dry_run_compares_and_changes_no_ref(self) -> None:
        first, second = self.two()
        self.push()
        before = self.state()
        report = self.sync(dry_run=True)
        self.assertEqual((report["dry_run"], report["was"], report["now"], report["commits"]), (True, second, self.mirror.has(self.BRANCH), 2))
        self.assertNotIn("upstream", report)
        self.assertEqual(self.state(), before)
        self.assertEqual(self.fetched.read_bytes(), b"left by an earlier fetch\n")
        # A whole run leaves the file as it was, too.
        self.sync()
        self.assertEqual(self.fetched.read_bytes(), b"left by an earlier fetch\n")

    def test_unsaved_work_stops_it_and_stays_as_it_was(self) -> None:
        self.two()
        self.push()
        (self.local / "keep.txt").write_text("손댄 줄\n", encoding="utf-8")
        self.stops("working tree")
        git(self.local, "add", "keep.txt")
        self.stops("working tree")
        git(self.local, "reset", "-q", "--hard")
        (self.local / "note.txt").write_text("메모\n", encoding="utf-8")
        self.stops("working tree")
        self.assertEqual((self.local / "note.txt").read_text(encoding="utf-8"), "메모\n")

    def test_another_branch_or_a_detached_head_stops_it(self) -> None:
        self.two()
        self.push()
        for move in (["checkout", "-q", "main"], ["checkout", "-q", "--detach", "feat/check"]):
            git(self.local, *move)
            self.stops("not the one checked out")
            git(self.local, "checkout", "-q", "feat/check")
        with self.assertRaises(pub.PublishError) as caught:
            pub.sync(pub.Publisher(self.rules, self.mirror, self.keychain), "claude", str(self.local), "main")
        self.assertIn("default branch", str(caught.exception))

    def test_an_origin_that_is_not_this_repository_is_not_contacted(self) -> None:
        self.two()
        self.push()
        elsewhere = self.tmp / "elsewhere.git"
        subprocess.run(["git", "clone", "-q", "--bare", str(self.bare), str(elsewhere)], check=True, capture_output=True)
        # The copy holds the same branch at the same commit: the hash alone would not tell them apart.
        self.assertEqual(git(elsewhere, "rev-parse", self.BRANCH), self.mirror.has(self.BRANCH))
        git(self.local, "remote", "set-url", "origin", str(elsewhere))
        sent = len(self.mirror.requests)
        said = self.stops("origin is not this repository")
        self.assertNotIn(str(elsewhere), said)
        self.assertEqual(len(self.mirror.requests), sent)
        git(self.local, "remote", "remove", "origin")
        self.stops("origin is not this repository")
        # The real addresses: this repository over HTTPS or SSH, nothing near it.
        git(self.local, "remote", "add", "origin", str(self.bare))
        with mock.patch.object(pub, "ORIGINS", REAL_ORIGINS):
            self.stops("origin is not this repository")
        self.assertEqual(len(REAL_ORIGINS), 6)
        for address in REAL_ORIGINS:
            self.assertTrue(address.endswith((app.REPO, app.REPO + ".git")) and "github.com" in address, address)
        near = (f"https://github.com/{app.REPO}-fork", f"https://github.com/{app.REPO}/", f"http://github.com/{app.REPO}", f"https://example.invalid/{app.REPO}", "")
        for address in near:
            self.assertNotIn(address, REAL_ORIGINS)

    def test_without_the_result_of_a_push_nothing_is_guessed(self) -> None:
        first, second = self.two()
        self.push()
        whole = self.kept.read_text(encoding="utf-8")
        self.kept.unlink()
        self.stops("no record of a push")
        published = json.loads(whole)

        def unfinished(data: dict[str, Any]) -> None:
            data.update(state="publishing", head=None, commits=[{"local": one["local"], "remote": None} for one in data["commits"]])

        cases: list[tuple[Any, str]] = [
            (unfinished, "does not hold the result"),
            (lambda data: data.update(branch="feat/other"), "unexpected form"),
            (lambda data: data.update(version=2), "unexpected form"),
            (lambda data: data.update(head=data["base"]), "unexpected form"),
            (lambda data: data.update(base=data["base"][:12]), "unexpected form"),
            (lambda data: data.update(commits=[]), "unexpected form"),
            (lambda data: data["commits"][0].update(remote=None), "unexpected form"),
            (lambda data: data["commits"][0].update(local=7), "unexpected form"),
            (lambda data: data.update(state="done"), "unexpected form"),
            # A state the tool never writes is not read as a push that did not report how it ended.
            (lambda data: (unfinished(data), data.update(state="done")), "unexpected form"),
            (lambda data: (unfinished(data), data.pop("state")), "unexpected form"),
        ]
        for change, saying in cases:
            self.kept.write_text(whole, encoding="utf-8")
            self.rewrite(change)
            self.stops(saying)
        self.kept.write_text("{ not json", encoding="utf-8")
        self.stops("could not be read")
        self.kept.write_text(json.dumps([published]), encoding="utf-8")
        self.stops("unexpected form")
        self.kept.write_text(whole, encoding="utf-8")
        self.assertEqual(self.sync()["commits"], 2)

    def test_commits_that_are_not_the_pairs_of_the_record_stop_it(self) -> None:
        first = self.commit("docs: 첫 글", **{"docs/a.md": "내용\n"})
        base = git(self.local, "rev-parse", "main")
        self.push()
        whole = self.kept.read_text(encoding="utf-8")
        remote = self.mirror.has(self.BRANCH)
        # Other commits on the same parent: one with another tree, one with another message.
        git(self.local, "checkout", "-q", "-b", "side", "main")
        (self.local / "docs").mkdir(exist_ok=True)
        (self.local / "docs" / "a.md").write_text("다른 내용\n", encoding="utf-8")
        git(self.local, "add", "-A")
        git(self.local, "commit", "-q", "-m", "docs: 첫 글")
        other_tree = git(self.local, "rev-parse", "HEAD")
        git(self.local, "checkout", "-q", "feat/check")
        git(self.local, "branch", "-q", "-D", "side")
        env = {**os.environ, "GIT_AUTHOR_NAME": "x", "GIT_AUTHOR_EMAIL": "x@example.invalid", "GIT_COMMITTER_NAME": "x", "GIT_COMMITTER_EMAIL": "x@example.invalid"}
        other_message = git(self.local, "commit-tree", f"{first}^{{tree}}", "-p", base, "-m", "docs: 다른 제목", env=env)
        for stand_in in (other_tree, other_message):
            git(self.local, "update-ref", self.BRANCH, stand_in)
            git(self.local, "reset", "-q", "--hard")
            self.kept.write_text(whole, encoding="utf-8")
            self.rewrite(lambda data: data["commits"][0].update(local=stand_in))
            self.stops("not the pairs")
        git(self.local, "update-ref", self.BRANCH, first)
        git(self.local, "reset", "-q", "--hard")
        # A base that is not the parent of the pair.
        self.kept.write_text(whole, encoding="utf-8")
        self.rewrite(lambda data: data.update(base=first))
        self.stops("not the pairs")
        self.kept.write_text(whole, encoding="utf-8")
        self.assertEqual((self.sync()["now"], self.refs()[self.BRANCH]), (remote, remote))

    def test_a_pair_whose_commit_is_not_there_stops_it(self) -> None:
        self.two()
        self.push()
        self.rewrite(lambda data: data["commits"][0].update(remote="f" * 40))
        self.stops("not the pairs")

    def test_a_branch_that_moved_on_either_side_stops_it(self) -> None:
        first, second = self.two()
        self.push()
        whole = self.kept.read_text(encoding="utf-8")
        # Locally: one more commit, or one fewer.
        self.commit("docs: 올리지 않은 글", **{"docs/c.md": "셋째\n"})
        self.stops("does not stand on the commits")
        git(self.local, "reset", "-q", "--hard", first)
        self.stops("does not stand on the commits")
        git(self.local, "reset", "-q", "--hard", second)
        # On GitHub: someone published one more commit.
        self.remote_commit()
        self.stops("no longer where the push left it")
        self.assertEqual(self.kept.read_text(encoding="utf-8"), whole)

    def test_the_branch_on_github_is_read_again_right_before_the_refs_change(self) -> None:
        self.two()
        self.push()
        fired: list[int] = []

        def runner(cmd: list[str], **kwargs: Any) -> Any:
            done = self.keychain(cmd, **kwargs)
            if cmd[0] == "git" and "fetch" in cmd and not fired:
                fired.append(1)
                self.remote_commit()
            return done

        self.stops("no longer where the push left it", runner=runner)
        self.assertEqual(fired, [1])

    def test_the_branch_moves_only_from_where_it_was_compared(self) -> None:
        first, second = self.two()
        self.push()
        remote = self.mirror.has(self.BRANCH)
        fired: list[str] = []

        def runner(cmd: list[str], **kwargs: Any) -> Any:
            if cmd[0] == "git" and "update-ref" in cmd and not fired:
                fired.append(self.commit("docs: 끼어든 글", **{"docs/z.md": "끼어듦\n"}))
            return self.keychain(cmd, **kwargs)

        with self.assertRaises(pub.PublishError) as caught:
            self.sync(runner=runner)
        self.assertIn("update-ref", str(caught.exception))
        refs = self.refs()
        # All of it or none: the backup and the ref that follows origin were not made either.
        self.assertEqual(refs[self.BRANCH], fired[0])
        self.assertEqual([name for name in refs if name.startswith(("refs/asf/", "refs/remotes/"))], [])
        self.assertNotIn(remote, refs.values())

    def watching(self, at: Any, then: Any) -> Any:
        """A stand-in for GitHub that runs `then` once, right before the first request `at` picks is answered."""
        fired: list[int] = []

        def opener(req: Any, timeout: Optional[float] = None) -> Any:
            if not fired and at(req):
                fired.append(1)
                then()
            return self.mirror(req, timeout)

        return opener

    def fetched_from(self, cmd: list[str], place: Path) -> None:
        """The fetch names neither origin nor an address: a name of this run, which stands for the address that was compared."""
        alias = cmd[-2]
        self.assertRegex(alias, r"\Aasf-sync-[0-9a-f]{32}:\Z")
        self.assertEqual((cmd[cmd.index("-c") + 1], cmd[-1]), (f"url.{place}.insteadOf={alias}", self.BRANCH))
        self.assertLess(cmd.index("-c"), cmd.index("fetch"))
        self.assertEqual([part for part in cmd if part in ("origin", str(place))], [])

    def follows(self) -> Optional[str]:
        asked = subprocess.run([*support.GIT, "-C", str(self.local), "rev-parse", "--abbrev-ref", "feat/check@{upstream}"], capture_output=True)
        return asked.stdout.decode().strip() if asked.returncode == 0 else None

    def test_what_the_move_needs_is_looked_at_again_right_before_the_first_object(self) -> None:
        self.two()
        elsewhere = self.tmp / "elsewhere.git"
        changes = (
            (lambda: (self.local / "note.txt").write_text("메모\n", encoding="utf-8"), lambda: (self.local / "note.txt").unlink(), "working tree"),
            (lambda: (self.local / "keep.txt").write_text("손댄 줄\n", encoding="utf-8"), lambda: git(self.local, "checkout", "-q", "--", "keep.txt"), "working tree"),
            (lambda: git(self.local, "checkout", "-q", "--detach"), lambda: git(self.local, "checkout", "-q", "feat/check"), "not the one checked out"),
            (lambda: git(self.local, "remote", "set-url", "origin", str(elsewhere)), lambda: git(self.local, "remote", "set-url", "origin", str(self.bare)), "origin is not this repository"),
        )
        for change, undo, saying in changes:
            # While the commits are read for the check, and while the push compares its plan with GitHub once more.
            for moment in ("check", "plan"):
                checking: list[int] = []
                fired: list[int] = []

                def runner(cmd: list[str], **kwargs: Any) -> Any:
                    if cmd[0] == "git" and "cat-file" in cmd and not checking:
                        checking.append(1)
                        if moment == "check":
                            fired.append(1)
                            change()
                    return self.keychain(cmd, **kwargs)

                def late() -> None:
                    fired.append(1)
                    change()

                opener = self.watching(lambda req: moment == "plan" and bool(checking), late)
                with self.assertRaises(pub.PublishError, msg=f"{saying} at {moment}") as caught:
                    pub.push(pub.Publisher(self.rules, opener, runner), "claude", str(self.local), "feat/check", then_sync=True)
                self.assertEqual(fired, [1], f"{saying} at {moment}")
                self.assertIn(saying, str(caught.exception), moment)
                # Not one object left, and no record says that a push began.
                self.assertEqual(self.git_writes(), [], f"{saying} at {moment}")
                self.assertFalse(self.kept.exists(), f"{saying} at {moment}")
                self.assertIsNone(self.mirror.has(self.BRANCH))
                undo()
        # Left alone, the same push goes through.
        self.assertEqual(self.push(then_sync=True)["synced"]["now"], self.mirror.has(self.BRANCH))

    def test_the_fetch_goes_to_the_address_that_was_compared(self) -> None:
        first, second = self.two()
        self.push()
        elsewhere = self.tmp / "elsewhere.git"
        subprocess.run(["git", "clone", "-q", "--bare", str(self.bare), str(elsewhere)], check=True, capture_output=True)
        # The other place has the branch one commit further: a fetch from there would bring that commit along.
        env = {**os.environ, "GIT_AUTHOR_NAME": "x", "GIT_AUTHOR_EMAIL": "x@example.invalid", "GIT_COMMITTER_NAME": "x", "GIT_COMMITTER_EMAIL": "x@example.invalid"}
        tip = git(elsewhere, "rev-parse", self.BRANCH)
        foreign = git(elsewhere, "commit-tree", git(elsewhere, "rev-parse", f"{tip}^{{tree}}"), "-p", tip, "-m", "docs: 다른 곳의 글", env=env)
        git(elsewhere, "update-ref", self.BRANCH, foreign)
        fetches: list[list[str]] = []

        def runner(cmd: list[str], **kwargs: Any) -> Any:
            if cmd[0] == "git" and "fetch" in cmd:
                fetches.append(list(cmd))
            return self.keychain(cmd, **kwargs)

        # Origin is pointed elsewhere while the answer about the branch on GitHub is awaited.
        opener = self.watching(lambda req: "/git/ref/heads/" in req.full_url, lambda: git(self.local, "remote", "set-url", "origin", str(elsewhere)))
        before, whole = self.refs(), self.state()
        with self.assertRaises(pub.PublishError) as caught:
            pub.sync(pub.Publisher(self.rules, opener, runner), "claude", str(self.local), "feat/check")
        # The move is refused by the last look at the clone; the fetch before it went to the address that was compared.
        self.assertIn("origin is not this repository", str(caught.exception))
        self.assertNotIn(str(elsewhere), str(caught.exception))
        self.assertEqual(len(fetches), 1)
        self.fetched_from(fetches[0], self.bare)
        gone = subprocess.run([*support.GIT, "-C", str(self.local), "cat-file", "-e", f"{foreign}^{{commit}}"], capture_output=True)
        self.assertNotEqual(gone.returncode, 0)
        self.assertEqual((self.refs(), self.follows()), (before, None))
        self.assertEqual(self.state(), whole)

    def test_a_rule_that_rewrites_addresses_does_not_turn_the_fetch_elsewhere(self) -> None:
        first, second = self.two()
        self.push()
        elsewhere = self.tmp / "elsewhere.git"
        subprocess.run(["git", "clone", "-q", "--bare", str(self.bare), str(elsewhere)], check=True, capture_output=True)
        env = {**os.environ, "GIT_AUTHOR_NAME": "x", "GIT_AUTHOR_EMAIL": "x@example.invalid", "GIT_COMMITTER_NAME": "x", "GIT_COMMITTER_EMAIL": "x@example.invalid"}
        tip = git(elsewhere, "rev-parse", self.BRANCH)
        foreign = git(elsewhere, "commit-tree", git(elsewhere, "rev-parse", f"{tip}^{{tree}}"), "-p", tip, "-m", "docs: 다른 곳의 글", env=env)
        git(elsewhere, "update-ref", self.BRANCH, foreign)
        rule = f"url.{elsewhere}.insteadOf"
        absent = lambda: subprocess.run([*support.GIT, "-C", str(self.local), "cat-file", "-e", f"{foreign}^{{commit}}"], capture_output=True).returncode != 0
        # What the rule does to a plain fetch of the very address that was compared: it goes elsewhere.
        probe = self.tmp / "probe"
        subprocess.run(["git", "clone", "-q", str(self.bare), str(probe)], check=True, capture_output=True)
        git(probe, "config", rule, str(self.bare))
        git(probe, "fetch", "-q", "--refmap=", "--no-write-fetch-head", str(self.bare), self.BRANCH)
        self.assertEqual(subprocess.run([*support.GIT, "-C", str(probe), "cat-file", "-e", f"{foreign}^{{commit}}"], capture_output=True).returncode, 0)
        # A rule that is there from the start is seen by the first look: nothing is fetched at all.
        git(self.local, "config", rule, str(self.bare))
        fetches: list[list[str]] = []

        def runner(cmd: list[str], **kwargs: Any) -> Any:
            if cmd[0] == "git" and "fetch" in cmd:
                fetches.append(list(cmd))
            return self.keychain(cmd, **kwargs)

        self.stops("origin is not this repository", runner=runner)
        self.assertEqual(fetches, [])
        git(self.local, "config", "--unset", rule)
        # A rule that comes while the answer about the branch on GitHub is awaited does not reach the fetch.
        opener = self.watching(lambda req: "/git/ref/heads/" in req.full_url, lambda: git(self.local, "config", rule, str(self.bare)))
        before, whole = self.refs(), self.state()
        with self.assertRaises(pub.PublishError) as caught:
            pub.sync(pub.Publisher(self.rules, opener, runner), "claude", str(self.local), "feat/check")
        self.assertIn("origin is not this repository", str(caught.exception))
        self.assertEqual(len(fetches), 1)
        self.fetched_from(fetches[0], self.bare)
        self.assertTrue(absent())
        self.assertEqual((self.refs(), self.follows()), (before, None))
        self.assertEqual(self.state(), whole)
        # The published commits did arrive, from the place that was compared.
        self.assertEqual(git(self.local, "cat-file", "-t", str(self.mirror.has(self.BRANCH))), "commit")
        git(self.local, "config", "--unset", rule)
        # The name is made anew for each run: a rule written for one that was seen fits no later one.
        seen = len(fetches)
        for _ in range(2):
            pub.sync(pub.Publisher(self.rules, self.mirror, runner, True), "claude", str(self.local), "feat/check")
        self.assertEqual(len({cmd[-2] for cmd in fetches[seen:]}), 2)
        self.assertEqual(self.sync()["now"], self.mirror.has(self.BRANCH))

    def test_the_clone_is_looked_at_last_before_the_refs_change(self) -> None:
        self.two()
        self.push()
        changes = (
            (lambda: (self.local / "note.txt").write_text("메모\n", encoding="utf-8"), lambda: (self.local / "note.txt").unlink(), "working tree"),
            (lambda: git(self.local, "checkout", "-q", "--detach"), lambda: git(self.local, "checkout", "-q", "feat/check"), "not the one checked out"),
        )
        for change, undo, saying in changes:
            lookups: list[int] = []

            def second_lookup(req: Any) -> bool:
                if "/git/ref/heads/" in req.full_url:
                    lookups.append(1)
                return len(lookups) == 2

            # The change comes while the last answer about the branch on GitHub is awaited.
            before, whole = self.refs(), self.state()
            with self.assertRaises(pub.PublishError) as caught:
                pub.sync(pub.Publisher(self.rules, self.watching(second_lookup, change), self.keychain), "claude", str(self.local), "feat/check")
            self.assertIn(saying, str(caught.exception))
            self.assertEqual(len(lookups), 2)
            self.assertEqual((self.refs(), self.follows()), (before, None), saying)
            undo()
            # With the change taken back, all of it is as it was, the file of an earlier fetch included.
            self.assertEqual(self.state(), whole, saying)
        self.assertEqual(self.sync()["upstream"], "origin/feat/check")

    def test_a_ref_that_needs_no_change_is_still_held_to_what_was_seen(self) -> None:
        first, second = self.two()
        self.push()
        remote = self.mirror.has(self.BRANCH)

        def stopping(cmd: list[str], **kwargs: Any) -> Any:
            if cmd[0] == "git" and any(part.startswith("--set-upstream-to") for part in cmd):
                return subprocess.CompletedProcess(cmd, 1, b"", b"")
            return self.keychain(cmd, **kwargs)

        with self.assertRaises(pub.Unfinished):
            self.sync(runner=stopping)
        # Both refs stand where they should, so the next run has nothing to change on them. Each one moves
        # after it was read and before the transaction.
        for ref, to in ((self.BRANCH, second), (self.FOLLOWS, first)):
            fired: list[int] = []

            def runner(cmd: list[str], **kwargs: Any) -> Any:
                if cmd[0] == "git" and "update-ref" in cmd and "--stdin" in cmd and not fired:
                    fired.append(1)
                    git(self.local, "update-ref", ref, to)
                return self.keychain(cmd, **kwargs)

            with self.assertRaises(pub.PublishError) as caught:
                self.sync(runner=runner)
            self.assertNotIsInstance(caught.exception, pub.Unfinished)
            self.assertIn("update-ref", str(caught.exception))
            self.assertEqual((fired, self.refs()[ref], self.follows()), ([1], to, None), ref)
            self.assertEqual(self.fetched.read_bytes(), b"left by an earlier fetch\n")
            git(self.local, "update-ref", ref, remote)

        # The ref that follows origin moves after the transaction: the last look tells.
        def moving(cmd: list[str], **kwargs: Any) -> Any:
            done = self.keychain(cmd, **kwargs)
            if cmd[0] == "git" and any(part.startswith("--set-upstream-to") for part in cmd):
                git(self.local, "update-ref", self.FOLLOWS, first)
            return done

        with self.assertRaises(pub.Unfinished) as caught:
            self.sync(runner=moving)
        self.assertIn("run sync again", str(caught.exception))
        report = self.sync()
        self.assertEqual((report["upstream"], self.refs()[self.FOLLOWS], self.refs()[self.BRANCH]), ("origin/feat/check", remote, remote))
        self.assertEqual(self.fetched.read_bytes(), b"left by an earlier fetch\n")

    def test_a_backup_ref_taken_by_another_commit_stops_it(self) -> None:
        first, second = self.two()
        self.push()
        backup = f"refs/asf/backup/feat/check/{second}"
        git(self.local, "update-ref", backup, first)
        self.stops("backup ref is taken")
        git(self.local, "update-ref", backup, second)
        self.assertEqual(self.sync()["backup"], {"ref": backup, "commit": second})
        self.assertEqual(self.refs()[backup], second)

    def test_a_run_that_stopped_after_the_refs_moved_is_finished_by_the_next_one(self) -> None:
        first, second = self.two()
        self.push()
        remote = self.mirror.has(self.BRANCH)

        def runner(cmd: list[str], **kwargs: Any) -> Any:
            if cmd[0] == "git" and any(part.startswith("--set-upstream-to") for part in cmd):
                return subprocess.CompletedProcess(cmd, 1, b"", b"")
            return self.keychain(cmd, **kwargs)

        with self.assertRaises(pub.PublishError) as caught:
            self.sync(runner=runner)
        self.assertIn("run sync again", str(caught.exception))
        backup = f"refs/asf/backup/feat/check/{second}"
        self.assertEqual((self.refs()[self.BRANCH], self.refs()[backup]), (remote, second))
        report = self.sync()
        self.assertEqual((report["was"], report["now"], report["upstream"]), (remote, remote, "origin/feat/check"))
        self.assertEqual((self.refs()[self.BRANCH], self.refs()[backup], self.refs()[self.FOLLOWS]), (remote, second, remote))
        # Once more changes nothing.
        before = self.state()
        self.sync()
        self.assertEqual(self.state(), before)

    def test_a_branch_moved_by_hand_gets_the_backup_and_what_it_follows(self) -> None:
        first, second = self.two()
        self.push()
        remote = self.mirror.has(self.BRANCH)
        git(self.local, "fetch", "-q", str(self.bare), "feat/check")
        # That fetch, by hand, wrote the file, in the bytes a fetch by the tool would write as well.
        # What was there is put back, so that a fetch by the tool would show.
        assert self.left is not None
        self.fetched.write_bytes(self.left)
        git(self.local, "reset", "-q", "--hard", str(remote))
        report = self.sync()
        refs = self.refs()
        self.assertEqual((report["was"], refs[report["backup"]["ref"]], refs[self.FOLLOWS]), (remote, second, remote))

    def test_the_branch_name_is_checked_before_the_sync_reads_or_contacts_anything(self) -> None:
        self.two()
        self.push()
        self.write_rules(categories={"lookup": [r"^refs/heads/feat/check"]})
        self.rules = pub.Rules.load(self.rules_file, self.gh)
        before, sent = self.state(), len(self.mirror.requests)
        with self.assertRaises(pub.Blocked) as caught:
            self.sync()
        self.assertEqual([one.place for one in caught.exception.findings], ["branch name"])
        self.assertEqual((self.state(), len(self.mirror.requests)), (before, sent))

    def test_the_result_of_a_push_is_kept_before_the_first_object_and_holds_hashes_only(self) -> None:
        first, second = self.two()
        # A place that cannot be written: nothing leaves.
        (self.tmp / "file").write_text("x", encoding="utf-8")
        with self.assertRaises(pub.PublishError) as caught:
            self.push(record_path=self.tmp / "file" / "pushed.json")
        self.assertIn("could not be written", str(caught.exception))
        self.assertEqual(self.git_writes(), [])
        # A push that fails on its way leaves a record that says so, and the next push starts over.
        self.mirror.wrong_blob = True
        with self.assertRaises(pub.PublishError):
            self.push()
        started = json.loads(self.kept.read_text(encoding="utf-8"))
        self.assertEqual((started["state"], started["head"], started["commits"]), ("publishing", None, [{"local": first, "remote": None}, {"local": second, "remote": None}]))
        self.assertIsNone(self.mirror.has(self.BRANCH))
        self.stops("does not hold the result")
        self.mirror.wrong_blob = False
        report = self.push()
        remote = self.mirror.has(self.BRANCH)
        done = json.loads(self.kept.read_text(encoding="utf-8"))
        self.assertEqual(sorted(done), ["base", "branch", "commits", "head", "state", "version"])
        self.assertEqual((done["state"], done["head"], done["branch"], done["base"]), ("published", remote, "feat/check", git(self.local, "rev-parse", "main")))
        self.assertEqual(done["commits"], [{"local": one["local"], "remote": one["remote"]} for one in report["pushed"]["commits"]])
        self.assertNotIn("글", self.kept.read_text(encoding="utf-8"))
        # Inside the git directory git does not take it for a file of the work.
        self.assertEqual(git(self.local, "status", "--porcelain", "--untracked-files=all"), "")
        self.assertEqual(self.sync()["now"], remote)

    def test_a_record_kept_elsewhere_serves_the_sync_as_well(self) -> None:
        self.two()
        elsewhere = self.tmp / "kept" / "pushed.json"
        self.push(record_path=elsewhere)
        self.assertFalse(self.kept.exists())
        self.stops("no record of a push")
        self.assertEqual(self.sync(record_path=elsewhere)["now"], self.mirror.has(self.BRANCH))

    def test_published_commits_are_not_planned_again(self) -> None:
        self.two()
        self.push()
        sent = len(self.mirror.requests)
        for dry_run in (True, False):
            with self.assertRaises(pub.PublishError) as caught:
                self.push(dry_run=dry_run)
            self.assertIn("run sync", str(caught.exception))
        self.assertEqual(len(self.mirror.requests), sent)
        # A push that did not report how it ended, with the branch on GitHub moved: a hint, no guess.
        self.rewrite(lambda data: data.update(state="publishing", head=None, commits=[{"local": one["local"], "remote": None} for one in data["commits"]]))
        with self.assertRaises(pub.PublishError) as caught:
            self.push()
        self.assertIn("aligning by hand", str(caught.exception))

    def test_a_push_can_move_the_branch_itself(self) -> None:
        first, second = self.two()
        # What the move needs is looked at before anything is published.
        (self.local / "note.txt").write_text("메모\n", encoding="utf-8")
        with self.assertRaises(pub.PublishError) as caught:
            self.push(then_sync=True)
        self.assertIn("working tree", str(caught.exception))
        self.assertEqual(self.mirror.requests, [])
        (self.local / "note.txt").unlink()
        self.assertNotIn("synced", self.push(dry_run=True, then_sync=True))
        self.assertEqual(self.git_writes(), [])
        report = self.push(then_sync=True)
        remote = self.mirror.has(self.BRANCH)
        self.assertEqual((report["synced"]["was"], report["synced"]["now"], self.refs()[self.BRANCH]), (second, remote, remote))
        # Nothing to send: nothing to move.
        again = self.push(then_sync=True)
        self.assertEqual((again["commits"], "pushed" in again, "synced" in again), (0, False, False))

    def test_a_move_that_stops_after_the_push_says_both_and_the_sync_goes_on(self) -> None:
        first, second = self.two()

        def runner(cmd: list[str], **kwargs: Any) -> Any:
            if cmd[0] == "git" and "fetch" in cmd:
                return subprocess.CompletedProcess(cmd, 1, b"", b"")
            return self.keychain(cmd, **kwargs)

        with self.assertRaises(pub.PublishError) as caught:
            self.push(then_sync=True, runner=runner)
        remote = self.mirror.has(self.BRANCH)
        said = str(caught.exception)
        self.assertIn(f"were published, head {remote}", said)
        self.assertIn("Run sync", said)
        self.assertIn("was not moved", said)
        self.assertEqual(self.refs()[self.BRANCH], second)
        self.assertEqual((self.sync()["now"], self.refs()[self.BRANCH]), (remote, remote))

    def test_a_push_that_stops_after_the_refs_moved_does_not_say_the_branch_stayed(self) -> None:
        first, second = self.two()

        def runner(cmd: list[str], **kwargs: Any) -> Any:
            if cmd[0] == "git" and any(part.startswith("--set-upstream-to") for part in cmd):
                return subprocess.CompletedProcess(cmd, 1, b"", b"")
            return self.keychain(cmd, **kwargs)

        with self.assertRaises(pub.PublishError) as caught:
            self.push(then_sync=True, runner=runner)
        remote = self.mirror.has(self.BRANCH)
        said = str(caught.exception)
        self.assertIn(f"were published, head {remote}", said)
        self.assertIn("stands on the published commits", said)
        self.assertIn("run sync again", said)
        self.assertNotIn("was not moved", said)
        backup = f"refs/asf/backup/feat/check/{second}"
        self.assertEqual((self.refs()[self.BRANCH], self.refs()[backup]), (remote, second))
        report = self.sync()
        self.assertEqual((report["was"], report["now"], report["upstream"]), (remote, remote, "origin/feat/check"))


class CliTest(PublishCase):
    def run_main(self, *argv: str, rules: Any = None) -> tuple[Optional[int], str, str]:
        out, err = io.StringIO(), io.StringIO()
        load = mock.patch.object(pub.Rules, "load", side_effect=rules) if rules else mock.patch.object(pub.Rules, "load", return_value=self.rules)
        code: Optional[int]
        with load, mock.patch.object(app, "_open", self.hub), mock.patch.object(app, "installation_token", return_value=support.TOKEN):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                try:
                    code = pub.main(list(argv))
                except SystemExit as stop:
                    code = stop.code if isinstance(stop.code, int) else 1
        return code, out.getvalue(), err.getvalue()

    def test_sync_and_push_take_the_record_and_the_sync_flag(self) -> None:
        parser = pub.build_parser()
        with mock.patch.object(pub, "push", return_value={"commits": 0}) as push, mock.patch.object(pub, "sync", return_value={"commits": 0}) as sync:
            pub.run(parser.parse_args(["push", "claude", "--branch", "feat/x", "--sync", "--record", "kept.json"]), self.rules)
            pub.run(parser.parse_args(["push", "claude", "--branch", "feat/x", "--repo-dir", "clone"]), self.rules)
            pub.run(parser.parse_args(["sync", "codex", "--branch", "feat/x", "--dry-run"]), self.rules)
            pub.run(parser.parse_args(["sync", "claude", "--branch", "feat/x", "--repo-dir", "clone", "--record", "kept.json"]), self.rules)
        self.assertEqual([call.args[1:] for call in push.call_args_list], [("claude", ".", "feat/x", [], True, Path("kept.json")), ("claude", "clone", "feat/x", [], False, None)])
        self.assertEqual([call.args[1:] for call in sync.call_args_list], [("codex", ".", "feat/x", None), ("claude", "clone", "feat/x", Path("kept.json"))])
        self.assertEqual([call.args[0].dry_run for call in sync.call_args_list], [True, False])
        self.assertEqual(self.run_main("sync", "claude")[0], pub.EXIT_USAGE)
        self.assertEqual(self.run_main("sync", "gemini", "--branch", "feat/x")[0], pub.EXIT_USAGE)

    def test_a_bot_this_environment_may_not_act_as_stops_before_the_rules_are_read(self) -> None:
        clean = self.tmp / "clean.md"
        clean.write_text("깨끗한 글\n", encoding="utf-8")
        review = self.tmp / "review.json"
        review.write_text("{}", encoding="utf-8")
        commands = (
            ("comment", "codex", "12", str(clean)),
            ("comment", "codex", "12", str(clean), "--dry-run"),
            ("replies", "codex", "7", str(review)),
            ("review", "codex", "7", str(review)),
            ("review-start", "codex", "7", str(self.tmp / "start.json")),
            ("merge", "codex", "7", str(clean), "--sha", HEAD, "--start", str(review)),
            ("call", "codex", "PATCH", "/issues/12", "--input", str(review)),
            ("push", "codex", "--branch", "feat/x"),
            ("sync", "codex", "--branch", "feat/x"),
        )
        self.stop_following()
        self.allow_bots("claude")
        looked_up, listed = len(self.keychain.calls), len(self.gh.calls)
        for argv in commands:
            out, err = io.StringIO(), io.StringIO()
            with mock.patch.object(pub.Rules, "load", return_value=self.rules) as load, mock.patch.object(app, "_open", self.hub):
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = pub.main(list(argv))
            self.assertEqual((code, out.getvalue()), (pub.EXIT_STOPPED, ""), argv[0])
            self.assertEqual(err.getvalue(), "error: this environment may not act as 'codex'; nothing was read or sent\n", argv[0])
            load.assert_not_called()
        self.assertEqual(self.hub.requests, [])
        self.assertEqual(len(self.gh.calls), listed)
        self.assertEqual(len(self.keychain.calls), looked_up)
        self.assertFalse((self.tmp / "start.json").exists())

    def test_where_two_bots_are_allowed_a_run_without_its_bot_named_stops_the_same_way(self) -> None:
        clean = self.tmp / "clean.md"
        clean.write_text("깨끗한 글\n", encoding="utf-8")
        self.stop_following()
        looked_up = len(self.keychain.calls)
        for named in (None, "codex", "gemini"):
            out, err = io.StringIO(), io.StringIO()
            env = {} if named is None else {app.ACTING_ENV: named}
            with mock.patch.dict(os.environ, env), mock.patch.object(pub.Rules, "load", return_value=self.rules) as load:
                with mock.patch.object(app, "_open", self.hub), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = pub.main(["comment", "claude", "12", str(clean)])
            self.assertEqual((code, out.getvalue()), (pub.EXIT_STOPPED, ""), named)
            self.assertIn(app.ACTING_ENV, err.getvalue())
            load.assert_not_called()
        self.assertEqual(self.hub.requests, [])
        self.assertEqual(len(self.keychain.calls), looked_up)

    def test_checking_files_needs_no_bot(self) -> None:
        clean = self.tmp / "clean.md"
        clean.write_text("깨끗한 글\n", encoding="utf-8")
        self.stop_following()
        (app.config_dir() / app.ALLOWED_FILE).unlink()
        self.assertEqual(self.run_main("check", str(clean))[0], pub.EXIT_OK)

    def test_every_write_the_call_command_allows_has_its_permissions_written_down(self) -> None:
        samples = {
            r"/issues": "/issues",
            r"/issues/\d+": "/issues/12",
            r"/issues/\d+/comments": "/issues/12/comments",
            r"/issues/comments/\d+": "/issues/comments/9",
            r"/issues/\d+/labels": "/issues/12/labels",
            r"/issues/\d+/labels/[^/?#]+": "/issues/12/labels/type:bug",
            r"/pulls": "/pulls",
            r"/pulls/\d+": "/pulls/7",
            r"/pulls/comments/\d+": "/pulls/comments/9",
            r"/pulls/\d+/reviews/\d+": "/pulls/7/reviews/3",
            r"/labels": "/labels",
            r"/labels/[^/?#]+": "/labels/type:bug",
            r"/milestones": "/milestones",
            r"/milestones/\d+": "/milestones/3",
        }
        for method, pattern in pub._CALL_PATHS:
            path = samples[pattern]
            self.assertTrue(re.fullmatch(pattern, path), pattern)
            wanted = app.needs(method, f"/repos/{app.REPO}{path}")
            self.assertIn("write", wanted.values(), f"{method} {pattern}")
            self.assertNotIn("contents", wanted, f"{method} {pattern}")

    def test_exit_codes_tell_caught_from_stopped(self) -> None:
        clean, dirty = self.tmp / "clean.md", self.tmp / "dirty.md"
        clean.write_text("깨끗한 글\n", encoding="utf-8")
        dirty.write_text(f"첫 줄\n{CATEGORY_SAMPLE}\n", encoding="utf-8")
        self.assertEqual(self.run_main("check", str(clean))[0], pub.EXIT_OK)
        code, out, err = self.run_main("check", str(clean), str(dirty))
        self.assertEqual((code, out), (pub.EXIT_BLOCKED, ""))
        self.assertIn("002 file 2 (dirty.md) | internal name | line 2", err)
        self.assertNotIn(CATEGORY_SAMPLE, err)
        failing = pub.PublishError("the rules file could not be read; nothing can be checked")
        code, out, err = self.run_main("check", str(clean), rules=failing)
        self.assertEqual((code, out, err), (pub.EXIT_STOPPED, "", f"error: {failing}\n"))
        self.assertEqual(self.run_main("comment", "gemini", "1", str(clean))[0], pub.EXIT_USAGE)
        self.assertEqual(self.run_main("call", "claude", "GET", "/issues/1")[0], pub.EXIT_USAGE)

    def test_a_file_name_that_is_itself_caught_is_not_printed(self) -> None:
        dirty = self.tmp / f"{CATEGORY_SAMPLE}.md"
        dirty.write_text(f"{PHRASE_SAMPLE}\n", encoding="utf-8")
        code, out, err = self.run_main("check", str(dirty))
        self.assertEqual(code, pub.EXIT_BLOCKED)
        self.assertIn("001 file 1 | phrase | line 1", err)
        self.assertNotIn(CATEGORY_SAMPLE, out + err)

    def test_a_caught_comment_leaves_no_trace_of_the_text(self) -> None:
        source = self.tmp / "comment.md"
        source.write_text(f"글\n{TOKEN_SAMPLE}\n", encoding="utf-8")
        code, out, err = self.run_main("comment", "claude", "5", str(source))
        self.assertEqual((code, out), (pub.EXIT_BLOCKED, ""))
        self.assertNotIn(TOKEN_SAMPLE, err)
        self.assertEqual(self.hub.requests, [])
        self.assertEqual(sorted(path.name for path in self.tmp.glob("comment.md*")), ["comment.md"])

    def test_a_comment_is_sent_once_and_the_record_sits_next_to_the_input(self) -> None:
        source = self.tmp / "comment.md"
        source.write_text("올릴 글\n", encoding="utf-8")
        code, out, err = self.run_main("comment", "claude", "5", str(source), "--dry-run")
        self.assertEqual((code, json.loads(out)["dry_run"], self.hub.issue_comments), (pub.EXIT_OK, True, []))
        self.assertFalse((self.tmp / "comment.md.posted.json").exists())
        code, out, err = self.run_main("comment", "claude", "5", str(source))
        self.assertEqual((code, err), (pub.EXIT_OK, ""))
        self.assertEqual(json.loads(out)["sent"][0]["result"], "sent")
        self.assertTrue((self.tmp / "comment.md.posted.json").exists())
        code, out, err = self.run_main("comment", "claude", "5", str(source))
        self.assertEqual(json.loads(out)["sent"][0]["result"], "already sent")
        self.assertEqual([row["body"] for row in self.hub.issue_comments], ["올릴 글"])
        self.assertNotIn(support.TOKEN, out + err)

    def test_a_stopped_run_and_an_unexpected_failure_print_one_line(self) -> None:
        source = self.tmp / "replies.json"
        source.write_text(json.dumps(ResumeTest.REPLIES, ensure_ascii=False), encoding="utf-8")
        self.hub.trouble[1] = "down"
        code, out, err = self.run_main("replies", "claude", "7", str(source))
        self.assertEqual((code, out, err.count("\n")), (pub.EXIT_STOPPED, "", 1))
        code, out, err = self.run_main("replies", "claude", "7", str(source))
        self.assertEqual(code, pub.EXIT_STOPPED)
        self.assertIn("--resend 1", err)
        code, out, err = self.run_main("replies", "claude", "7", str(source), "--resend", "1")
        self.assertEqual((code, len(self.hub.review_comments)), (pub.EXIT_OK, 3))
        with mock.patch.object(pub, "run", side_effect=RuntimeError(TOKEN_SAMPLE)):
            code, out, err = self.run_main("check", str(source))
        self.assertEqual((code, out, err), (pub.EXIT_STOPPED, "", "error: unexpected failure (RuntimeError)\n"))


if __name__ == "__main__":
    unittest.main()
