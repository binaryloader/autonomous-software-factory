#!/usr/bin/env python3
"""Check what is about to be published, then publish it as an agent's GitHub App.

  check     Check files against the publication rules. Sends nothing.
  comment   Post a comment on an issue or pull request.
  replies   Reply in review threads of a pull request.
  review    Submit a review: the thread replies first, the verdict last.
  call      One write to a plain-text path: issues, pull requests, labels, milestones.
  merge     Squash-merge a pull request at the commit that was approved.
  push      Publish the local commits of a branch after checking each of them.

Every command that sends takes --dry-run. It runs the same checks, sends
nothing and writes no record.

What is checked is the request itself: every string in the JSON that is about
to leave, and the path it goes to. The bytes that pass the check are the bytes
that are sent, and a request that was not checked in this run is refused.

The rules come from two places. The ones in this file catch tokens, private
keys, e-mail addresses and home directory paths. The ones that only make sense
for one project live in a file outside the repository. Without that file, or
with a list of private repositories that cannot be read to its end, nothing is
checked and nothing is sent.

A finding names the rule, the place and the line. It never repeats the text
that was found.

Who the two bots are is read from GitHub: the login and the account id of
each, from a file in the commit main stands on. An approval and a merge are
judged only by the tool that commit holds.

Sending goes through tools/github-app/asf_github_app.py in the same process.
Only the Python standard library, git and the gh command are used.
"""

from __future__ import annotations

import argparse
import base64
import dataclasses
import datetime
import hashlib
import importlib.util
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Optional, Sequence

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent


def _load_app() -> Any:
    """The registration tool, loaded as a module. Its tokens stay inside it."""
    name = "asf_github_app"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, HERE.parent / "github-app" / "asf_github_app.py")
    if spec is None or spec.loader is None:
        raise ImportError("tools/github-app/asf_github_app.py is missing")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _load_formats() -> Any:
    """The format checker, loaded as a module. It reads the definitions next to this tool, never the caller's."""
    name = "asf_formats"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, HERE.parent / "formats" / "asf_formats.py")
    if spec is None or spec.loader is None:
        raise ImportError("tools/formats/asf_formats.py is missing")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


app = _load_app()
fmt = _load_formats()

EXIT_OK, EXIT_BLOCKED, EXIT_USAGE, EXIT_STOPPED = 0, 1, 2, 3
RULES_ENV = "ASF_PUBLISH_RULES"
RULES_VERSION = 1
RECORD_VERSION = 1
START_VERSION = 1
PAGE_SIZE = 100
MAX_REPOSITORY_PAGES = 50
MAX_LIST_PAGES = 100
GH_TIMEOUT = 60
GIT_TIMEOUT = 60
SHOWN_LINES = 8


class PublishError(Exception):
    """The run stopped. The message never repeats text that was checked."""


class Blocked(PublishError):
    """The rules found something. Nothing was sent."""

    def __init__(self, findings: Sequence["Finding"]) -> None:
        super().__init__(f"the check found {len(findings)} place(s); nothing was sent")
        self.findings = list(findings)


class Unfinished(PublishError):
    """The refs were moved and the backup is kept; what comes after them did not finish."""


class Misformed(PublishError):
    """A text does not follow the format of its kind. Nothing was sent."""

    def __init__(self, findings: Sequence[tuple[str, str]]) -> None:
        super().__init__(f"{len(findings)} place(s) do not follow the format; nothing was sent")
        self.findings = list(findings)


class Held(PublishError):
    """What a merge rests on does not hold. Nothing was sent."""

    def __init__(self, reasons: Sequence[str]) -> None:
        super().__init__(f"the merge waits for {len(reasons)} reason(s); nothing was sent")
        self.reasons = list(reasons)


class Unknown(PublishError):
    """A request was started earlier and what became of it cannot be told."""


class Refused(PublishError):
    """GitHub answered with a client error, so the request was not stored."""


# --- Rules ------------------------------------------------------------------

_TOKEN = re.compile(
    r"(?<![A-Za-z0-9_])(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-ant-[A-Za-z0-9_-]{16,}"
    r"|sk-[A-Za-z0-9]{32,}|AKIA[0-9A-Z]{16}|xox[abprs]-[A-Za-z0-9-]{10,}"
    r"|eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,})"
    r"|-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"
)
_EMAIL = re.compile(r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})(?![A-Za-z0-9-])")
# Names that RFC 2606 and RFC 6761 set aside for examples and tests.
_RESERVED_DOMAINS = ("example.com", "example.net", "example.org")
_RESERVED_ENDINGS = (".example", ".invalid", ".test", ".localhost")
# The brackets keep this source line from matching its own pattern.
_HOME = re.compile(
    r"(?<![A-Za-z0-9_.~-])(?:/Users/|/home/)[A-Za-z0-9._-]+|[A-Za-z]:\\Users\\[A-Za-z0-9._-]+|/private/tmp[/]|/var/folders[/]"
)
_LOGIN = re.compile(r"\A[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?\Z")


def _is_reserved(domain: str) -> bool:
    lowered = domain.lower()
    return (
        lowered in _RESERVED_DOMAINS
        or lowered.endswith(_RESERVED_ENDINGS)
        or lowered.endswith(tuple("." + name for name in _RESERVED_DOMAINS))
    )


def _has_email(line: str) -> bool:
    return any(not _is_reserved(found.group(1)) for found in _EMAIL.finditer(line))


BUILT_IN: tuple[tuple[str, Callable[[str], bool]], ...] = (
    ("token or private key", lambda line: bool(_TOKEN.search(line))),
    ("e-mail address", _has_email),
    ("home directory path", lambda line: bool(_HOME.search(line))),
)


@dataclasses.dataclass(frozen=True)
class Item:
    """One text to check. `place` is a label that is safe to print."""

    seq: int
    place: str
    text: str


@dataclasses.dataclass(frozen=True)
class Finding:
    seq: int
    place: str
    rule: str
    lines: tuple[int, ...]

    def shown(self) -> str:
        if not self.lines:
            return f"{self.seq:03d} {self.place} | {self.rule}"
        head = ", ".join(str(number) for number in self.lines[:SHOWN_LINES])
        more = f" and {len(self.lines) - SHOWN_LINES} more" if len(self.lines) > SHOWN_LINES else ""
        return f"{self.seq:03d} {self.place} | {self.rule} | line {head}{more}"


def rules_path() -> Path:
    given = os.environ.get(RULES_ENV)
    return Path(given) if given else Path(os.path.expanduser("~")) / ".config" / "asf" / "publish-rules.json"


def _inside(path: Path, folder: Path) -> bool:
    try:
        path.resolve().relative_to(folder.resolve())
    except ValueError:
        return False
    return True


def private_repository_names(owner: str, gh_runner: Callable[..., Any] = subprocess.run) -> list[str]:
    """Every private repository of the account, read page by page to the end.

    A list that cannot be read completely is a failure. An empty list is one
    too: a token without the right scope also answers with nothing.
    """
    names: list[str] = []
    for page in range(1, MAX_REPOSITORY_PAGES + 1):
        query = f"user/repos?visibility=private&affiliation=owner&per_page={PAGE_SIZE}&page={page}"
        try:
            done = gh_runner(["gh", "api", query], capture_output=True, text=True, timeout=GH_TIMEOUT)
        except (OSError, subprocess.SubprocessError):
            raise PublishError("the list of private repositories could not be read") from None
        if done.returncode != 0:
            raise PublishError("the list of private repositories could not be read")
        try:
            rows = json.loads(done.stdout)
        except ValueError:
            raise PublishError("the list of private repositories has an unexpected form") from None
        if not isinstance(rows, list):
            raise PublishError("the list of private repositories has an unexpected form")
        for row in rows:
            login = row.get("owner", {}).get("login") if isinstance(row, dict) and isinstance(row.get("owner"), dict) else None
            if not isinstance(row.get("name") if isinstance(row, dict) else None, str) or row.get("private") is not True:
                raise PublishError("the list of private repositories has an unexpected form")
            if not isinstance(login, str) or login.lower() != owner.lower():
                raise PublishError("the gh account is not the owner that the rules file names")
            names.append(row["name"])
        if len(rows) < PAGE_SIZE:
            break
    else:
        raise PublishError("the list of private repositories did not end within the page limit")
    if not names:
        raise PublishError("the list of private repositories is empty, so it cannot be told whether it is complete")
    return names


def _grams(text: str, size: int, counted: "re.Pattern[str]", least: int) -> Iterator[str]:
    squeezed = re.sub(r"\s+", "", text)
    for start in range(len(squeezed) - size + 1):
        gram = squeezed[start : start + size]
        if len(counted.findall(gram)) >= least:
            yield gram


class Rules:
    """The built-in rules plus the ones of the project. Scanning never returns matched text."""

    def __init__(self, matchers: Sequence[tuple[str, Callable[[str], bool]]]) -> None:
        self._matchers = list(matchers)

    @property
    def names(self) -> list[str]:
        return [name for name, _ in self._matchers]

    @classmethod
    def load(cls, path: Optional[Path] = None, gh_runner: Callable[..., Any] = subprocess.run) -> "Rules":
        """Read the project's rules file. Any doubt about it is a failure."""
        source = path or rules_path()
        if _inside(source, REPO_ROOT):
            raise PublishError("the rules file must live outside the repository")
        try:
            data = json.loads(source.read_text(encoding="utf-8"))
        except OSError:
            raise PublishError("the rules file could not be read; nothing can be checked") from None
        except ValueError:
            raise PublishError("the rules file is not JSON; nothing can be checked") from None
        wanted = {"version", "categories", "private_repositories", "verbatim"}
        if not isinstance(data, dict) or set(data) != wanted or data["version"] != RULES_VERSION:
            raise PublishError("the rules file must hold version 1, categories, private_repositories and verbatim")
        matchers = list(BUILT_IN)
        matchers += cls._categories(data["categories"])
        matchers.append(cls._private(data["private_repositories"], gh_runner))
        matchers.append(cls._verbatim(data["verbatim"]))
        return cls(matchers)

    @staticmethod
    def _categories(section: Any) -> list[tuple[str, Callable[[str], bool]]]:
        if not isinstance(section, dict) or not section:
            raise PublishError("the rules file needs at least one category")
        taken = {name for name, _ in BUILT_IN}
        made: list[tuple[str, Callable[[str], bool]]] = []
        for name, patterns in section.items():
            if not isinstance(name, str) or not name.strip() or name in taken:
                raise PublishError("a category in the rules file has an unusable name")
            if not isinstance(patterns, list) or not patterns or not all(isinstance(entry, str) and entry for entry in patterns):
                raise PublishError("a category in the rules file needs a list of patterns")
            try:
                compiled = [re.compile(entry) for entry in patterns]
            except re.error:
                raise PublishError("a pattern in the rules file does not compile") from None
            taken.add(name)
            made.append((name, lambda line, compiled=compiled: any(one.search(line) for one in compiled)))
        return made

    @staticmethod
    def _private(section: Any, gh_runner: Callable[..., Any]) -> tuple[str, Callable[[str], bool]]:
        allowed = {"owner", "except", "min_length"}
        if not isinstance(section, dict) or "owner" not in section or set(section) - allowed:
            raise PublishError("private_repositories in the rules file needs an owner")
        owner, skipped, least = section["owner"], section.get("except", []), section.get("min_length", 3)
        if not isinstance(owner, str) or not _LOGIN.match(owner):
            raise PublishError("the owner in the rules file is not an account name")
        if not isinstance(skipped, list) or not all(isinstance(entry, str) for entry in skipped):
            raise PublishError("except in the rules file must be a list of names")
        if not isinstance(least, int) or isinstance(least, bool) or least < 1:
            raise PublishError("min_length in the rules file must be a positive number")
        lowered = {entry.lower() for entry in skipped}
        names = {name for name in private_repository_names(owner, gh_runner) if len(name) >= least and name.lower() not in lowered}
        if not names:
            return ("private repository name", lambda line: False)
        joined = "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
        pattern = re.compile(rf"(?<![A-Za-z0-9_.-])(?:{joined})(?![A-Za-z0-9_-])", re.IGNORECASE)
        return ("private repository name", lambda line: bool(pattern.search(line)))

    @staticmethod
    def _verbatim(section: Any) -> tuple[str, Callable[[str], bool]]:
        allowed = {"file", "gram", "matching", "min_matching"}
        if not isinstance(section, dict) or "file" not in section or set(section) - allowed:
            raise PublishError("verbatim in the rules file needs a file")
        size, least = section.get("gram", 12), section.get("min_matching", 8)
        if not all(isinstance(value, int) and not isinstance(value, bool) for value in (size, least)) or not 6 <= size <= 64 or not 0 <= least <= size:
            raise PublishError("gram and min_matching in the rules file are out of range")
        try:
            counted = re.compile(section.get("matching", "[가-힣]"))
        except (re.error, TypeError):
            raise PublishError("matching in the rules file does not compile") from None
        source = section["file"]
        if not isinstance(source, str) or not os.path.isabs(source):
            raise PublishError("the verbatim file must be named by an absolute path")
        if _inside(Path(source), REPO_ROOT):
            raise PublishError("the verbatim file must live outside the repository")
        try:
            raw = Path(source).read_text(encoding="utf-8")
        except (OSError, ValueError):
            raise PublishError("the verbatim file could not be read; nothing can be checked") from None
        known = {gram for part in raw.split("\x1e") for gram in _grams(part, size, counted, least)}
        if not known:
            raise PublishError("the verbatim file holds nothing to compare with; nothing can be checked")
        return ("words taken verbatim from a conversation", lambda line: any(gram in known for gram in _grams(line, size, counted, least)))

    def scan(self, items: Iterable[Item]) -> list[Finding]:
        findings: list[Finding] = []
        for item in items:
            lines = item.text.split("\n")
            for name, matcher in self._matchers:
                hit = tuple(number for number, line in enumerate(lines, 1) if matcher(line))
                if hit:
                    findings.append(Finding(item.seq, item.place, name, hit))
        return findings


# --- Requests ---------------------------------------------------------------

# Field names of the GitHub API that may appear in a place label. Any other
# key is shown by its position, because a key is text that came from outside.
_SAFE_KEYS = frozenset(
    "body title event commit_id comments path line side start_line start_side labels name description color state "
    "state_reason milestone commit_title commit_message merge_method sha head base due_on new_name".split()
)
_STATES = {"APPROVE": "APPROVED", "REQUEST_CHANGES": "CHANGES_REQUESTED", "COMMENT": "COMMENTED"}
_BACKTICKED = re.compile(r"`([0-9a-f]{7,40})`")
_FULL_SHA = re.compile(r"\A[0-9a-f]{40}\Z")
_MOMENT = re.compile(r"\A([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})Z\Z")
_SHA256 = re.compile(r"\A[0-9a-f]{64}\Z")


def _strings(value: Any, place: str = "$") -> Iterator[tuple[str, str]]:
    """Every string of a JSON value, keys included, with a printable place."""
    if isinstance(value, str):
        yield place, value
    elif isinstance(value, list):
        for index, entry in enumerate(value):
            yield from _strings(entry, f"{place}[{index}]")
    elif isinstance(value, dict):
        for index, (key, entry) in enumerate(value.items()):
            yield f"{place} key {index}", str(key)
            yield from _strings(entry, f"{place}.{key}" if key in _SAFE_KEYS else f"{place}.<key {index}>")


@dataclasses.dataclass(frozen=True)
class Request:
    """One write, with the exact bytes that will be sent."""

    seq: int
    agent: str
    method: str
    path: str
    data: bytes = b""
    kind: str = "call"  # comment, reply, review or call
    target: Optional[int] = None
    parent: Optional[int] = None
    head: Optional[str] = None
    event: Optional[str] = None

    @property
    def digest(self) -> str:
        whole = b"\0".join((self.agent.encode(), self.method.encode(), self.path.encode(), self.data))
        return hashlib.sha256(whole).hexdigest()

    def texts(self) -> Iterator[tuple[str, str]]:
        yield "request path", self.path + "\n" + urllib.parse.unquote(self.path)
        if self.data:
            yield from _strings(json.loads(self.data.decode("utf-8")))

    @property
    def body(self) -> Optional[str]:
        if not self.data:
            return None
        value = json.loads(self.data.decode("utf-8"))
        text = value.get("body") if isinstance(value, dict) else None
        return text if isinstance(text, str) else None


def sendable(path: str) -> str:
    """The path as the app will send it. A path that would change on its way out is refused.

    The registration tool reads a path as a URL before it sends it, and
    reading a URL drops some characters. What is checked must be what
    leaves, so a path that does not come back unchanged is not a request.
    """
    try:
        final = app.checked_api_path(path)
    except app.AppError:
        raise PublishError("the request path is not one the app may call; nothing was sent") from None
    if final != path:
        raise PublishError("the request path would change on its way out; nothing was sent")
    return final


def _is_id(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _is_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _login(value: Any) -> Optional[str]:
    """The login of an account, or None when the value names none: it is no text, is empty or has a blank in it."""
    return value if isinstance(value, str) and value and not any(one.isspace() for one in value) else None


def _moment(value: Any) -> Optional[str]:
    """A time as GitHub writes it, or None. Written this way, the later time is the greater text.

    The digits are the ten of ASCII and the time is one the calendar has:
    a day that no month holds would sort among the real ones all the same.
    """
    found = _MOMENT.match(value) if isinstance(value, str) else None
    if found is None:
        return None
    try:
        datetime.datetime(*(int(part) for part in found.groups()))
    except ValueError:
        return None
    return value


def _is_floor(value: Any) -> bool:
    """A starting point: the highest id that was there before the job, or 0 when there was none."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def make_request(seq: int, agent: str, method: str, path: str, body: Any = None, **about: Any) -> Request:
    """Serialise the body once. These bytes are what gets checked and sent."""
    data = b""
    if body is not None:
        try:
            data = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        except (TypeError, ValueError):
            raise PublishError("the request body cannot be written as JSON") from None
    return Request(seq, agent, method, f"/repos/{app.REPO}{path}", data, **about)


# --- The record of what was sent ---------------------------------------------


class Record:
    """What became of each request of one job. Holds hashes and ids, never text."""

    def __init__(self, path: Path, job: dict[str, Any]) -> None:
        self.path = path
        # Only a job without a record file is a new one. A file that is there is taken as it stands.
        self.fresh = not path.exists()
        if not self.fresh:
            try:
                self.data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raise PublishError("the record could not be read; nothing was sent") from None
            ok = isinstance(self.data, dict) and self.data.get("version") == RECORD_VERSION and isinstance(self.data.get("requests"), list)
            if not ok or self.data.get("job") != job:
                raise PublishError("the record belongs to another job; nothing was sent")
        else:
            self.data = {"version": RECORD_VERSION, "job": job, "baseline": None, "requests": []}

    @property
    def baseline(self) -> Optional[dict[str, int]]:
        return self.data.get("baseline")

    def floor(self, kind: str) -> Optional[int]:
        """The starting point of one kind of post, or None when the record does not hold a usable one."""
        held = self.baseline
        value = held.get(kind) if isinstance(held, dict) else None
        return value if _is_floor(value) else None

    def set_baseline(self, baseline: dict[str, int]) -> None:
        self.data["baseline"] = baseline
        self.save()

    def entry(self, seq: int) -> Optional[dict[str, Any]]:
        return next((one for one in self.data["requests"] if one.get("seq") == seq), None)

    def claimed(self, kind: str, but: int) -> set[int]:
        return {
            one["github_id"]
            for one in self.data["requests"]
            if one.get("kind") == kind and one.get("seq") != but and _is_id(one.get("github_id"))
        }

    def is_new(self, request: Request, github_id: Any) -> bool:
        """Whether an id can only be the post of this request.

        It has to be newer than every post that was there before the job
        began, and no other request of the job may hold it already.
        """
        floor = self.floor(request.kind)
        if floor is None or not _is_id(github_id):
            return False
        return github_id > floor and github_id not in self.claimed(request.kind, request.seq)

    def mark_sending(self, request: Request) -> None:
        self.forget(request.seq, save=False)
        self.data["requests"].append(
            {
                "seq": request.seq,
                "kind": request.kind,
                "agent": request.agent,
                "target": request.target,
                "parent": request.parent,
                "head": request.head,
                "event": request.event,
                "digest": request.digest,
                "state": "sending",
                "github_id": None,
                "url": None,
            }
        )
        self.save()

    def mark_sent(self, request: Request, github_id: Any, url: Any, adopted: bool = False) -> dict[str, Any]:
        entry = self.entry(request.seq)
        if entry is None:
            raise PublishError("the record lost a request it was writing")
        if request.kind != "call" and not self.is_new(request, github_id):
            raise PublishError("a post is recorded as sent only with an id that is new to the job and its own")
        entry.update(state="sent", github_id=github_id if _is_id(github_id) else None, url=url if isinstance(url, str) else None)
        if adopted:
            entry["adopted"] = True
        self.save()
        return entry

    def forget(self, seq: int, save: bool = True) -> None:
        self.data["requests"] = [one for one in self.data["requests"] if one.get("seq") != seq]
        if save:
            self.save()

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            handle, name = tempfile.mkstemp(prefix=".record-", dir=str(self.path.parent))
            try:
                with os.fdopen(handle, "w", encoding="utf-8") as out:
                    json.dump(self.data, out, ensure_ascii=False, indent=1)
                    out.flush()
                    os.fsync(out.fileno())
                os.replace(name, self.path)
            except BaseException:
                if os.path.exists(name):
                    os.unlink(name)
                raise
        except OSError:
            raise PublishError("the record could not be written; sending stopped") from None


# --- The bots ------------------------------------------------------------------

# Who the two bots are on GitHub. The file is read from the commit main stands on and never from the
# checkout: a pull request must not get to say whose approval of it counts.
BOTS_PATH = "config/bots.json"
BOTS_VERSION = 1
# A definition of a format, by its path in the repository. The checker reads every one of them.
_DEFINITION = re.compile(r"formats/v[1-9][0-9]*/[^/]+\.json")


def _no_repeats(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Build a JSON object, refusing one that names a key twice instead of keeping the last."""
    made: dict[str, Any] = {}
    for key, value in pairs:
        if key in made:
            raise ValueError("a key appears more than once")
        made[key] = value
    return made


class Bots:
    """The login and the account id of each bot, as the commit main stands on names them.

    An account on GitHub is a bot only when both are that bot's. One that
    carries the login of a bot with another id, or the id with another
    login, is told to be neither the bot nor somebody else: the run stops.
    """

    def __init__(self, commit: str, named: dict[str, tuple[str, int]]) -> None:
        self.commit = commit
        self._named = dict(named)

    @classmethod
    def read(cls, commit: str, text: str) -> "Bots":
        """Read the file. It names each bot whose approval counts, and no two of them by one login or one id."""
        odd = "the file that names the bots has an unexpected form; nothing was sent"
        try:
            data = json.loads(text, object_pairs_hook=_no_repeats)
        except ValueError:
            raise PublishError(odd) from None
        bots = data.get("bots") if isinstance(data, dict) else None
        fine = isinstance(data, dict) and set(data) == {"version", "bots"}
        fine = fine and type(data["version"]) is int and data["version"] == BOTS_VERSION
        fine = fine and isinstance(bots, dict) and set(bots) == set(MERGE_APPROVERS)
        fine = fine and all(
            isinstance(one, dict) and set(one) == {"login", "id"} and _login(one["login"]) is not None and _is_id(one["id"])
            for one in bots.values()
        )
        if not fine:
            raise PublishError(odd)
        named = {agent: (one["login"], one["id"]) for agent, one in bots.items()}
        # GitHub tells no two logins apart by their case.
        logins, ids = {login.lower() for login, _ in named.values()}, {number for _, number in named.values()}
        if len(logins) != len(named) or len(ids) != len(named):
            raise PublishError("the file that names the bots gives two of them one login or one account id; nothing was sent")
        return cls(commit, named)

    def login(self, agent: str) -> str:
        """The login of one bot. A bot the file does not name has none."""
        if agent not in self._named:
            raise PublishError("the file that names the bots does not name this one; nothing was sent")
        return self._named[agent][0]

    def account(self, who: Any) -> Optional[str]:
        """The login of the account a row from GitHub names, or None when the row names none.

        An account is named by its login and its id together: a row that
        lacks either names none. A login that is a bot's stands for that
        bot from here on, because the id was the bot's as well.
        """
        login = _login(who.get("login")) if isinstance(who, dict) else None
        number = who.get("id") if isinstance(who, dict) else None
        if login is None or not _is_id(number):
            return None
        for name, known in self._named.values():
            if (login == name) != (number == known):
                raise PublishError("an account on GitHub carries the login of a bot or its account id, but not both, so who it is cannot be told")
        return login


def _file_text(answer: Any) -> str:
    """The text of a file as GitHub hands it out. A folder, a link and a file too large to come whole are none."""
    packed = answer.get("content") if isinstance(answer, dict) else None
    if not isinstance(packed, str) or answer.get("type") != "file" or answer.get("encoding") != "base64":
        raise PublishError("GitHub's answer about a file of main has an unexpected form; nothing was sent")
    try:
        # GitHub breaks the encoded text into lines.
        return base64.b64decode("".join(packed.split()), validate=True).decode("utf-8")
    except ValueError:
        raise PublishError("GitHub's answer about a file of main has an unexpected form; nothing was sent") from None


def _blob_name(data: bytes) -> str:
    """The name git gives a file of this content."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _running() -> dict[str, str]:
    """The files a judgement is made with, by their path in the repository, each under the name git gives its content.

    They are this tool, the two tools it loads and every definition of a
    format the checker reads.
    """
    try:
        tools = [Path(one).resolve() for one in (__file__, app.__file__, fmt.__file__)]
        named = {path.relative_to(REPO_ROOT).as_posix(): path for path in tools}
        for path in Path(fmt.DEFAULT_ROOT).glob("*/*.json"):
            name = path.relative_to(REPO_ROOT).as_posix()
            if _DEFINITION.fullmatch(name):
                named[name] = path
        return {name: _blob_name(path.read_bytes()) for name, path in named.items()}
    except (OSError, TypeError, ValueError):
        raise PublishError("the files of the tool that is running could not be read; nothing was sent") from None


# --- Checking and sending ----------------------------------------------------


class Publisher:
    """Checks requests and sends only the ones that passed in this run."""

    def __init__(
        self,
        rules: Rules,
        opener: Optional[Callable[..., Any]] = None,
        runner: Callable[..., Any] = subprocess.run,
        dry_run: bool = False,
    ) -> None:
        self.rules = rules
        self.opener = opener
        self.runner = runner
        self.dry_run = dry_run
        self.checked = 0
        self._passed: set[str] = set()
        self._commits: dict[str, Optional[str]] = {}
        self._bots: Optional[Bots] = None

    # Checking

    def scan(self, texts: Iterable[tuple[str, str]]) -> int:
        """Check loose texts, such as input before any lookup is made with it."""
        items = [Item(number, place, text) for number, (place, text) in enumerate(texts, 1)]
        findings = self.rules.scan(items)
        if findings:
            raise Blocked(findings)
        self.checked += len(items)
        return len(items)

    def check(self, requests: Sequence[Request]) -> int:
        """Check every string of every request, then that each path leaves as it was checked."""
        items: list[Item] = []
        for request in requests:
            for place, text in request.texts():
                items.append(Item(len(items) + 1, f"request {request.seq}: {place}", text))
        findings = self.rules.scan(items)
        if findings:
            raise Blocked(findings)
        for request in requests:
            sendable(request.path)
        self._passed.update(request.digest for request in requests)
        self.checked += len(items)
        return len(items)

    # Reading

    def may_read(self, path: str, *values: str) -> str:
        """Check a lookup before it leaves: its path, and the values taken from the input to build it."""
        texts = [(f"lookup value {number}", value) for number, value in enumerate(values, 1)]
        texts.append(("lookup path", path + "\n" + urllib.parse.unquote(path)))
        findings = self.rules.scan([Item(number, place, text) for number, (place, text) in enumerate(texts, 1)])
        if findings:
            raise Blocked(findings)
        return sendable(path)

    def get(self, agent: str, path: str) -> Any:
        path = self.may_read(f"/repos/{app.REPO}{path}")
        try:
            return json.loads(app.api(agent, "GET", path, opener=self.opener, runner=self.runner))
        except app.AppError as err:
            raise PublishError(str(err)) from None

    def pages(self, agent: str, path: str, query: str = "") -> list[dict[str, Any]]:
        """A whole list, page by page. A list that does not end is a failure."""
        rows: list[dict[str, Any]] = []
        for page in range(1, MAX_LIST_PAGES + 1):
            got = self.get(agent, f"{path}?{query + '&' if query else ''}per_page={PAGE_SIZE}&page={page}")
            if not isinstance(got, list) or not all(isinstance(row, dict) for row in got):
                raise PublishError("a list from GitHub has an unexpected form")
            rows.extend(got)
            if len(got) < PAGE_SIZE:
                return rows
        raise PublishError("a list from GitHub did not end within the page limit")

    def head_of(self, agent: str, pr: int) -> str:
        pull = self.get(agent, f"/pulls/{pr}")
        sha = pull.get("head", {}).get("sha") if isinstance(pull, dict) and isinstance(pull.get("head"), dict) else None
        if not isinstance(sha, str) or not _FULL_SHA.match(sha):
            raise PublishError("GitHub's answer about the pull request has an unexpected form")
        return sha

    def pull(self, agent: str, pr: int) -> dict[str, Any]:
        """The head, the author and the body of a pull request, as GitHub has them now.

        The author comes as a login and the id of that account; an answer
        that gives no id leaves it untold. Whether the pull request is
        open, which branch it goes into and which branch of this
        repository it comes from are told as well. An answer that does
        not say so leaves it not open and without a branch, which is how a
        merge reads it. How many commits and review comments it has is kept
        too, so that a list of them can be told from a part of one; an
        answer that does not say leaves the number untold.
        """
        got = self.get(agent, f"/pulls/{pr}")
        head = got.get("head") if isinstance(got, dict) else None
        user = got.get("user") if isinstance(got, dict) else None
        base = got.get("base") if isinstance(got, dict) else None
        into = base.get("ref") if isinstance(base, dict) else None
        sha = head.get("sha") if isinstance(head, dict) else None
        login = _login(user.get("login")) if isinstance(user, dict) else None
        number = user.get("id") if isinstance(user, dict) else None
        body = got.get("body") if isinstance(got, dict) else 0
        fine = isinstance(sha, str) and _FULL_SHA.match(sha) and login is not None
        if not fine or not (body is None or isinstance(body, str)):
            raise PublishError("GitHub's answer about the pull request has an unexpected form")
        is_open = got.get("state") == "open" and got.get("merged") is False
        home = head.get("repo") if isinstance(head, dict) else None
        ref = head.get("ref") if isinstance(head, dict) else None
        here = isinstance(home, dict) and home.get("full_name") == app.REPO and isinstance(ref, str) and bool(ref)
        told = {"open": is_open, "base": into if isinstance(into, str) else None, "branch": ref if here else None}
        counts = {name: got[name] if _is_count(got.get(name)) else None for name in ("commits", "review_comments")}
        return {"head": sha, "author": login, "author_id": number if _is_id(number) else None, "body": body or "", **told, **counts}

    def link_commits(self, agent: str, text: str) -> str:
        """Turn commit hashes in backticks into links. Other values stay as they are.

        A code block is left as it was written: what a suggestion proposes
        must reach GitHub letter for letter.
        """

        def swap(found: "re.Match[str]") -> str:
            full = self._commit(agent, found.group(1))
            return f"[{full[:7]}](https://github.com/{app.REPO}/commit/{full})" if full else found.group(0)

        lines = text.split("\n")
        return "\n".join(line if inside else _BACKTICKED.sub(swap, line) for line, inside in zip(lines, fmt.fenced(text)))

    def _commit(self, agent: str, sha: str) -> Optional[str]:
        if sha not in self._commits:
            # The value comes from text that is still being checked, so no
            # failure here may carry it into a message.
            path = self.may_read(f"/repos/{app.REPO}/commits/{sha}", sha)
            try:
                answer = json.loads(app.api(agent, "GET", path, opener=self.opener, runner=self.runner))
            except app.ApiError as err:
                if err.status not in (404, 422):
                    raise PublishError("a commit lookup failed; nothing was sent") from None
                self._commits[sha] = None
                return None
            except app.AppError:
                raise PublishError("a commit lookup failed; nothing was sent") from None
            full = answer.get("sha") if isinstance(answer, dict) else None
            if not isinstance(full, str) or not _FULL_SHA.match(full) or not full.startswith(sha):
                raise PublishError("a commit lookup failed; nothing was sent")
            self._commits[sha] = full
        return self._commits[sha]

    # Reading main

    def main_commit(self, agent: str) -> str:
        """The commit main stands on, as GitHub has it now."""
        found = self.get(agent, f"/git/ref/heads/{MERGE_BASE}")
        target = found.get("object") if isinstance(found, dict) else None
        sha = target.get("sha") if isinstance(target, dict) else None
        fine = isinstance(sha, str) and _FULL_SHA.match(sha) and target.get("type") == "commit"
        if not fine or found.get("ref") != f"refs/heads/{MERGE_BASE}":
            raise PublishError(f"GitHub's answer about {MERGE_BASE} has an unexpected form; nothing was sent")
        return sha

    def bots(self, agent: str) -> Bots:
        """Who the bots are, read once a run from the commit main stands on. The checkout is not asked.

        Without the file nobody is told apart, so the run stops.
        """
        if self._bots is None:
            commit = self.main_commit(agent)
            path = self.may_read(f"/repos/{app.REPO}/contents/{BOTS_PATH}?ref={commit}")
            try:
                answer = json.loads(app.api(agent, "GET", path, opener=self.opener, runner=self.runner))
            except app.ApiError as err:
                if err.status == 404:
                    raise PublishError(f"the file that names the bots is not in the commit {MERGE_BASE} stands on; nothing was sent") from None
                raise PublishError(str(err)) from None
            except app.AppError as err:
                raise PublishError(str(err)) from None
            self._bots = Bots.read(commit, _file_text(answer))
        return self._bots

    def own(self, agent: str) -> str:
        """The login this run writes under: the one main names for the bot, which the app registered here carries too.

        Were they two, the run would judge as one account and write as another.
        """
        login = self.bots(agent).login(agent)
        if f"{app.load_metadata(agent)['slug']}[bot]" != login:
            raise PublishError(f"the app registered here is not the account {MERGE_BASE} names for this bot; nothing was sent")
        return login

    def files_of(self, agent: str, commit: str) -> dict[str, str]:
        """Every file of a commit, by its path, under the name git gives its content. A list that is not whole is none."""
        got = self.get(agent, f"/git/commits/{commit}")
        tree = got.get("tree") if isinstance(got, dict) else None
        sha = tree.get("sha") if isinstance(tree, dict) else None
        if not isinstance(sha, str) or not _FULL_SHA.match(sha) or got.get("sha") != commit:
            raise PublishError("GitHub's answer about a commit has an unexpected form; nothing was sent")
        listed = self.get(agent, f"/git/trees/{sha}?recursive=1")
        rows = listed.get("tree") if isinstance(listed, dict) else None
        fine = isinstance(rows, list) and listed.get("sha") == sha and listed.get("truncated") is False
        fine = fine and all(isinstance(row, dict) and all(isinstance(row.get(key), str) for key in ("path", "type", "sha")) for row in rows)
        if not fine:
            raise PublishError("the list of the files of a commit is not whole or has an unexpected form; nothing was sent")
        return {row["path"]: row["sha"] for row in rows if row["type"] == "blob"}

    # Sending

    def send(self, request: Request) -> Any:
        if self.dry_run:
            raise PublishError("a dry run sends nothing")
        if request.digest not in self._passed:
            raise PublishError(f"request {request.seq} was not checked in this run; nothing was sent")
        sendable(request.path)
        try:
            text = app.api(request.agent, request.method, request.path, opener=self.opener, runner=self.runner, data=request.data or None)
        except app.ApiError as err:
            if 400 <= err.status < 500:
                raise Refused(f"GitHub refused request {request.seq}: {err}") from None
            raise PublishError(f"request {request.seq} failed and its outcome is not known: {err}") from None
        except app.AppError as err:
            raise PublishError(f"request {request.seq} failed and its outcome is not known: {err}") from None
        return json.loads(text)

    def started(self, record: Record, requests: Sequence[Request]) -> None:
        """Make sure the record says, for every kind of post in the job, which posts were there before it."""
        if record.fresh and record.baseline is None:
            record.set_baseline(self._baseline(requests))
        if any(request.kind != "call" and record.floor(request.kind) is None for request in requests):
            raise PublishError("the record does not say which posts were there before the job; nothing was sent")

    def deliver(self, requests: Sequence[Request], record: Record, resend: Iterable[int] = ()) -> list[dict[str, Any]]:
        """Send what the record does not show as sent. Never send a request twice by guessing."""
        again = set(resend)
        self.started(record, requests)
        done: list[dict[str, Any]] = []
        for request in requests:
            entry = record.entry(request.seq)
            if entry is not None:
                if entry.get("digest") != request.digest:
                    raise PublishError(
                        f"request {request.seq} is not the one in the record; nothing was sent. "
                        "Restore the input or start a new record"
                    )
                if entry.get("state") == "sent":
                    if request.seq in again:
                        raise PublishError(f"request {request.seq} is recorded as sent and is not sent twice")
                    done.append({**_shown(entry), "result": "already sent"})
                    continue
                if request.seq not in again:
                    found = self._posted(request, record)
                    if found is not None and len(found) == 1:
                        entry = record.mark_sent(request, found[0].get("id"), found[0].get("html_url"), adopted=True)
                        done.append({**_shown(entry), "result": "found on GitHub"})
                        continue
                    seen = "it cannot be looked up" if found is None else f"{len(found)} matching posts are on GitHub"
                    raise Unknown(
                        f"request {request.seq} was started before and its outcome is not known: {seen}. "
                        f"Nothing more was sent. Look first; to send it again, name it with --resend {request.seq}"
                    )
            record.mark_sending(request)
            try:
                answer = self.send(request)
            except Refused:
                record.forget(request.seq)
                raise
            answer = answer if isinstance(answer, dict) else {}
            if request.kind != "call" and (not record.is_new(request, answer.get("id")) or answer.get("body") != request.body):
                # It stays as started. The next run looks the post up before it sends anything else.
                raise Unknown(
                    f"GitHub's answer to request {request.seq} does not show the post as it was sent. "
                    "Nothing more was sent. Look at what is on GitHub, then run again with the same input"
                )
            entry = record.mark_sent(request, answer.get("id"), answer.get("html_url"))
            done.append({**_shown(entry), "result": "sent"})
        return done

    def _listing(self, request: Request) -> Optional[str]:
        return {
            "comment": f"/issues/{request.target}/comments",
            "reply": f"/pulls/{request.target}/comments",
            "review": f"/pulls/{request.target}/reviews",
        }.get(request.kind)

    def _posts(self, agent: str, listing: str) -> list[dict[str, Any]]:
        """A whole list of posts. One post without an id makes the list unfit to tell posts apart."""
        rows = self.pages(agent, listing)
        if not all(_is_id(row.get("id")) for row in rows):
            raise PublishError("a list of posts from GitHub holds a post without an id, so posts cannot be told apart; nothing was sent")
        return rows

    def _baseline(self, requests: Sequence[Request]) -> dict[str, int]:
        """The newest id of each kind before this job sends anything.

        A post that was there before the job began can then never be taken
        for one of the job's own.
        """
        newest: dict[str, int] = {}
        for request in requests:
            listing = self._listing(request)
            if listing is None or request.kind in newest:
                continue
            newest[request.kind] = max((row["id"] for row in self._posts(request.agent, listing)), default=0)
        return newest

    def _posted(self, request: Request, record: Record) -> Optional[list[dict[str, Any]]]:
        """Posts on GitHub that can only be this request. None when that cannot be looked up."""
        listing = self._listing(request)
        if listing is None or record.baseline is None or request.kind not in record.baseline:
            return None
        try:
            login = self.own(request.agent)
        except (app.AppError, KeyError):
            raise PublishError("the app's own name could not be read") from None
        bots = self.bots(request.agent)
        found = []
        for row in self._posts(request.agent, listing):
            if not record.is_new(request, row["id"]):
                continue
            # The author is this bot only by its login and its account id together.
            if bots.account(row.get("user")) != login or row.get("body") != request.body:
                continue
            if request.kind == "reply" and row.get("in_reply_to_id") != request.parent:
                continue
            if request.kind == "review" and (row.get("commit_id") != request.head or row.get("state") != _STATES.get(request.event or "")):
                continue
            found.append(row)
        return found


def _shown(entry: dict[str, Any]) -> dict[str, Any]:
    return {key: entry.get(key) for key in ("seq", "kind", "target", "parent", "github_id", "url")}


# --- Commands ----------------------------------------------------------------


def _summary(pub: Publisher, requests: Sequence[Request], sent: Optional[list[dict[str, Any]]] = None) -> dict[str, Any]:
    report: dict[str, Any] = {"dry_run": pub.dry_run, "requests": len(requests), "strings_checked": pub.checked}
    if sent is not None:
        report["sent"] = sent
    return report


def _record(path: Optional[Path], kind: str, agent: str, target: Any, **more: Any) -> Record:
    if path is None:
        raise PublishError("this command needs a record file; name one with --record")
    return Record(path, {"kind": kind, "agent": agent, "target": target, **more})


def _reply_list(replies: Any) -> list[dict[str, Any]]:
    if not isinstance(replies, list):
        raise PublishError("the replies must be a list")
    for reply in replies:
        ok = isinstance(reply, dict) and set(reply) == {"comment_id", "body"}
        if not ok or not isinstance(reply["comment_id"], int) or isinstance(reply["comment_id"], bool):
            raise PublishError("a reply needs exactly comment_id and body")
        if not isinstance(reply["body"], str) or not reply["body"].strip():
            raise PublishError("a reply needs exactly comment_id and body")
    return replies


# --- Formats ----------------------------------------------------------------

_HUNK = re.compile(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
_DIGEST = re.compile(r"\A[0-9a-f]{64}\Z")
_ODD_LIST = "a list from GitHub has an unexpected form"
# Registering another app must not make its approvals count.
MERGE_APPROVERS = ("claude", "codex")
# The app that merges, the only branch it merges into, and the states of a review that are a verdict.
MERGER = "claude"
MERGE_BASE = "main"
_VERDICTS = ("APPROVED", "CHANGES_REQUESTED", "DISMISSED")
# The states of a review that is no verdict: one that only comments, and one that was not handed in yet.
_NO_VERDICT = ("COMMENTED", "PENDING")


def _formats() -> Any:
    """Every version of the definitions. A text that is there already is read by the version it follows.

    A text about to be sent is held to the latest version of its kind
    (`new=True`): once a newer format is in, the older one is only read.
    """
    try:
        return fmt.Library.load()
    except fmt.FormatError:
        raise PublishError("the format definitions could not be loaded; nothing was sent") from None


def _hunks(patch: str) -> list[list[tuple[int, str]]]:
    """The lines of a patch a comment can stand on, stretch by stretch of changes.

    Added and unchanged lines are counted on the right, removed lines on the left.
    """
    hunks: list[list[tuple[int, str]]] = []
    old = new = 0
    lines = patch.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    for line in lines:
        head = _HUNK.match(line)
        if head:
            old, new = int(head.group(1)), int(head.group(2))
            hunks.append([])
        elif not hunks or line.startswith("\\"):
            continue
        elif line.startswith("+"):
            hunks[-1].append((new, "RIGHT"))
            new += 1
        elif line.startswith("-"):
            hunks[-1].append((old, "LEFT"))
            old += 1
        else:
            hunks[-1].append((new, "RIGHT"))
            old += 1
            new += 1
    return hunks


def _body_digest(formats: Any, body: str) -> str:
    return hashlib.sha256(formats.without_marks(body).encode("utf-8")).hexdigest()


class Gate:
    """Holds reviews and replies to the format definitions, with facts read from GitHub in this run.

    The caller gives the texts and the record of the review's start, and
    nothing else. A fact that cannot be told is left out, so the checker
    reports it as missing. A lookup that fails stops the run: an empty
    list or a "nothing is open" never stands in for an answer.

    Every account GitHub names is held against the bots as main names
    them, by its login and its account id together. From then on a login
    that is a bot's stands for that bot.
    """

    def __init__(self, pub: Publisher, agent: str, pr: int) -> None:
        self.pub, self.agent, self.pr = pub, agent, pr
        self.formats = _formats()
        self.bots = pub.bots(agent)
        self.actor = pub.own(agent)
        self.pull = self.read_pull()
        self._issues: Optional[list[int]] = None
        self._commits: Optional[list[dict[str, Any]]] = None
        self._hunks: Optional[dict[str, list[list[tuple[int, str]]]]] = None
        # The verdicts and the threads a merge was judged by, kept to be read against once more.
        self._judged: Optional[tuple[dict[str, dict[str, Any]], dict[int, list[dict[str, Any]]]]] = None

    def read_pull(self) -> dict[str, Any]:
        """The pull request as it is now, opened by an account that is told apart from the bots."""
        pull = self.pub.pull(self.agent, self.pr)
        if self.bots.account({"login": pull["author"], "id": pull["author_id"]}) is None:
            raise PublishError("GitHub's answer about the pull request has an unexpected form")
        return pull

    def same_tool(self) -> None:
        """An approval and a merge are judged by the tool main holds, in the commit the bots were read from.

        A tool that differs from it in one file is another tool: a pull
        request could bring its own and be judged by that. The files are
        this tool, the two it loads and the definitions of the formats.
        """
        here = _running()
        there = self.pub.files_of(self.agent, self.bots.commit)
        if here != {name: sha for name, sha in there.items() if name in here or _DEFINITION.fullmatch(name)}:
            raise PublishError(f"the tool that is running is not the one in the commit {MERGE_BASE} stands on, so it does not judge; nothing was sent")

    def unchanged(self, start: dict[str, Any]) -> bool:
        """The body is the one the review started with, whatever was checked off since.

        It still follows the format: with its mark left out, a box reads
        like one that never had a mark, so the digest alone does not tell
        the two apart. Its items are the ones the record lists, each with
        the policy the record gives it, so a record cannot leave one out.
        """
        body = self.pull["body"]
        found, fields = self.formats.read_body("pr_checklist", body)
        return not found and fields["policies"] == start["policies"] and _body_digest(self.formats, body) == start["body"]

    def issues(self) -> list[int]:
        """The numbers of the issues. Pull requests are not among them."""
        if self._issues is None:
            rows = self.pub.pages(self.agent, "/issues", "state=all")
            numbers = [row.get("number") for row in rows if "pull_request" not in row]
            if not all(_is_id(number) for number in numbers):
                raise PublishError(_ODD_LIST)
            self._issues = numbers
        return self._issues

    def _commit_rows(self) -> list[dict[str, Any]]:
        if self._commits is None:
            rows = self.pub.pages(self.agent, f"/pulls/{self.pr}/commits")
            if not all(isinstance(row.get("sha"), str) and _FULL_SHA.match(row["sha"]) for row in rows):
                raise PublishError(_ODD_LIST)
            self._commits = rows
        return self._commits

    def commits(self) -> list[str]:
        return [row["sha"] for row in self._commit_rows()]

    def whole_commits(self) -> None:
        """A list of commits that is not the whole of the pull request names not everyone who made one: nothing is told from it.

        It is whole when it ends at the head and holds as many commits as
        the pull request says it has, each of them once.
        """
        commits, count = self.commits(), self.pull["commits"]
        if not commits or commits[-1] != self.pull["head"]:
            raise PublishError("the list of commits does not end at the head of the pull request; nothing was sent")
        if count is None or len(commits) != count or len(set(commits)) != count:
            raise PublishError("the list of commits is not the whole of the pull request; nothing was sent")

    def makers(self) -> tuple[set[str], bool]:
        """The accounts that opened the pull request or made a commit of it, and whether every commit names its own.

        An account that was found stays found when another one is missing.
        """
        found, whole = {self.pull["author"]}, True
        for row in self._commit_rows():
            for role in ("author", "committer"):
                login = self.bots.account(row.get(role))
                if login is None:
                    whole = False
                else:
                    found.add(login)
        return found, whole

    def pushers(self) -> tuple[set[str], bool]:
        """The accounts that moved the branch of the pull request, from GitHub's own record of that branch, and whether that record is whole.

        A commit tells who made it, not who put it on the branch. The record
        is not whole when the branch is of another repository, a row names
        no account, the list may go on, or it does not show how the branch
        came to its head. An account that was found stays found all the same.
        """
        branch = self.pull["branch"]
        if branch is None:
            return set(), False
        ref = f"refs/heads/{branch}"
        rows = self.pub.get(self.agent, f"/activity?ref={urllib.parse.quote(ref, safe='/')}&per_page={PAGE_SIZE}")
        if not isinstance(rows, list) or not all(isinstance(row, dict) and row.get("ref") == ref for row in rows):
            raise PublishError(_ODD_LIST)
        found: set[str] = set()
        named = True
        for row in rows:
            login = self.bots.account(row.get("actor"))
            if login is None:
                named = False
            else:
                found.add(login)
        whole = named and len(rows) < PAGE_SIZE and any(row.get("after") == self.pull["head"] for row in rows)
        return found, whole

    def approvers(self) -> set[str]:
        """The logins whose approvals can count toward a merge, as main names them. No app needs to be registered here for that."""
        return {self.bots.login(agent) for agent in MERGE_APPROVERS}

    def may_judge(self, event: str) -> None:
        """An app gives no verdict on a pull request it opened and approves none it had a hand in.

        GitHub refuses the first only when the verdict arrives, after the
        replies have left. Whether it refuses the second was not tried on
        this repository, and nothing here rests on it. Both are told here,
        before anything is sent. An approval is judged only by the tool
        main holds.
        """
        if event == "COMMENT":
            return
        if self.actor == self.pull["author"]:
            raise PublishError("an app gives no verdict on a pull request it opened; nothing was sent")
        if event != "APPROVE":
            return
        self.same_tool()
        self.whole_commits()
        (makers, made), (pushers, pushed) = self.makers(), self.pushers()
        if self.actor in makers | pushers:
            raise PublishError("an app does not approve a pull request it made a commit of or pushed to; nothing was sent")
        if not (made and pushed):
            raise PublishError("who made and pushed the commits of the pull request cannot be told; the approval was not sent")

    def verdicts(self) -> dict[str, dict[str, Any]]:
        """For every reviewer the verdict that was handed in last. A review that only comments or is not handed in yet changes none.

        The order is the time GitHub says each was handed in, not its id.
        Two verdicts of one reviewer at the same time leave the last one
        untold, and so does a verdict without a time: the run stops.
        """
        rows: dict[str, list[dict[str, Any]]] = {}
        for row in self.pub.pages(self.agent, f"/pulls/{self.pr}/reviews"):
            commit, body = row.get("commit_id"), row.get("body")
            login = self.bots.account(row.get("user"))
            fine = _is_id(row.get("id")) and login is not None and isinstance(row.get("state"), str)
            if not fine or not (commit is None or isinstance(commit, str)) or not (body is None or isinstance(body, str)):
                raise PublishError(_ODD_LIST)
            if row["state"] in _NO_VERDICT:
                continue
            # A state that is neither a verdict nor known to be none: whether it changes the reviewer's last word cannot be told.
            if row["state"] not in _VERDICTS:
                raise PublishError(_ODD_LIST)
            at = _moment(row.get("submitted_at"))
            if at is None:
                raise PublishError(_ODD_LIST)
            rows.setdefault(login, []).append({"id": row["id"], "reviewer": login, "state": row["state"], "commit_id": commit, "body": body or "", "at": at})
        last: dict[str, dict[str, Any]] = {}
        for reviewer, own in rows.items():
            latest = [row for row in own if row["at"] == max(one["at"] for one in own)]
            if len(latest) != 1:
                raise PublishError("which verdict a reviewer handed in last cannot be told from the times GitHub gives; nothing was sent")
            last[reviewer] = latest[0]
        return last

    def hunks(self) -> dict[str, list[list[tuple[int, str]]]]:
        """For every changed file that comes with a patch, where a comment can stand."""
        if self._hunks is None:
            found: dict[str, list[list[tuple[int, str]]]] = {}
            for row in self.pub.pages(self.agent, f"/pulls/{self.pr}/files"):
                name, patch = row.get("filename"), row.get("patch")
                if not isinstance(name, str) or not (patch is None or isinstance(patch, str)):
                    raise PublishError(_ODD_LIST)
                if patch is not None:
                    found[name] = _hunks(patch)
            self._hunks = found
        return self._hunks

    def threads(self) -> dict[int, list[dict[str, Any]]]:
        """Every review thread as it is now: the first comment, then its replies in order. Read anew each time.

        Every text of them is told to be of one version of its kind before
        anything is made of the threads, so a run never goes on past a text
        that follows two.
        """
        comments = []
        for row in self.pub.pages(self.agent, f"/pulls/{self.pr}/comments"):
            parent, review = row.get("in_reply_to_id"), row.get("pull_request_review_id")
            fine = _is_id(row.get("id")) and (parent is None or _is_id(parent)) and isinstance(row.get("body"), str)
            fine = fine and (review is None or _is_id(review))
            # Who answers whom is read from these names: one that names no account would pass for the same as another.
            login = self.bots.account(row.get("user"))
            if not fine or login is None:
                raise PublishError(_ODD_LIST)
            # A row that leaves the review out does not say that the comment came with none: only a null says so.
            told = "pull_request_review_id" in row
            comments.append({"id": row["id"], "root": parent or row["id"], "author": login, "body": row["body"], "review": review, "review_told": told})
        threads: dict[int, list[dict[str, Any]]] = {}
        for one in sorted(comments, key=lambda comment: int(comment["id"])):
            threads.setdefault(one["root"], []).append(one)
        if any(thread[0]["id"] != root for root, thread in threads.items()):
            raise PublishError(_ODD_LIST)
        self._told_apart(threads)
        return threads

    def _told_apart(self, threads: dict[int, list[dict[str, Any]]]) -> None:
        """Read every text of the threads by its kind, whatever it says and whether anything rests on it.

        A first comment is an inline comment. A reply of the account that
        opened the pull request is its author's, and a reply of anyone else
        a reviewer's, as is a reply of the account that wrote the first
        comment. A text that follows two versions of its kind stops the run
        here: which comment must be fixed and which thread is closed would
        depend on the version picked for it.
        """
        for thread in threads.values():
            self.formats.read_body("inline", thread[0]["body"])
            for one in thread[1:]:
                kinds = {"author_reply"} if one["author"] == self.pull["author"] else {"reviewer_reply"}
                if one["author"] == thread[0]["author"]:
                    kinds.add("reviewer_reply")
                for kind in sorted(kinds):
                    self.formats.read_body(kind, one["body"])

    @staticmethod
    def _thread_of(threads: dict[int, list[dict[str, Any]]], comment_id: int) -> Optional[list[dict[str, Any]]]:
        return next((thread for thread in threads.values() if any(one["id"] == comment_id for one in thread)), None)

    def _proposed(self, thread: list[dict[str, Any]]) -> Optional[int]:
        """The issue the author's latest reply in the thread proposes, or None when that reply proposes none."""
        own = [one for one in thread[1:] if one["author"] == self.pull["author"]]
        if not own:
            return None
        found, fields = self.formats.read_body("author_reply", own[-1]["body"])
        number = self.formats.issue_number(fields["issue"]) if not found and "issue" in fields else None
        return number if isinstance(number, int) else None

    def reply(self, threads: dict[int, list[dict[str, Any]]], reply: dict[str, Any], reviewer: bool, start: Optional[dict[str, Any]]) -> list[Any]:
        """The findings of one reply. A comment that is not in a thread of this pull request leaves the thread unknown."""
        facts: dict[str, Any] = {"pr": self.pr, "reply_to": reply["comment_id"], "actor": self.actor, "issues": self.issues()}
        thread = self._thread_of(threads, reply["comment_id"])
        if thread is not None:
            facts.update(thread_pr=self.pr, root_id=thread[0]["id"])
            facts["role_actor"] = thread[0]["author"] if reviewer else self.pull["author"]
        if not reviewer:
            facts["commits"] = self.commits()
            return list(self.formats.check("author_reply", reply["body"], facts, new=True))
        facts["head"] = self.pull["head"]
        if start is not None:
            facts["reviewed_head"] = start["head"]
        if thread is not None:
            facts["proposed_issue"] = self._proposed(thread)
        return list(self.formats.check("reviewer_reply", reply["body"], facts, new=True))

    def replies(self, replies: Sequence[dict[str, Any]], start: Optional[dict[str, Any]]) -> list[tuple[str, str]]:
        """Replies sent on their own. The app that opened the pull request answers as its author, any other as a reviewer."""
        threads = self.threads()
        reviewer = self.actor != self.pull["author"]
        return [
            (f"reply {number}", finding.shown())
            for number, reply in enumerate(replies, 1)
            for finding in self.reply(threads, reply, reviewer, start)
        ]

    def inline(self, comment: dict[str, Any], commit_id: str) -> list[Any]:
        path, line, side = comment["path"], comment["line"], comment["side"]
        hunks = self.hunks().get(path, [])
        places = [[path, number, where] for hunk in hunks for number, where in hunk]
        if "start_line" in comment or "start_side" in comment:
            first = comment.get("start_line")
            ordered = comment.get("start_side", side) == side and _is_id(first) and first < line
            if not (ordered and any((first, side) in hunk and (line, side) in hunk for hunk in hunks)):
                # A range that cannot be shown to lie within one stretch of changes has no place at all.
                places = []
        facts = {"commit_id": commit_id, "head": self.pull["head"], "location": [path, line, side], "locations": places}
        return list(self.formats.check("inline", comment["body"], facts, new=True))

    def blocking(self, threads: dict[int, list[dict[str, Any]]], inline: Sequence[str] = (), pending: Optional[dict[int, str]] = None) -> bool:
        """Whether a comment that must be fixed before the merge is open.

        A thread counts as closed only while its last word is the first
        author's, saying that it is settled or handed on. A first comment
        that cannot be read counts as one that must be fixed. `inline` are
        the comments about to be sent and `pending` the replies about to
        be sent, by thread.
        """
        asking, unread = self.required(inline)
        if asking or unread:
            return True
        for root, thread in self._must(threads):
            last = {"author": self.actor, "body": pending[root]} if pending and root in pending else thread[-1]
            if self._stands(thread, last) != "closed":
                return True
        return False

    def required(self, inline: Sequence[str]) -> tuple[int, bool]:
        """Of the comments about to be sent: how many ask for a fix before the merge, and whether one cannot be read.

        One that cannot be read is reported where it stands. It is not
        counted here, so the summary is not blamed for it a second time.
        """
        must = self.formats.kinds["inline"]["required_blocking"]
        asking, unread = 0, False
        for body in inline:
            found, fields = self.formats.read_body("inline", body, new=True)
            unread = unread or bool(found)
            asking += not found and fields.get("blocking") == must
        return asking, unread

    def asked(self) -> list[str]:
        """The review items in the order the body asks for them. A body that cannot be read asks for none."""
        found, fields = self.formats.read_body("pr_checklist", self.pull["body"])
        return [] if found else list(fields["policies"])

    def _must(self, threads: dict[int, list[dict[str, Any]]]) -> Iterator[tuple[int, list[dict[str, Any]]]]:
        """The threads whose first comment must be fixed before the merge. One that cannot be read is among them."""
        must = self.formats.kinds["inline"]["required_blocking"]
        for root, thread in threads.items():
            found, fields = self.formats.read_body("inline", thread[0]["body"])
            if found or fields.get("blocking") == must:
                yield root, thread

    def _stands(self, thread: list[dict[str, Any]], last: dict[str, Any]) -> str:
        """How a thread stands after `last`: open, closed, or closed at a commit that is not the head ("moved").

        What was settled at another commit is not what would be merged, so
        the first author has to say it once more for the head.
        """
        answer = self.formats.kinds["reviewer_reply"]
        if last is thread[0] or last["author"] != thread[0]["author"]:
            return "open"
        found, fields = self.formats.read_body("reviewer_reply", last["body"])
        if found or fields.get("resolution") not in (answer["settled_resolution"], answer["transfer_resolution"]):
            return "open"
        return "closed" if self.formats.commit_sha(fields["commit"]) == self.pull["head"] else "moved"

    def whole_threads(self, threads: dict[int, list[dict[str, Any]]], then: str = "nothing was sent") -> None:
        """A list of review comments that is not the whole of the pull request's hides a thread: nothing is told from it."""
        count = self.pull["review_comments"]
        ids = [one["id"] for thread in threads.values() for one in thread]
        # A comment that comes twice makes up the count for one that is missing, so each id counts once.
        if count is None or len(ids) != count or len(set(ids)) != count:
            raise PublishError(f"the list of review comments is not the whole of the pull request's; {then}")

    def unmoved(self) -> None:
        """Read the verdicts, the threads and the pull request once more, after everything else was read.

        What was checked is what is merged. A verdict that was handed in or
        dismissed meanwhile, a comment or a reply that was added or edited,
        and a pull request that was closed, turned to another branch or
        edited all stop the merge. The pull request is read last: it counts
        its review comments, so one that came after the threads were read
        still shows. What happens after these readings is not seen here.
        """
        if self._judged is None:
            raise PublishError("what the merge rests on was not read; nothing was sent")
        verdicts, threads = self._judged
        same = self.verdicts() == verdicts and self.threads() == threads
        if not same or self.pub.pull(self.agent, self.pr) != self.pull:
            raise PublishError("the pull request changed while the merge was being checked; nothing was sent")

    def review(
        self,
        spec: dict[str, Any],
        summary: str,
        comments: Sequence[dict[str, Any]],
        replies: Sequence[dict[str, Any]],
        start: Optional[dict[str, Any]],
    ) -> list[tuple[str, str]]:
        """The findings of a whole review, texts as they will be sent: replies, inline comments, then the summary.

        An approval rests on every thread, so the list of them must be the
        whole of the pull request's before the first reply leaves.
        """
        threads = self.threads()
        if spec["event"] == "APPROVE":
            self.whole_threads(threads)
        out: list[tuple[str, str]] = []
        pending: dict[int, str] = {}
        for number, reply in enumerate(replies, 1):
            out += [(f"reply {number}", finding.shown()) for finding in self.reply(threads, reply, True, start)]
            thread = self._thread_of(threads, reply["comment_id"])
            if thread is not None:
                pending[thread[0]["id"]] = reply["body"]
        for number, comment in enumerate(comments, 1):
            out += [(f"inline comment {number}", finding.shown()) for finding in self.inline(comment, spec["commit_id"])]
        facts: dict[str, Any] = {
            "event": spec["event"],
            "commit_id": spec["commit_id"],
            "head": self.pull["head"],
            "issues": self.issues(),
            "blocking": self.blocking(threads, [comment["body"] for comment in comments], pending),
            # What the summary says of the comments it comes with is read against the comments themselves.
            "blocking_comments": self.required([comment["body"] for comment in comments])[0],
            "requested": self.asked(),
        }
        if start is not None:
            facts.update(reviewed_head=start["head"], policies=start["policies"])
        return out + [("summary", finding.shown()) for finding in self.formats.check("review", summary, facts, new=True)]

    def handovers(self, threads: dict[int, list[dict[str, Any]]]) -> list[str]:
        """What is wrong with the handovers the threads end on.

        A handover holds only for the issue the author's last reply in the
        thread proposed, and only while that issue is an issue of this
        repository. A pull request is none.
        """
        agreed = self.formats.kinds["reviewer_reply"]["transfer_resolution"]
        why: list[str] = []
        for root, thread in threads.items():
            last = thread[-1]
            if last is thread[0] or last["author"] != thread[0]["author"]:
                continue
            found, fields = self.formats.read_body("reviewer_reply", last["body"])
            if found or fields.get("resolution") != agreed:
                continue
            number = self.formats.issue_number(fields["issue"]) if "issue" in fields else None
            proposed = self._proposed(thread)
            if proposed is None:
                why.append(f"thread {root}: the author's last reply proposes no issue to hand the comment on to")
            elif number != proposed:
                why.append(f"thread {root}: the issue agreed on is not the one the author proposed")
            elif proposed not in self.issues():
                why.append(f"thread {root}: the issue the comment is handed on to is not an issue of this repository")
        return why

    def approval(self, row: dict[str, Any], start: dict[str, Any], blocking: bool, threads: dict[int, list[dict[str, Any]]]) -> list[str]:
        """What is wrong with an approval as it stands now, and with the boxes of the body read against it."""
        review = self.formats.kinds["review"]
        must = [thread[0] for _, thread in self._must(threads)]
        facts = {
            "event": "APPROVE",
            "commit_id": row["commit_id"],
            "reviewed_head": start["head"],
            "head": self.pull["head"],
            "policies": start["policies"],
            "requested": self.asked(),
            "issues": self.issues(),
            "blocking": blocking,
            # The comments that came with this very review and must be fixed, as the threads show them now.
            "blocking_comments": sum(1 for first in must if first["review"] == row["id"]),
        }
        version = self.formats.of("review", row["body"])
        if version is not None and "comments" in version.kinds["review"] and not all(first["review_told"] for first in must):
            # The summary counts the comments that came with it. One that does not say which review it came with may be one of them.
            return ["which review a comment that must be fixed came with cannot be told, so what the approval counts cannot be read against it"]
        found, fields = self.formats.read_body("review", row["body"])
        found = list(found) or list(self.formats.check("review", row["body"], facts))
        if found:
            return [f"the approval does not hold as it stands: {finding.shown()}" for finding in found]
        met = [name for name, result in fields["results"].items() if result == review["satisfied_result"]]
        # An item that was handed on is not done: its box stays empty.
        if self.formats.check("pr_checklist", self.pull["body"], {"checked_ids": met, "retired_ids": []}):
            return ["the items checked off in the body are not the ones the approval found met"]
        return []

    def held(self, sha: str, start: dict[str, Any]) -> list[str]:
        """Every reason a merge must wait, read from GitHub in this run. An empty list lets it go.

        A lookup that fails stops the run instead: what cannot be read is
        never taken for "nothing stands in the way". So does a tool that
        is not the one main holds, and an account that carries the login
        of a bot or its account id, but not both.
        """
        self.same_tool()
        why: list[str] = []
        if not self.pull["open"]:
            why.append("the pull request is not open")
        if self.pull["base"] != MERGE_BASE:
            why.append(f"the pull request does not go into {MERGE_BASE}")
        if self.pull["head"] != sha:
            why.append("the head of the pull request is not the commit named for the merge")
        if start["head"] != sha:
            why.append("the record of the review's start is of another commit")
        if not self.unchanged(start):
            why.append("the pull request body is not the one the review started with")
        self.whole_commits()
        makers, made = self.makers()
        if not made:
            why.append("a commit does not name the account that made it")
        pushers, pushed = self.pushers()
        if not pushed:
            why.append("who pushed to the branch of the pull request cannot be told")
        # Everyone known to have had a hand in what is merged. While a part of the record is missing, nobody is known to have had none.
        involved, whole = makers | pushers, made and pushed
        last = self.verdicts()
        asking = sum(1 for row in last.values() if row["state"] == "CHANGES_REQUESTED")
        dismissed = sum(1 for row in last.values() if row["state"] == "DISMISSED")
        if asking:
            why.append(f"the last verdict of {asking} reviewer(s) asks for changes")
        if dismissed:
            why.append(f"the last verdict of {dismissed} reviewer(s) was dismissed")
        # Restrict approvals only. Any reviewer's last verdict can block the merge.
        approvers = self.approvers()
        approving = {
            reviewer: row
            for reviewer, row in sorted(last.items())
            if reviewer in approvers and row["state"] == "APPROVED" and row["commit_id"] == sha
        }
        if approvers <= involved:
            why.append("every designated approver opened the pull request, made a commit of it or pushed to its branch, so none is left to approve it")
        standing = [row for reviewer, row in approving.items() if whole and reviewer not in involved]
        if not standing:
            if involved & set(approving):
                why.append("an app approved a pull request it opened, made a commit of or pushed to; that approval does not count")
            why.append("no approval of this commit from a designated approver who had no hand in it")
        threads = self.threads()
        self.whole_threads(threads)
        self._judged = (last, threads)
        unanswered = sum(1 for thread in threads.values() if len(thread) == 1)
        if unanswered:
            why.append(f"{unanswered} review thread(s) have no reply")
        blocking = self.blocking(threads)
        if blocking:
            why.append("a comment that must be fixed before the merge is open")
        moved = sum(1 for root, thread in self._must(threads) if self._stands(thread, thread[-1]) == "moved")
        if moved:
            why.append(f"{moved} comment(s) that must be fixed were settled at a commit that is not the head")
        why += self.handovers(threads)
        for row in standing:
            why += self.approval(row, start, blocking, threads)
        return why

    def before_verdict(self, spec: dict[str, Any], comments: Sequence[dict[str, Any]], start: Optional[dict[str, Any]]) -> None:
        """Read the pull request and its threads once more. The verdict leaves only for what was judged."""
        self.pull = self.read_pull()
        if self.pull["head"] != spec["commit_id"]:
            raise PublishError("the pull request moved to another commit after the replies; the verdict was not sent")
        if start is not None and not self.unchanged(start):
            raise PublishError("the pull request body changed after the review started; the verdict was not sent")
        if spec["event"] != "APPROVE":
            return
        # The replies of this run are among the comments by now, and the pull request that was just read counts them.
        threads = self.threads()
        self.whole_threads(threads, "the approval was not sent")
        if self.blocking(threads, [comment["body"] for comment in comments]):
            raise PublishError("a comment that must be fixed before the merge is open; the approval was not sent")


def start_review(pub: Publisher, agent: str, pr: int, out: Path) -> dict[str, Any]:
    """Write down what a review is about to judge: the head, the review items and a digest of the body.

    The body itself is not kept. The record is made only of a body whose
    review request follows the format, and it never replaces a record
    that is there: a review that starts again says so with a new file.
    """
    formats = _formats()
    pull = pub.pull(agent, pr)
    found, fields = formats.read_body("pr_checklist", pull["body"])
    if found:
        raise Misformed([("pull request body", finding.shown()) for finding in found])
    record = {
        "version": START_VERSION,
        "repo": app.REPO,
        "pr": pr,
        "head": pull["head"],
        "policies": fields["policies"],
        "body": _body_digest(formats, pull["body"]),
    }
    report = {"dry_run": pub.dry_run, "pr": pr, "head": pull["head"], "items": len(fields["policies"])}
    if pub.dry_run:
        return report
    try:
        with open(out, "x", encoding="utf-8") as handle:
            json.dump(record, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
    except FileExistsError:
        raise PublishError("a record of a start is there already; a review that starts again takes a new file") from None
    except OSError:
        raise PublishError("the record of the start could not be written") from None
    return report


def _read_start(path: Optional[Path], pr: int) -> Optional[dict[str, Any]]:
    """The record of the review's start, or None when there is none that serves this pull request."""
    if path is None:
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != START_VERSION:
        return None
    policies = data.get("policies")
    fine = data.get("repo") == app.REPO and type(data.get("pr")) is int and data["pr"] == pr
    fine = fine and isinstance(data.get("head"), str) and bool(_FULL_SHA.match(data["head"]))
    fine = fine and isinstance(data.get("body"), str) and bool(_DIGEST.match(data["body"]))
    fine = fine and isinstance(policies, dict) and bool(policies)
    fine = fine and all(isinstance(key, str) and isinstance(value, str) for key, value in (policies or {}).items())
    return data if fine else None


# What an edit through call must keep to: the kinds a text of that path can be, and its name in a report.
# A pull request is an issue as well, so its body can be reached by the path of an issue.
_EDITS = (
    ("PATCH", r"/pulls/\d+", ("pr_checklist",), "pull request body"),
    ("PATCH", r"/issues/\d+", ("pr_checklist",), "pull request body"),
    ("PATCH", r"/pulls/comments/\d+", ("inline", "author_reply", "reviewer_reply"), "comment"),
    ("PUT", r"/pulls/\d+/reviews/\d+", ("review",), "summary"),
)


def _call_findings(pub: Publisher, agent: str, method: str, path: str, body: Any) -> list[tuple[str, str]]:
    """A new pull request follows the format, and an edit does not leave a format the text followed before.

    A text that did not follow the format is a record from before it, read
    by the standard of its time, so its edit is not held to the format.
    Only the body layer is asked for here.
    """
    given = isinstance(body, dict) and "body" in body
    # Anything but a string where the text goes is held as no text at all: it would take the text away.
    text = body["body"] if given and isinstance(body["body"], str) else ""
    if method == "POST" and path == "/pulls":
        found = _formats().check("pr_checklist", text, {"checked_ids": [], "retired_ids": []})
        return [("pull request body", finding.shown()) for finding in found]
    if not given:
        return []
    for verb, pattern, kinds, name in _EDITS:
        if method != verb or not re.fullmatch(pattern, path):
            continue
        formats = _formats()
        now = pub.get(agent, path)
        # An answer without the text says nothing about the format it followed.
        before = now.get("body", 0) if isinstance(now, dict) else 0
        if not (before is None or isinstance(before, str)):
            raise PublishError("GitHub's answer about the text to edit has an unexpected form")
        if path.startswith("/issues/") and "pull_request" not in now:
            # An issue that is no pull request has no format to keep.
            return []
        for kind in kinds:
            # The edit keeps the kind and the version the text followed.
            own = formats.of(kind, before or "")
            if own is not None:
                return [(name, finding.shown()) for finding in own.read_body(kind, text)[0]]
    return []


def check_files(rules: Rules, paths: Sequence[str]) -> dict[str, Any]:
    """Check files. A file name is shown only when the name itself is clean."""
    names = [Item(number, f"name of file {number}", os.path.basename(path)) for number, path in enumerate(paths, 1)]
    dirty = {finding.seq for finding in rules.scan(names)}
    items: list[Item] = []
    for number, path in enumerate(paths, 1):
        try:
            text = Path(path).read_text(encoding="utf-8")
        except (OSError, ValueError):
            raise PublishError(f"file {number} could not be read as text") from None
        shown = f"file {number}" if number in dirty else f"file {number} ({os.path.basename(path)})"
        items.append(Item(number, shown, text))
    findings = rules.scan(items)
    if findings:
        raise Blocked(findings)
    return {"files": len(items), "rules": len(rules.names)}


def post_comment(
    pub: Publisher, agent: str, number: int, text: str, record_path: Optional[Path] = None, resend: Iterable[int] = ()
) -> dict[str, Any]:
    if not text.strip():
        raise PublishError("the comment is empty")
    pub.scan([("comment as given", text)])
    body = pub.link_commits(agent, text.strip("\n"))
    requests = [make_request(1, agent, "POST", f"/issues/{number}/comments", {"body": body}, kind="comment", target=number)]
    pub.check(requests)
    if pub.dry_run:
        return _summary(pub, requests)
    return _summary(pub, requests, pub.deliver(requests, _record(record_path, "comment", agent, number), resend))


def _reply_requests(pub: Publisher, agent: str, pr: int, replies: Sequence[dict[str, Any]]) -> list[Request]:
    return [
        make_request(
            seq,
            agent,
            "POST",
            f"/pulls/{pr}/comments/{reply['comment_id']}/replies",
            {"body": pub.link_commits(agent, reply["body"])},
            kind="reply",
            target=pr,
            parent=reply["comment_id"],
        )
        for seq, reply in enumerate(replies, 1)
    ]


def _linked(pub: Publisher, agent: str, replies: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"comment_id": reply["comment_id"], "body": pub.link_commits(agent, reply["body"])} for reply in replies]


def post_replies(
    pub: Publisher,
    agent: str,
    pr: int,
    replies: Any,
    record_path: Optional[Path] = None,
    resend: Iterable[int] = (),
    start_path: Optional[Path] = None,
) -> dict[str, Any]:
    replies = _reply_list(replies)
    pub.scan((f"reply {number} as given", reply["body"]) for number, reply in enumerate(replies, 1))
    replies = _linked(pub, agent, replies)
    requests = _reply_requests(pub, agent, pr, replies)
    pub.check(requests)
    found = Gate(pub, agent, pr).replies(replies, _read_start(start_path, pr))
    if found:
        raise Misformed(found)
    if pub.dry_run:
        return _summary(pub, requests)
    return _summary(pub, requests, pub.deliver(requests, _record(record_path, "replies", agent, pr), resend))


def _review_parts(spec: Any) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    allowed = {"body", "event", "commit_id", "comments", "thread_replies"}
    if not isinstance(spec, dict) or set(spec) - allowed:
        raise PublishError("the review holds keys that are not part of a review")
    if spec.get("event") not in _STATES or not isinstance(spec.get("body"), str) or not spec["body"].strip():
        raise PublishError("the review needs a body and an event of APPROVE, REQUEST_CHANGES or COMMENT")
    if not isinstance(spec.get("commit_id"), str) or not _FULL_SHA.match(spec["commit_id"]):
        raise PublishError("the review needs the full hash of the commit it judged")
    comments = [] if spec.get("comments") is None else spec["comments"]
    if not isinstance(comments, list):
        raise PublishError("the inline comments must be a list")
    cleaned = []
    for comment in comments:
        entry = {key: value for key, value in comment.items() if value is not None} if isinstance(comment, dict) else {}
        need, extra = {"path", "line", "side", "body"}, {"start_line", "start_side"}
        ok = need <= set(entry) and not set(entry) - need - extra
        ok = ok and isinstance(entry.get("line"), int) and isinstance(entry.get("path"), str)
        if not ok or not isinstance(entry.get("body"), str) or not entry["body"].strip():
            raise PublishError("an inline comment needs path, line, side and body")
        cleaned.append(entry)
    return spec, cleaned, _reply_list([] if spec.get("thread_replies") is None else spec["thread_replies"])


def submit_review(
    pub: Publisher,
    agent: str,
    pr: int,
    spec: Any,
    record_path: Optional[Path] = None,
    resend: Iterable[int] = (),
    start_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Replies first, the verdict last. The verdict waits while any reply is unsettled.

    Every text is held to its format before the first reply leaves, and
    the pull request is read once more before the verdict does.
    """
    spec, comments, replies = _review_parts(spec)
    given = [("summary as given", spec["body"])]
    given += [(f"inline comment {number} as given", comment["body"]) for number, comment in enumerate(comments, 1)]
    given += [(f"reply {number} as given", reply["body"]) for number, reply in enumerate(replies, 1)]
    pub.scan(given)
    gate = Gate(pub, agent, pr)
    if gate.pull["head"] != spec["commit_id"]:
        raise PublishError("the review judged a commit that is not the head of the pull request; nothing was sent")
    gate.may_judge(spec["event"])
    start = _read_start(start_path, pr)
    if start is not None and not gate.unchanged(start):
        raise PublishError("the pull request body is not the one the review started with; start the review again. Nothing was sent")
    replies = _linked(pub, agent, replies)
    reply_requests = _reply_requests(pub, agent, pr, replies)
    payload = {
        "body": pub.link_commits(agent, spec["body"]),
        "event": spec["event"],
        "commit_id": spec["commit_id"],
        "comments": [{**comment, "body": pub.link_commits(agent, comment["body"])} for comment in comments],
    }
    verdict = make_request(
        len(reply_requests) + 1,
        agent,
        "POST",
        f"/pulls/{pr}/reviews",
        payload,
        kind="review",
        target=pr,
        head=spec["commit_id"],
        event=spec["event"],
    )
    requests = reply_requests + [verdict]
    pub.check(requests)
    found = gate.review(spec, payload["body"], payload["comments"], replies, start)
    if found:
        raise Misformed(found)
    if pub.dry_run:
        return _summary(pub, requests)
    # The record is of one head: replies sent for another commit do not count for this review.
    record = _record(record_path, "review", agent, pr, head=spec["commit_id"])
    # Replies and the verdict are one job: both starting points are known before the first reply leaves.
    pub.started(record, requests)
    sent = pub.deliver(reply_requests, record, resend)
    gate.before_verdict(spec, payload["comments"], start)
    sent += pub.deliver([verdict], record, resend)
    return _summary(pub, requests, sent)


# Paths whose bodies are plain text. Git objects and file contents carry
# encoded text that a string check cannot read; those go through push only.
# A review, an inline comment and a reply are not here: each is posted by its
# own command, which holds it to its format. A merge is not here either: the
# merge command reads what the merge rests on before it asks for one.
_CALL_PATHS = (
    ("POST", r"/issues"),
    ("PATCH", r"/issues/\d+"),
    ("POST", r"/issues/\d+/comments"),
    ("PATCH", r"/issues/comments/\d+"),
    ("DELETE", r"/issues/comments/\d+"),
    ("POST", r"/issues/\d+/labels"),
    ("PUT", r"/issues/\d+/labels"),
    ("DELETE", r"/issues/\d+/labels/[^/?#]+"),
    ("POST", r"/pulls"),
    ("PATCH", r"/pulls/\d+"),
    ("PATCH", r"/pulls/comments/\d+"),
    ("DELETE", r"/pulls/comments/\d+"),
    ("PUT", r"/pulls/\d+/reviews/\d+"),
    ("POST", r"/labels"),
    ("PATCH", r"/labels/[^/?#]+"),
    ("POST", r"/milestones"),
    ("PATCH", r"/milestones/\d+"),
)


_MERGE_PATH = r"/pulls/\d+/merge"


def call(
    pub: Publisher,
    agent: str,
    method: str,
    path: str,
    body: Any = None,
    record_path: Optional[Path] = None,
    resend: Iterable[int] = (),
) -> dict[str, Any]:
    """One write to a path of the repository whose body is plain text."""
    if re.fullmatch(_MERGE_PATH, path):
        raise PublishError("a merge is not sent through call; the merge command reads what it rests on first. Nothing was sent")
    if not any(method == allowed and re.fullmatch(pattern, path) for allowed, pattern in _CALL_PATHS):
        raise PublishError("this method and path are not on the list of plain-text writes; commits and files go through push")
    if body is not None and not isinstance(body, dict):
        raise PublishError("the request body must be a JSON object")
    requests = [make_request(1, agent, method, path, body)]
    pub.check(requests)
    found = _call_findings(pub, agent, method, path, body)
    if found:
        raise Misformed(found)
    if pub.dry_run:
        return _summary(pub, requests)
    record = _record(record_path, "call", agent, f"{method} {hashlib.sha256(path.encode()).hexdigest()[:16]}")
    sent = pub.deliver(requests, record, resend)
    return _summary(pub, requests, sent)


# --- Merging ------------------------------------------------------------------

_COAUTHOR = re.compile(r"(?im)^[ \t]*co-authored-by[ \t]*:")
_PR_SUFFIX = re.compile(r"\(#([0-9]+)\)\Z")


def _squash_message(text: str, pr: int) -> tuple[str, str]:
    """The title and the body of the squash commit: a title, an empty line, a body."""
    lines = text.rstrip("\n").split("\n")
    plain = "\r" not in text and len(lines) >= 3 and lines[0] == lines[0].strip() != "" and lines[1] == "" and lines[2].strip() != ""
    if not plain:
        raise PublishError("the commit message needs a title, an empty line and a body; nothing was sent")
    named = _PR_SUFFIX.search(lines[0])
    if named is None or int(named.group(1)) != pr:
        raise PublishError(f"the title of the commit message must end with (#{pr}); nothing was sent")
    if _COAUTHOR.search(text):
        raise PublishError("the commit message names a co-author; nothing was sent")
    return lines[0], "\n".join(lines[2:])


def _made_message(pub: Publisher, agent: str, sha: str, title: str, body: str) -> str:
    """Whether the commit GitHub made carries the message that was sent: matches, differs or not read."""
    try:
        got = pub.get(agent, f"/commits/{sha}")
    except PublishError:
        return "not read"
    commit = got.get("commit") if isinstance(got, dict) else None
    message = commit.get("message") if isinstance(commit, dict) else None
    if not isinstance(message, str):
        return "not read"
    return "matches" if message.rstrip("\n") == f"{title}\n\n{body}" else "differs"


def merge(pub: Publisher, agent: str, pr: int, message: str, sha: str, start_path: Optional[Path]) -> dict[str, Any]:
    """Squash-merge a pull request at the commit that was approved.

    The message is checked like any text that leaves. Then everything the
    merge rests on is read from GitHub in this run: who the bots are, from
    the commit the default branch stands on, and that the tool that runs
    is the one of that commit; that the pull request is open and goes into
    the default branch, that its head is the commit
    named, that a designated approver approved that commit without opening
    the pull request, making a commit of it or pushing to its branch, that
    no reviewer's last verdict stands against it, that every
    thread was answered and none that must be fixed is open, and that the
    body and its boxes are the ones the approval judged. Last of all the
    verdicts, the threads and the pull request are read once more: a
    verdict or a reply that changed while the rest was read, and a pull
    request that was closed, turned to another branch or edited, are not
    merged. What changes between that reading and the request is not seen.
    The request names the commit, so a head that moves afterwards is
    refused by GitHub, and the merge is not asked for again.
    """
    if agent != MERGER:
        raise PublishError(f"only the {MERGER} app merges; nothing was sent")
    if not _FULL_SHA.match(sha):
        raise PublishError("the merge needs the full hash of the approved commit; nothing was sent")
    title, body = _squash_message(message, pr)
    asked = {"sha": sha, "merge_method": "squash", "commit_title": title, "commit_message": body}
    request = make_request(1, agent, "PUT", f"/pulls/{pr}/merge", asked)
    pub.check([request])
    start = _read_start(start_path, pr)
    if start is None:
        raise PublishError("the merge needs the record the approving review started with; nothing was sent")
    gate = Gate(pub, agent, pr)
    why = gate.held(sha, start)
    if why:
        raise Held(why)
    gate.unmoved()
    report: dict[str, Any] = {"dry_run": pub.dry_run, "pr": pr, "head": sha, "strings_checked": pub.checked}
    if pub.dry_run:
        return report
    answer = pub.send(request)
    made = answer.get("sha") if isinstance(answer, dict) else None
    if not isinstance(answer, dict) or answer.get("merged") is not True or not isinstance(made, str) or not _FULL_SHA.match(made):
        raise PublishError("GitHub's answer to the merge has an unexpected form; look at the pull request before anything else")
    report.update(merged=True, commit=made, message=_made_message(pub, agent, made, title, body))
    return report


def _git(
    repo_dir: str, args: Sequence[str], runner: Callable[..., Any], data: Optional[bytes] = None, settings: Sequence[str] = ()
) -> bytes:
    """Run git in the clone. `settings` are `name=value` pairs that hold for this run only."""
    more = {} if data is None else {"input": data}
    given = [part for pair in settings for part in ("-c", pair)]
    try:
        done = runner(["git", "-C", repo_dir, *given, *args], capture_output=True, timeout=GIT_TIMEOUT, **more)
    except subprocess.TimeoutExpired:
        raise PublishError(f"git {args[0]} did not finish in time") from None
    except OSError:
        raise PublishError("could not run git") from None
    if done.returncode != 0:
        raise PublishError(f"git {args[0]} failed")
    return done.stdout


def _changes(raw: bytes) -> Iterator[tuple[str, str, str, bytes]]:
    """Parse `git diff-tree -r -z`: (new mode, new hash, status, path as bytes)."""
    fields = raw.split(b"\0")
    for index in range(0, len(fields) - 1, 2):
        meta = fields[index].decode("ascii").lstrip(":").split(" ")
        yield meta[1], meta[3], meta[4][:1], fields[index + 1]


def branch_forms(branch: str) -> tuple[str, ...]:
    """Every form in which a push sends the branch name: as it is, as a ref, in the lookup and in the update."""
    base = f"/repos/{app.REPO}/git"
    return (branch, f"refs/heads/{branch}", f"{base}/ref/heads/{branch}", f"{base}/refs/heads/{branch}")


def push(
    pub: Publisher,
    agent: str,
    repo_dir: str,
    branch: str,
    allow_binary: Iterable[str] = (),
    then_sync: bool = False,
    record_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Check every commit that would be published, then publish exactly those.

    Each commit is checked as it stands: its message, the paths it touches,
    removed ones included, and the whole content of every file it adds or
    changes. A link is checked by the target text git stores, not by the file
    it points at. A file that is not text passes only when the hash of its
    content was named.

    Which local commit became which commit on GitHub is kept in a record,
    written before the first object is sent and completed after the last.
    With `then_sync` the local branch is moved onto the published commits;
    what that needs is checked before anything is published.
    """
    allowed = set(allow_binary)
    if not all(_SHA256.match(entry) for entry in allowed):
        raise PublishError("a binary file is allowed by the SHA-256 of its content, in lower-case hex")
    # The branch name goes into the first lookup, so it is checked before any request leaves.
    carried = "\n".join(branch_forms(branch))
    named = pub.rules.scan([Item(1, "branch name", carried)])
    if named:
        raise Blocked(named)
    try:
        local_ref = app.checked_branch(repo_dir, branch, pub.runner)
    except app.AppError as err:
        raise PublishError(str(err)) from None
    kept = _pushed_path(repo_dir, branch, pub.runner, record_path)
    earlier = _load_pushed(kept, branch)
    if earlier is not None and earlier["state"] == "published":
        if _text(repo_dir, ["rev-parse", "--verify", f"{local_ref}^{{commit}}"], pub.runner) == earlier["commits"][-1]["local"]:
            raise PublishError("these commits were published already; run sync to move the branch onto them")
    if then_sync:
        _ready(repo_dir, local_ref, pub.runner)
    try:
        plan = app.push_plan(agent, repo_dir, branch, pub.opener, pub.runner)
    except app.AppError as err:
        hint = ""
        if earlier is not None and earlier["state"] == "publishing":
            hint = ". An earlier push of this branch did not report how it ended; see the README on aligning by hand"
        raise PublishError(f"{err}{hint}") from None
    commits: list[str] = plan["commits"]
    total = len(commits)
    names: list[Item] = []
    entries: list[tuple[str, int, str, str, str, str]] = []  # where, index, mode, hash, status, path
    texts: list[tuple[str, str]] = []
    parent = plan["base"]
    for number, commit in enumerate(commits, 1):
        where = f"commit {number} of {total}"
        # The same derivation the registration tool uses for the message it sends.
        message = _git(repo_dir, ["log", "-1", "--format=%B", commit], pub.runner).decode("utf-8", "replace").strip()
        texts.append((f"{where}: message", message))
        raw = _git(repo_dir, ["diff-tree", "-r", "--no-renames", "--no-commit-id", "-z", parent, commit], pub.runner)
        for index, (mode, sha, status, path_bytes) in enumerate(_changes(raw), 1):
            try:
                path = path_bytes.decode("utf-8")
            except UnicodeDecodeError:
                raise PublishError(f"{where}: path {index} is not valid UTF-8") from None
            names.append(Item(len(names) + 1, f"{where}: path {index}", path))
            entries.append((where, index, mode, sha, status, path))
        parent = commit
    findings = pub.rules.scan(names)
    dirty = {(finding.place) for finding in findings}
    unreadable: list[Finding] = []
    for where, index, mode, sha, status, path in entries:
        if status == "D":
            continue
        shown = f"{where}: file {index}" if f"{where}: path {index}" in dirty else f"{where}: {path}"
        if mode not in ("100644", "100755", "120000"):
            raise PublishError(f"{shown} is not a regular file or link and cannot be checked")
        content = _git(repo_dir, ["cat-file", "blob", sha], pub.runner)
        try:
            text = content.decode("utf-8")
            if "\0" in text:
                raise ValueError("binary")
        except ValueError:
            digest = hashlib.sha256(content).hexdigest()
            if mode == "120000" or digest not in allowed:
                unreadable.append(Finding(0, shown, f"not text; to let it pass, name its content with --allow-binary {digest}", ()))
            continue
        texts.append((f"{shown} (link target)" if mode == "120000" else shown, text))
    items = [Item(len(names) + number, place, text) for number, (place, text) in enumerate(texts, 1)]
    findings += pub.rules.scan(items) + unreadable
    if findings:
        raise Blocked(findings)
    pub.checked += 1 + len(names) + len(items)
    report: dict[str, Any] = {"dry_run": pub.dry_run, "branch": branch, "base": plan["base"], "commits": total, "strings_checked": pub.checked}
    if pub.dry_run or not commits:
        return report
    result: dict[str, Any] = {"version": PUSHED_VERSION, "branch": branch, "base": plan["base"], "state": "publishing", "head": None}

    def last_look() -> None:
        """Runs when the push has compared its plan again, with only local reads left before the first object."""
        if then_sync:
            # The checks took time: what the move needs is looked at again, not only before them.
            _ready(repo_dir, local_ref, pub.runner)
        # A result that could not be kept must not come into being.
        _save_pushed(kept, {**result, "commits": [{"local": commit, "remote": None} for commit in commits]})

    try:
        pushed = app.push(
            agent, repo_dir, branch, pub.opener, pub.runner, expected_base=plan["base"], expected_commits=commits, before_send=last_look
        )
    except app.AppError as err:
        raise PublishError(str(err)) from None
    report["pushed"] = pushed
    result.update(state="published", head=pushed["head"], commits=[{"local": one["local"], "remote": one["remote"]} for one in pushed["commits"]])
    if [one["local"] for one in result["commits"]] != commits or not _pushed_ok(result, branch):
        raise PublishError(f"the commits were published, head {pushed['head']}, but the result has an unexpected form; look at the branch")
    try:
        _save_pushed(kept, result)
    except PublishError:
        raise PublishError(f"the commits were published, head {pushed['head']}, but the result could not be kept; see the README on aligning by hand") from None
    if then_sync:
        try:
            report["synced"] = sync(pub, agent, repo_dir, branch, record_path)
        except Blocked:
            raise
        except Unfinished as err:
            # The refs did move: saying that they did not would send the reader looking for the wrong thing.
            raise Unfinished(f"the commits were published, head {pushed['head']}: {err}") from None
        except PublishError as err:
            raise PublishError(f"the commits were published, head {pushed['head']}, but the local branch was not moved: {err}. Run sync to go on") from None
    return report


# --- Moving a branch onto what was published from it ---------------------------

BACKUP_REFS = "refs/asf/backup"
PUSHED_VERSION = 1
# The addresses under which a clone's origin is this repository. Nothing else is contacted.
_SSH_USER = "git"
ORIGINS: tuple[str, ...] = tuple(
    f"{prefix}{app.REPO}{suffix}"
    for prefix in ("https://github.com/", f"{_SSH_USER}@github.com:", f"ssh://{_SSH_USER}@github.com/")
    for suffix in ("", ".git")
)
_NO_COMMIT = "0" * 40


def _text(repo_dir: str, args: Sequence[str], runner: Callable[..., Any]) -> str:
    return _git(repo_dir, args, runner).decode("utf-8", "replace").strip()


def _ref(repo_dir: str, ref: str, runner: Callable[..., Any]) -> Optional[str]:
    """The commit a ref points at, or None when there is no such ref."""
    rows = [row.split(" ", 1) for row in _text(repo_dir, ["for-each-ref", "--format=%(objectname) %(refname)", ref], runner).splitlines()]
    return next((row[0] for row in rows if row[1:] == [ref]), None)


def _pushed_path(repo_dir: str, branch: str, runner: Callable[..., Any], given: Optional[Path]) -> Path:
    """Where the result of a push is kept: inside the clone's git directory, where git never takes it for a file of the work."""
    if given is not None:
        return given
    home = _text(repo_dir, ["rev-parse", "--absolute-git-dir"], runner)
    return Path(home) / "asf" / "pushed" / (urllib.parse.quote(branch, safe="") + ".json")


def _pushed_ok(data: Any, branch: str) -> bool:
    if not isinstance(data, dict) or data.get("version") != PUSHED_VERSION or data.get("branch") != branch:
        return False
    commits = data.get("commits")
    if data.get("state") not in ("publishing", "published") or not isinstance(commits, list) or not commits:
        return False
    if not isinstance(data.get("base"), str) or not _FULL_SHA.match(data["base"]):
        return False
    published = data["state"] == "published"
    for one in commits:
        if not isinstance(one, dict) or not isinstance(one.get("local"), str) or not _FULL_SHA.match(one["local"]):
            return False
        remote = one.get("remote")
        if published and not (isinstance(remote, str) and _FULL_SHA.match(remote)):
            return False
        if not published and remote is not None:
            return False
    return data.get("head") == (commits[-1]["remote"] if published else None)


def _load_pushed(path: Path, branch: str) -> Optional[dict[str, Any]]:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise PublishError("the record of the push could not be read; nothing was changed") from None
    if not _pushed_ok(data, branch):
        raise PublishError("the record of the push is not one of this branch or has an unexpected form; nothing was changed")
    return data


def _save_pushed(path: Path, data: dict[str, Any]) -> None:
    """Hashes only, never text. Written whole or not at all."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handle, name = tempfile.mkstemp(prefix=".pushed-", dir=str(path.parent))
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as out:
                json.dump(data, out, indent=1)
                out.flush()
                os.fsync(out.fileno())
            os.replace(name, path)
        except BaseException:
            if os.path.exists(name):
                os.unlink(name)
            raise
    except OSError:
        raise PublishError("the record of the push could not be written") from None


def _ready(repo_dir: str, local_ref: str, runner: Callable[..., Any]) -> str:
    """What has to hold before a branch may move: it is checked out, nothing is unsaved, origin is this repository.

    Returns the address of origin that was compared, for the fetch to use as it is.
    """
    try:
        checked_out = _text(repo_dir, ["symbolic-ref", "--quiet", "HEAD"], runner)
    except PublishError:
        checked_out = ""
    if checked_out != local_ref:
        raise PublishError("the branch is not the one checked out; nothing was changed")
    if _git(repo_dir, ["status", "--porcelain", "--untracked-files=all"], runner).strip():
        raise PublishError("the working tree holds changes or files git does not track; nothing was changed")
    try:
        address = _text(repo_dir, ["remote", "get-url", "origin"], runner)
    except PublishError:
        address = ""
    # The address itself is not shown: it may carry a name or a token.
    if address not in ORIGINS:
        raise PublishError("the clone's origin is not this repository; that address was not contacted and nothing was changed")
    return address


def _remote_head(pub: Publisher, agent: str, branch: str) -> str:
    found = pub.get(agent, f"/git/ref/heads/{branch}")
    target = found.get("object") if isinstance(found, dict) else None
    sha = target.get("sha") if isinstance(target, dict) else None
    if not isinstance(sha, str) or not _FULL_SHA.match(sha):
        raise PublishError("GitHub's answer about the branch has an unexpected form; nothing was changed")
    return sha


def _same_work(repo_dir: str, base: str, pairs: Sequence[tuple[str, str]], runner: Callable[..., Any]) -> None:
    """Each published commit must be its local commit again: same parent line, same tree, same message."""
    different = PublishError("the commits are not the pairs the record of the push names; nothing was changed")
    local_parent = remote_parent = base
    for local, remote in pairs:
        try:
            for commit, parent in ((local, local_parent), (remote, remote_parent)):
                if _text(repo_dir, ["rev-list", "--parents", "-n", "1", commit], runner).split() != [commit, parent]:
                    raise different
            trees = {_text(repo_dir, ["rev-parse", f"{commit}^{{tree}}"], runner) for commit in (local, remote)}
            # Compared as a push sends it: without the blank ends.
            messages = {_text(repo_dir, ["log", "-1", "--format=%B", commit], runner) for commit in (local, remote)}
        except PublishError:
            raise different from None
        if len(trees) != 1 or len(messages) != 1:
            raise different
        local_parent, remote_parent = local, remote


def sync(pub: Publisher, agent: str, repo_dir: str, branch: str, record_path: Optional[Path] = None) -> dict[str, Any]:
    """Move the local branch onto the commits a push published from it.

    A push rebuilds each commit on GitHub, so the published commits have
    other hashes than the local ones. Until the local branch stands on the
    published commits, the next push would send the same work again.

    The pairs come from the record the push kept, never from a guess over
    the two histories. The branch moves only when each pair is the same
    work, the branch on GitHub is still where the push left it, and the
    local branch stands on the last local commit of the record. The commit
    it stood on is kept under BACKUP_REFS. No file of the working tree is
    written: both heads have the same tree. The backup, the branch and the
    ref that follows origin change together or not at all.

    A branch that already stands on the published commits only gets what
    is still missing, so a run that stopped half-way can be run again.
    """
    try:
        local_ref = app.checked_branch(repo_dir, branch, pub.runner)
    except app.AppError as err:
        raise PublishError(str(err)) from None
    # The name goes to GitHub in the lookup and to origin in the fetch, so it is checked first, as a push checks it.
    named = pub.rules.scan([Item(1, "branch name", "\n".join(branch_forms(branch)))])
    if named:
        raise Blocked(named)
    kept = _load_pushed(_pushed_path(repo_dir, branch, pub.runner, record_path), branch)
    if kept is None:
        raise PublishError("there is no record of a push of this branch; nothing was changed")
    if kept["state"] != "published":
        raise PublishError("the record does not hold the result of the push; nothing was changed. See the README on aligning by hand")
    pairs = [(one["local"], one["remote"]) for one in kept["commits"]]
    last_local, last_remote = pairs[-1]
    backup, tracking = f"{BACKUP_REFS}/{branch}/{last_local}", f"refs/remotes/origin/{branch}"

    def here() -> tuple[str, str]:
        """Where the clone stands: the commit that is checked out and the address of origin. Reads nothing outside it."""
        address = _ready(repo_dir, local_ref, pub.runner)
        head = _text(repo_dir, ["rev-parse", "--verify", "HEAD^{commit}"], pub.runner)
        if head not in (last_local, last_remote):
            raise PublishError("the branch does not stand on the commits the record of the push names; nothing was changed")
        return head, address

    def there() -> None:
        if _remote_head(pub, agent, branch) != last_remote:
            raise PublishError("the branch on GitHub is no longer where the push left it; nothing was changed")

    head, address = here()
    there()
    # Fetches the objects and writes no ref and no FETCH_HEAD, from the address that was compared and not from
    # whatever origin names by now. git rewrites an address once, by the longest rule that fits it. So the
    # address travels under a name made for this run: no rule in the clone's settings fits that name better
    # than the one given here, and none gets a turn at the address the name stands for.
    alias = f"asf-sync-{secrets.token_hex(16)}:"
    _git(
        repo_dir,
        ["fetch", "--quiet", "--refmap=", "--no-write-fetch-head", "--no-tags", "--no-prune", "--no-recurse-submodules", alias, local_ref],
        pub.runner,
        settings=[f"url.{address}.insteadOf={alias}"],
    )
    _same_work(repo_dir, kept["base"], pairs, pub.runner)
    report: dict[str, Any] = {
        "dry_run": pub.dry_run,
        "branch": branch,
        "was": head,
        "now": last_remote,
        "commits": len(pairs),
        "backup": {"ref": backup, "commit": last_local},
    }
    if pub.dry_run:
        return report
    # Read again right before the refs change: GitHub first, since that answer takes time, and the clone last.
    there()
    held = _ref(repo_dir, backup, pub.runner)
    if held not in (None, last_local):
        raise PublishError("the backup ref is taken by another commit; nothing was changed")
    follows = _ref(repo_dir, tracking, pub.runner)
    # Each ref is named with the value it was seen at: one that needs no change is verified, so that a ref
    # that moved in the meantime fails the whole transaction.
    steps = [f"verify {backup} {last_local}" if held else f"create {backup} {last_local}"]
    steps.append(f"update {local_ref} {last_remote} {last_local}" if head == last_local else f"verify {local_ref} {last_remote}")
    steps.append(f"verify {tracking} {last_remote}" if follows == last_remote else f"update {tracking} {last_remote} {follows or _NO_COMMIT}")
    if here() != (head, address):
        raise PublishError("the branch moved while it was being compared; nothing was changed")
    # One transaction: every step or none.
    _git(repo_dir, ["update-ref", "-m", "asf sync", "--stdin"], pub.runner, ("\n".join(steps) + "\n").encode("ascii"))
    try:
        _git(repo_dir, ["branch", "--quiet", f"--set-upstream-to=origin/{branch}", branch], pub.runner)
        fine = (
            _text(repo_dir, ["rev-parse", "--verify", "HEAD^{commit}"], pub.runner) == last_remote
            and not _git(repo_dir, ["status", "--porcelain", "--untracked-files=all"], pub.runner).strip()
            and _text(repo_dir, ["rev-parse", "--abbrev-ref", f"{branch}@{{upstream}}"], pub.runner) == f"origin/{branch}"
            and _ref(repo_dir, tracking, pub.runner) == last_remote
            and _ref(repo_dir, backup, pub.runner) == last_local
        )
    except PublishError:
        fine = False
    if not fine:
        raise Unfinished(
            "the branch stands on the published commits and the backup is kept, "
            "but setting what it follows or the last look did not finish; run sync again"
        )
    report["upstream"] = f"origin/{branch}"
    return report


# --- Command line ------------------------------------------------------------


def _number(value: str) -> int:
    if not re.fullmatch(r"[1-9][0-9]{0,8}", value):
        raise argparse.ArgumentTypeError("must be a positive number")
    return int(value)


def _read_json(source: str) -> Any:
    try:
        return json.loads(Path(source).read_text(encoding="utf-8"))
    except OSError:
        raise PublishError("the input file could not be read") from None
    except ValueError:
        raise PublishError("the input file is not JSON") from None


def _read_text(source: str) -> str:
    try:
        return Path(source).read_text(encoding="utf-8")
    except (OSError, ValueError):
        raise PublishError("the input file could not be read as text") from None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Check what is about to be published, then publish it as an agent's app.")
    sub = parser.add_subparsers(dest="command", required=True)
    agents = sorted(app.AGENTS)

    def sending(name: str, text: str) -> argparse.ArgumentParser:
        one = sub.add_parser(name, help=text)
        one.add_argument("agent", choices=agents)
        return one

    def common(one: argparse.ArgumentParser, record: bool = True) -> None:
        one.add_argument("--dry-run", action="store_true", help="run the same checks, send nothing, write no record")
        if record:
            one.add_argument("--record", help="where the outcome of each request is kept (default: next to the input)")
            one.add_argument("--resend", type=_number, action="append", default=[], metavar="SEQ",
                             help="send this request again although it was started before; look on GitHub first")

    chk = sub.add_parser("check", help="check files against the rules; sends nothing")
    chk.add_argument("files", nargs="+")

    com = sending("comment", "post a comment on an issue or pull request")
    com.add_argument("number", type=_number)
    com.add_argument("file", help="the comment as a text file")
    common(com)

    rep = sending("replies", "reply in review threads of a pull request")
    rep.add_argument("pr", type=_number)
    rep.add_argument("file", help='JSON: [{"comment_id": 1, "body": "..."}]')
    began = "the record review-start wrote; a reviewer's texts are not sent without it"
    rep.add_argument("--start", help=began)
    common(rep)

    rev = sending("review", "submit a review: thread replies first, the verdict last")
    rev.add_argument("pr", type=_number)
    rev.add_argument("file", help="JSON with body, event, commit_id, comments and thread_replies")
    rev.add_argument("--start", help=began)
    common(rev)

    beg = sending("review-start", "write down the head and the review items a review is about to judge")
    beg.add_argument("pr", type=_number)
    beg.add_argument("file", help="where the record is written; a file that is there is never replaced")
    common(beg, record=False)

    mer = sending("merge", "squash-merge a pull request at the commit that was approved")
    mer.add_argument("pr", type=_number)
    mer.add_argument("file", help="the message of the squash commit: a title ending with (#PR), an empty line, a body")
    mer.add_argument("--sha", required=True, help="the full hash of the approved commit; the merge is asked for this commit only")
    mer.add_argument("--start", required=True, help="the record review-start wrote for the approving review")
    common(mer, record=False)

    cal = sending("call", "one write to a plain-text path of the repository")
    cal.add_argument("method", choices=("POST", "PATCH", "PUT", "DELETE"))
    cal.add_argument("path", help="path below the repository, such as /issues/12/labels")
    cal.add_argument("--input", help="JSON file with the request body")
    common(cal)

    pus = sending("push", "publish local commits of a branch after checking each of them")
    pus.add_argument("--branch", required=True)
    pus.add_argument("--repo-dir", default=".", help="local clone (default: the current directory)")
    pus.add_argument("--allow-binary", action="append", default=[], metavar="SHA256",
                     help="let a file that is not text pass, named by the SHA-256 of its content")
    pus.add_argument("--sync", action="store_true", help="after publishing, move the local branch onto the published commits")
    kept = "where the result of the push is kept (default: inside the clone's git directory)"
    pus.add_argument("--record", help=kept)
    common(pus, record=False)

    syn = sending("sync", "move the local branch onto the commits a push published from it; keeps a backup ref")
    syn.add_argument("--branch", required=True)
    syn.add_argument("--repo-dir", default=".", help="local clone (default: the current directory)")
    syn.add_argument("--record", help=kept)
    common(syn, record=False)
    return parser


def _record_path(args: argparse.Namespace, source: Optional[str]) -> Optional[Path]:
    if args.record:
        return Path(args.record)
    return Path(source + ".posted.json") if source else None


def run(args: argparse.Namespace, rules: Rules) -> dict[str, Any]:
    if args.command == "check":
        return check_files(rules, args.files)
    pub = Publisher(rules, dry_run=args.dry_run)
    if args.command == "comment":
        return post_comment(pub, args.agent, args.number, _read_text(args.file), _record_path(args, args.file), args.resend)
    began = Path(args.start) if getattr(args, "start", None) else None
    if args.command == "replies":
        return post_replies(pub, args.agent, args.pr, _read_json(args.file), _record_path(args, args.file), args.resend, began)
    if args.command == "review":
        return submit_review(pub, args.agent, args.pr, _read_json(args.file), _record_path(args, args.file), args.resend, began)
    if args.command == "review-start":
        return start_review(pub, args.agent, args.pr, Path(args.file))
    if args.command == "merge":
        return merge(pub, args.agent, args.pr, _read_text(args.file), args.sha, began)
    if args.command == "call":
        body = _read_json(args.input) if args.input else None
        return call(pub, args.agent, args.method, args.path, body, _record_path(args, args.input), args.resend)
    if args.command == "sync":
        return sync(pub, args.agent, args.repo_dir, args.branch, _record_path(args, None))
    return push(pub, args.agent, args.repo_dir, args.branch, args.allow_binary, args.sync, _record_path(args, None))


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command != "check":
            # Before the rules are read: a run that may not act as this bot looks nothing up.
            app.allow(args.agent)
        print(json.dumps(run(args, Rules.load()), indent=2, ensure_ascii=False))
    except Blocked as stop:
        for finding in stop.findings:
            print(f"  {finding.shown()}", file=sys.stderr)
        print(f"blocked: {stop}", file=sys.stderr)
        return EXIT_BLOCKED
    except Misformed as stop:
        for target, shown in stop.findings:
            print(f"  {target} | {shown}", file=sys.stderr)
        print(f"blocked: {stop}", file=sys.stderr)
        return EXIT_BLOCKED
    except Held as stop:
        for reason in stop.reasons:
            print(f"  {reason}", file=sys.stderr)
        print(f"blocked: {stop}", file=sys.stderr)
        return EXIT_BLOCKED
    except (PublishError, app.AppError) as stop:
        print(f"error: {stop}", file=sys.stderr)
        return EXIT_STOPPED
    except fmt.Undecided:
        # Which version a text was written in is never picked for it: what it says would depend on the pick.
        print("error: a text follows more than one version of its format; the run stopped", file=sys.stderr)
        return EXIT_STOPPED
    except Exception as stop:  # noqa: BLE001 - a traceback could carry text that was being checked
        print(f"error: unexpected failure ({type(stop).__name__})", file=sys.stderr)
        return EXIT_STOPPED
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
