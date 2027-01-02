#!/usr/bin/env python3
"""Compare a local project board with repository GET responses. Print a draft only."""

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from http.client import HTTPException
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

REPO = "binaryloader/autonomous-software-factory"
WEB = f"https://github.com/{REPO}"
API = f"https://api.github.com/repos/{REPO}"
STATES = ("Backlog", "Ready", "In Progress", "In Review", "Blocked", "Done")
PAGE_SIZE = 100


class Incomplete(Exception):
    """Only fixed messages and validated numbers may appear in a draft."""


def require(ok, scope):
    if not ok:
        raise Incomplete(scope)


def positive(n):
    return type(n) is int and n > 0


def count(n):
    return type(n) is int and n >= 0


def timestamp(value, scope):
    require(isinstance(value, str) and re.fullmatch(r"[0-9]{4}(-[0-9]{2}){2}T[0-9]{2}(:[0-9]{2}){2}Z", value), scope)
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        raise Incomplete(scope) from None


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "JSON 중복 키")
    return result


def read(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def public_get(path):
    request = Request(API + path, method="GET", headers={"Accept": "application/vnd.github+json"})
    with build_opener(NoRedirect).open(request, timeout=30) as response:
        require(response.status == 200, "GitHub 응답 상태")
        return json.load(response, object_pairs_hook=unique)


def fetch(get, path, scope):
    try:
        return get(path)
    except (OSError, HTTPException, ValueError, KeyError, RecursionError, Incomplete):
        raise Incomplete(scope) from None


def pages(get, path, total, scope):
    require(count(total), scope)
    rows = []
    seen = set()
    separator = "&" if "?" in path else "?"
    for page in range(1, 101):
        url = f"{path}{separator}per_page={PAGE_SIZE}&page={page}"
        batch = fetch(get, url, f"{scope} {page}페이지")
        require(isinstance(batch, list) and len(batch) <= PAGE_SIZE, scope)
        for row in batch:
            require(isinstance(row, dict) and positive(row.get("id")) and row["id"] not in seen, scope)
            seen.add(row["id"])
        rows.extend(batch)
        require(len(rows) <= total, scope)
        if len(batch) < PAGE_SIZE:
            require(len(rows) == total, scope)
            return rows
    raise Incomplete(scope)


def link(kind, number):
    path = "issues" if kind == "issue" else "pull"
    label = "이슈" if kind == "issue" else "PR"
    return f"[{label} #{number}]({WEB}/{path}/{number})"


def board_cards(board):
    scope = "보드 사본의 카드 목록과 건수"
    cards = {}
    rows = board.get("cards")
    require(count(board.get("card_count")) and isinstance(rows, list) and len(rows) == board["card_count"], scope)
    for row in rows:
        require(isinstance(row, dict) and positive(row.get("number")), scope)
        n = row["number"]
        require(row.get("kind") in ("issue", "pr") and n not in cards and row.get("status") in STATES, scope)
        cards[n] = row
    return cards


def inventory(get, board, cards):
    scope = "이슈와 PR 목록"
    issues, pulls = {}, {}
    require(count(board.get("issue_count")) and count(board.get("pr_count")), scope)
    total = board["issue_count"] + board["pr_count"]
    for row in pages(get, "/issues?state=all&sort=created&direction=asc", total, scope):
        n = row.get("number")
        require(positive(n) and n not in issues and n not in pulls and row.get("state") in ("open", "closed"), scope)
        is_pr = "pull_request" in row
        if is_pr:
            require(isinstance(row["pull_request"], dict), scope)
        path = "pull" if is_pr else "issues"
        require(row.get("html_url") == f"{WEB}/{path}/{n}", scope)
        (pulls if is_pr else issues)[n] = row
    require(len(issues) == board["issue_count"] and len(pulls) == board["pr_count"], scope)
    for n, card in cards.items():
        require(n in (issues if card["kind"] == "issue" else pulls), f"보드 카드 #{n}과 저장소 목록")
    return issues, pulls


def prose(body):
    """Skip fenced examples when reading issue fields."""
    fence = None
    for line in (body or "").splitlines():
        if fence:
            if re.fullmatch(r" {0,3}" + fence + fence[0] + r"*\s*", line):
                fence = None
        elif match := re.match(r" {0,3}(`{3,}|~{3,})", line):
            fence = match[1]
        else:
            yield line
    require(not fence, "이슈 본문의 코드 블록")


def implementation(body, pulls):
    """Only a dedicated line links a PR. A citation elsewhere has no effect."""
    scope = "구현 PR 기록"
    require(isinstance(body, str) or body is None, "이슈 본문")
    result = set()
    for line in prose(body):
        if not line.startswith("- 구현 PR:"):
            continue
        value = line.removeprefix("- 구현 PR:").strip()
        label = re.fullmatch(r"\[PR #([1-9][0-9]*)\]\(([^)]+)\)", value)
        if label:
            require(label[2] == f"{WEB}/pull/{label[1]}", scope)
            value = label[2]
        match = re.fullmatch(r"(?:#|" + re.escape(WEB) + r"/pull/)([1-9][0-9]{0,9})", value)
        require(match and int(match[1]) in pulls, scope)
        result.add(int(match[1]))
    return result


def confirmed(body, evidence):
    """Compare the exact checklist texts with the manually verified evidence index."""
    if not isinstance(evidence, dict) or not evidence:
        return False
    conditions = set()
    inside = False
    for line in prose(body):
        if line.startswith("## "):
            inside = bool(re.fullmatch(r"## (?:[0-9]+\. )?완료 조건", line.strip()))
        elif inside and line.strip() and not line.startswith("### "):
            match = re.fullmatch(r"- \[[xX]\] (\S.*)", line.strip())
            if not match or match[1] in conditions:
                return False
            conditions.add(match[1])
    return conditions == evidence.keys() and all(
        isinstance(url, str) and re.fullmatch(re.escape(WEB) + r"/(?:issues|pull)/[1-9][0-9]*(?:#[\w-]+)?", url)
        for url in evidence.values()
    )


@dataclass(frozen=True)
class Pull:
    state: str
    requested: bool = False
    alerts: tuple = ()


def verdicts(rows):
    scope = "리뷰 판정과 제출 시각"
    by_user = {}
    for row in rows:
        state = row.get("state")
        if state in ("COMMENTED", "PENDING"):
            continue
        require(state in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"), scope)
        user = row.get("user")
        require(isinstance(user, dict) and isinstance(user.get("login"), str) and user["login"].strip(), scope)
        sha = row.get("commit_id")
        require(isinstance(sha, str) and re.fullmatch("[0-9a-f]{40}", sha), scope)
        at = timestamp(row.get("submitted_at"), scope)
        by_user.setdefault(user["login"].lower(), []).append((at, state, sha))
    last = []
    for own in by_user.values():
        own.sort(reverse=True)
        require(len(own) == 1 or own[0][0] != own[1][0], scope)
        last.append(own[0])
    return last


def review_status(get, number, row, reviews):
    for key, field in (("requested_reviewers", "login"), ("requested_teams", "slug")):
        require(isinstance(row.get(key), list), "리뷰 요청 목록")
        for item in row[key]:
            require(isinstance(item, dict) and isinstance(item.get(field), str) and item[field].strip(), "리뷰 요청 목록")
    record = reviews.get(str(number)) if isinstance(reviews, dict) else None
    require(isinstance(record, dict) and "request" in record, "리뷰 요청 기록")
    request = record["request"]
    requested_at = None
    if request is not None:
        require(positive(request), "리뷰 요청 댓글 번호")
        comments = pages(get, f"/issues/{number}/comments", row.get("comments"), "PR 일반 댓글 목록")
        for item in comments:
            if "issue_url" in item:
                require(item["issue_url"] == f"{API}/issues/{number}", "일반 댓글의 PR 번호")
        comment = next((c for c in comments if c["id"] == request), None)
        require(comment is not None, "리뷰 요청 댓글")
        requested_at = timestamp(comment.get("created_at"), "리뷰 요청 시각")
    rows = pages(get, f"/pulls/{number}/reviews", record.get("count"), "리뷰 목록")
    for item in rows:
        if "pull_request_url" in item:
            require(item["pull_request_url"] == f"{API}/pulls/{number}", "리뷰의 PR 번호")
    latest = verdicts(rows)
    pending = bool(row["requested_reviewers"] or row["requested_teams"])
    return pending, requested_at, latest


def inspect_pull(get, number, listed, reviews):
    scope = "PR 상태와 머지 여부"
    row = fetch(get, f"/pulls/{number}", scope)
    require(isinstance(row, dict) and row.get("number") == number and positive(row["number"]), scope)
    require(row.get("html_url") == listed["html_url"] and row.get("state") == listed["state"], scope)
    require(type(row.get("merged")) is bool, scope)
    if row["state"] == "closed":
        return Pull("머지" if row["merged"] else "머지 없이 종료")
    require(not row["merged"], scope)
    head = row.get("head")
    sha = head.get("sha") if isinstance(head, dict) else None
    require(isinstance(sha, str) and re.fullmatch("[0-9a-f]{40}", sha), "HEAD")
    require(type(row.get("mergeable")) is bool, "대상 브랜치와의 충돌 여부")
    pending, requested_at, latest = review_status(get, number, row, reviews)
    alerts = []
    if not row["mergeable"]:
        alerts.append("대상 브랜치와 충돌한다. 충돌을 해결하고 새 HEAD에서 다시 검토한다.")
    if any(state == "APPROVED" and commit == sha for _, state, commit in latest):
        alerts.append("최신 HEAD에 승인이 남아 있다. 독립 승인과 나머지 머지 조건을 확인한다.")
    unanswered = requested_at is not None and not any(
        at >= requested_at and commit == sha and state in ("APPROVED", "CHANGES_REQUESTED")
        for at, state, commit in latest
    )
    if pending or unanswered:
        alerts.append("리뷰 요청 뒤 판정을 기다린다. 리뷰어에게 최신 HEAD의 판정을 요청한다.")
    if alerts:
        alerts.insert(0, f"HEAD `{sha}`")
    return Pull("열림", pending or requested_at is not None, tuple(alerts))


def decide(issue, record, linked):
    require(isinstance(record, dict) and "updated_at" in issue, "작업 기록")
    timestamp(issue["updated_at"], "마지막 활동 시각")
    require(record.get("updated_at") == issue["updated_at"], "작업 기록과 이슈의 수정 시각")
    fields = {"owner", "order", "started", "blocked", "remaining"}
    require(record.keys() <= fields | {"updated_at", "evidence"}, "작업 기록 필드")
    for name in fields:
        if name in record:
            require(isinstance(record[name], str) and record[name].strip(), "작업 기록")
    if issue["state"] == "closed":
        if record.get("remaining") or record.get("blocked") or any(p.state == "열림" for p in linked):
            return None, "이슈를 닫았지만 남은 작업이 있다.", "이슈를 다시 열어야 하는지 확인한다."
        if not confirmed(issue["body"], record.get("evidence")):
            return None, "완료 조건별 근거를 확인하지 못했다.", "체크한 항목과 근거를 대조한다."
        return "Done", "이슈를 닫았고 완료 조건별 근거를 확인했다.", "종료 기록을 보드에 반영한다."
    if record.get("blocked"):
        return "Blocked", "진행을 막는 사유를 기록했다.", "막힌 사유를 확인하고 조정을 요청한다."
    if any(p.requested for p in linked):
        return "In Review", "열린 구현 PR에 리뷰를 요청했다.", "리뷰 결과와 후속 조치를 확인한다."
    if record.get("remaining"):
        return "In Progress", "남은 작업을 기록했다.", "남은 검증과 종료 보고를 확인한다."
    if any(p.state == "머지" for p in linked):
        return "In Progress", "머지 뒤 이슈가 열려 있다.", "완료 조건과 종료 보고를 확인한다."
    if record.get("started"):
        return "In Progress", "착수 기록이 있다.", "진행 상황과 남은 작업을 기록한다."
    if linked:
        return "In Progress", "구현 PR이 있다.", "진행 상황과 남은 작업을 확인한다."
    if record.get("owner") and record.get("order"):
        return "Ready", "착수 순서와 담당을 정했다.", "작업을 시작하면 착수 기록을 남긴다."
    return "Backlog", "담당이나 착수 순서가 빠져 있다.", "착수 대상과 순서를 정한다."


def issue_line(issue, record, current, numbers, inspected):
    require(all(n in inspected for n in numbers), "연결된 구현 PR")
    status, reason, action = decide(issue, record, [inspected[n] for n in numbers])
    if status is None:
        return f"`{current or '카드 없음'}` 판정을 보류한다. {reason} {action}"
    if current is None:
        current = "카드 없음"
        action = "이슈 카드를 추가한다. " + action
    sources = "".join(f" {link('pr', n)}({inspected[n].state})" for n in sorted(numbers))
    change = f"`{current}` 상태를 유지한다." if current == status else f"`{current}` → `{status}`"
    return f"{change} {reason} {action}{sources}"


def pull_line(pull, current, attached, links_complete):
    parts = [f"`{pull.state}`"]
    if current:
        parts.append(f"보드에 `{current}` 상태의 PR 카드가 있다. PR 카드를 보관한다.")
    if not links_complete and not attached:
        parts.append("구현 PR 연결을 확인하지 못했다. 이슈의 연결 기록을 확인한다.")
    elif not attached:
        parts.append("연결된 이슈가 없다. 해당 이슈에 구현 PR을 명시한다.")
    parts.extend(pull.alerts)
    return " ".join(parts) if len(parts) > 1 else ""


def check(get, board, merged=None, closed=None):
    """Return rows in the requested scope, including empty rows for resolved alerts."""
    require(isinstance(board, dict), "보드 사본")
    cards = board_cards(board)
    issues, pulls = inventory(get, board, cards)
    if closed is not None:
        require(closed in issues and issues[closed]["state"] == "closed", f"이슈 #{closed} 종료 여부")
    if merged is not None:
        require(merged in pulls, f"PR #{merged} 머지 여부")

    links, errors = {}, []
    for n, issue in issues.items():
        if closed is not None and n != closed:
            continue
        try:
            require("body" in issue, "이슈 본문")
            links[n] = implementation(issue["body"], pulls)
        except Incomplete as exc:
            errors.append(f"{link('issue', n)} {exc}")
    complete = not errors
    attached = set().union(*links.values())
    if merged is not None:
        links = {n: ids for n, ids in links.items() if merged in ids}
        targets = {merged}.union(*links.values())
    elif closed is not None:
        targets = attached
    else:
        targets = set(pulls)

    rows, inspected = {}, {}
    for n in sorted(targets, key=lambda number: (number != merged, number)):
        try:
            pull = inspect_pull(get, n, pulls[n], board.get("reviews"))
            if n == merged:
                require(pull.state == "머지", "머지 여부")
            inspected[n] = pull
            rows["pr", n] = pull_line(pull, cards.get(n, {}).get("status"), n in attached, complete)
        except Incomplete as exc:
            errors.append(f"{link('pr', n)} {exc}")
            if n == merged:
                return {}, errors
    records = board.get("records")
    for n, numbers in links.items():
        try:
            record = records.get(str(n)) if isinstance(records, dict) else None
            rows["issue", n] = issue_line(issues[n], record, cards.get(n, {}).get("status"), numbers, inspected)
        except Incomplete as exc:
            errors.append(f"{link('issue', n)} {exc}")
    return rows, errors


def previous(data):
    scope = "지난 보고의 비교 자료"
    require(isinstance(data, dict) and data.get("repository") == REPO and isinstance(data.get("rows"), list), scope)
    result = {}
    for row in data["rows"]:
        require(isinstance(row, list) and len(row) == 3, scope)
        kind, n, line = row
        require(kind in ("issue", "pr") and positive(n) and isinstance(line, str) and (kind, n) not in result, scope)
        result[kind, n] = line
    return result


def draft(at, rows, errors, before):
    lines = ["# 현황 보고 초안", "", f"기준 시각은 `{at}`이다." if at else "기준 시각을 확인하지 못했다."]
    section = 1
    for kind, title in (("issue", "이슈"), ("pr", "PR")):
        changes = []
        for key, line in sorted(rows.items()):
            if key[0] == kind and before.get(key, "") != line:
                text = line or "지난 보고의 점검 사유가 해소됐다. 후속 조치가 남았는지 확인한다."
                changes.append(f"- {link(*key)} {text}")
        if changes:
            lines.extend(["", f"## {section}. {title}", "", *changes])
            section += 1
    if errors:
        lines.extend(["", f"## {section}. 판정 보류", ""])
        lines.extend(f"- {scope} 확인에 실패했다. 자료를 다시 조회한다." for scope in errors)
    elif len(lines) == 3:
        lines.extend(["", "게시할 변경 사항이 없다."])
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--responses", type=Path, help="replay a local JSON map of GET paths to responses")
    source.add_argument("--public", action="store_true", help="read public repository data without credentials")
    event = parser.add_mutually_exclusive_group(required=True)
    event.add_argument("--daily", action="store_true")
    event.add_argument("--merged", type=int, metavar="PR")
    event.add_argument("--closed", type=int, metavar="ISSUE")
    parser.add_argument("--previous", type=Path, help="compare with the last report")
    parser.add_argument("--save", type=Path, help="create a comparison file with --daily or --previous")
    args = parser.parse_args(argv)
    if any(n is not None and not positive(n) for n in (args.merged, args.closed)):
        parser.error("expected a positive number")
    if args.save and not args.daily and not args.previous:
        parser.error("--save requires --previous when using --merged or --closed")
    at = None
    before = {}
    try:
        if args.previous:
            before = previous(read(args.previous))
        board = read(args.board)
        require(isinstance(board, dict), "보드 사본")
        timestamp(board.get("as_of"), "보드 사본 기준 시각")
        at = board["as_of"]
        if args.public:
            get = public_get
        else:
            responses = read(args.responses)
            require(isinstance(responses, dict), "조회 사본")
            get = responses.__getitem__
        rows, errors = check(get, board, args.merged, args.closed)
    except Incomplete as exc:
        rows, errors = {}, [str(exc)]
    except (ValueError, OSError, RecursionError):
        rows, errors = {}, ["입력 파일과 JSON 형식"]
    print(draft(at, rows, errors, before))
    if errors:
        return 1
    if args.save:
        snapshot = {} if args.daily else before.copy()
        snapshot.update(rows)
        data = {"repository": REPO, "rows": [[*k, v] for k, v in sorted(snapshot.items())]}
        try:
            with args.save.open("x", encoding="utf-8") as out:
                json.dump(data, out, ensure_ascii=False, indent=2)
                out.write("\n")
        except OSError:
            print("could not create a new comparison file", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
