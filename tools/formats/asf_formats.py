#!/usr/bin/env python3
"""Check that a text follows the format defined for its kind.

  check   Check one text against the definition of its kind.
  cases   Run the example cases that ship with the definitions.

The definitions live in formats/v<N>/: common.json holds what every kind
shares, and one file per kind holds its sections, line templates, allowed
values and conditions. The cases in formats/v<N>/cases/ say, text by text,
which conditions must come out. A definition that changes without its cases
fails the tests.

A condition belongs to one of two layers. Body conditions need nothing but
the text. Facts conditions compare the text with values the caller looked
up, such as the head of the pull request or the ids under review. When the
body layer finds anything, the facts are not compared. A fact that is
missing or has the wrong shape is itself a finding; it is never guessed
from the text.

A finding names a place and a condition. It never repeats the text. The
checker reads a text and judges it; it does not rewrite it.

Only the Python standard library is used.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import re
import sys
from pathlib import Path
from typing import Any, Callable, Iterable, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_FORMATS = REPO_ROOT / "formats" / "v1"

EXIT_OK, EXIT_BLOCKED, EXIT_USAGE, EXIT_STOPPED = 0, 1, 2, 3
LAYERS = ("body", "facts")
SIDES = ("LEFT", "RIGHT")
# The condition a field raises when it is absent or malformed. Any other field raises unexpected_line.
FIELD_CONDITIONS = {
    "id": "missing_id",
    "commit": "missing_commit",
    "issue": "missing_issue",
    "evidence": "missing_evidence",
    "blocking": "missing_blocking",
}


class FormatError(Exception):
    """The definitions cannot be used. Nothing was checked."""


@dataclasses.dataclass(frozen=True)
class Finding:
    place: str
    condition: str

    def shown(self) -> str:
        return f"{self.place} | {self.condition}"


# --- Reading a text ----------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Line:
    number: int
    text: str
    inert: bool  # inside a code fence or a quote: never a heading, an item or a footer

    @property
    def blank(self) -> bool:
        return not self.text.strip()

    @property
    def place(self) -> str:
        return f"line {self.number}"


_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)\Z")
_QUOTE = re.compile(r" {0,3}>")
_FOOTER_LIKE = re.compile(r"\s*<sub>.*</sub>\s*\Z")
# Written as a list item or a task box, whatever the marker, the indent or the blanks after it.
# A bracket that goes on as a link, as in [X](address), opens a paragraph and is no task box.
_LISTED = re.compile(r"\s*(?:(?:[-*+\u2022]|[0-9]+[.)])(?:\s|\[)|\[[ xX]?\](?!\())")


def listed(line: Line) -> bool:
    return not line.inert and _LISTED.match(line.text + " ") is not None


def fenced(body: str) -> list[bool]:
    """For each line of the text, split at its newlines: whether it opens, closes or stands inside a code fence."""
    out: list[bool] = []
    fence: Optional[str] = None
    for raw in body.split("\n"):
        found = _FENCE.match(raw.rstrip())
        if fence is None:
            opens = found is not None and not (found.group(1)[0] == "`" and "`" in found.group(2))
            if opens and found is not None:
                fence = found.group(1)
            out.append(opens)
        else:
            out.append(True)
            if found and found.group(1)[0] == fence[0] and len(found.group(1)) >= len(fence) and not found.group(2).strip():
                fence = None
    return out


def read_lines(body: str) -> list[Line]:
    """Split a text into lines and mark the ones inside code fences and quotes."""
    text = body.replace("\r\n", "\n")
    if text.endswith("\n"):
        text = text[:-1]
    lines: list[Line] = []
    for number, (raw, inside) in enumerate(zip(text.split("\n"), fenced(text)), 1):
        line = raw.rstrip()
        lines.append(Line(number, line, inside or bool(_QUOTE.match(line))))
    return lines


_FIELD = re.compile(r"\{([a-z_]+)\}")


class Template:
    """A line template such as "- {id} | {result} | {evidence}"."""

    def __init__(self, text: str) -> None:
        self.parts: list[tuple[str, str]] = []
        at = 0
        for found in _FIELD.finditer(text):
            if found.start() > at:
                self.parts.append(("literal", text[at : found.start()]))
            self.parts.append(("field", found.group(1)))
            at = found.end()
        if at < len(text):
            self.parts.append(("literal", text[at:]))
        self.fields = [value for what, value in self.parts if what == "field"]
        self.lead = self.parts[0][1] if self.parts and self.parts[0][0] == "literal" else ""

    def starts(self, line: str) -> bool:
        return (line + " ").startswith(self.lead)

    def cut_short(self, line: str) -> bool:
        """The line is the first word or words of the leading text and nothing more."""
        return bool(line) and self.lead.startswith(line + " ") and not self.starts(line)

    def read(self, line: str) -> Optional[list[tuple[str, Optional[str]]]]:
        """The fields in order with their raw values.

        A field the line ends before has no value. A line that does not
        begin with the template's leading text gives None. One blank is
        added to the line first, so a separator at the very end still
        closes its field.
        """
        text = line + " "
        at = 0
        values: list[tuple[str, Optional[str]]] = []
        ended = False
        for index, (what, value) in enumerate(self.parts):
            if what == "literal":
                if index == 0:
                    if not text.startswith(value):
                        return None
                    at = len(value)
                continue
            if ended:
                values.append((value, None))
                continue
            closing = self.parts[index + 1][1] if index + 1 < len(self.parts) else None
            end = text.find(closing, at) if closing is not None else -1
            if end < 0:
                values.append((value, text[at:]))
                ended = True
            else:
                values.append((value, text[at:end]))
                at = end + len(closing or "")
        return values


# --- Definitions -------------------------------------------------------------


def _pattern(common: dict[str, Any], template: str, loose: Iterable[str] = ()) -> "re.Pattern[str]":
    """Compile a template of common.json. A name that repeats must repeat its value."""
    seen: set[str] = set()
    out = ""
    at = 0
    for found in _FIELD.finditer(template):
        out += re.escape(template[at : found.start()])
        name = found.group(1)
        if name in seen:
            out += f"(?P={name})"
        elif name in loose:
            out += f"(?P<{name}>[^`\\n]*[^`\\s][^`\\n]*)"
        elif name == "repo":
            out += re.escape(common["repo"])
        elif isinstance(common.get(name), str):
            out += f"(?P<{name}>{common[name]})"
        else:
            raise FormatError(f"the common definition does not say what {{{name}}} is")
        seen.add(name)
        at = found.end()
    try:
        return re.compile(out + re.escape(template[at:]) + r"\Z")
    except re.error:
        raise FormatError("a pattern of the common definition does not compile") from None


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        raise FormatError(f"{path.name} could not be read") from None
    except ValueError:
        raise FormatError(f"{path.name} is not JSON") from None


# A key that names the value of a list which carries a meaning of its own.
_MEANINGS: dict[str, dict[str, str]] = {
    "pr_checklist": {"transferable_policy": "policy"},
    "review": {"transfer_result": "result", "satisfied_result": "result"},
    "inline": {"required_blocking": "blocking"},
    "reviewer_reply": {"transfer_resolution": "resolution", "settled_resolution": "resolution"},
}


class Formats:
    """The definitions of one version, checked against each other when they are loaded."""

    def __init__(self, root: Path, common: dict[str, Any], kinds: dict[str, dict[str, Any]]) -> None:
        self.root = root
        self.common = common
        self.kinds = kinds
        self._id = re.compile(common["id"] + r"\Z")
        self._sha = re.compile(common["sha"] + r"\Z")
        self._commit = _pattern(common, common["commit"])
        self._issue = _pattern(common, common["issue"])
        self._heading = _pattern({**common, "title": r".*\S"}, common["heading"])
        self._footers = [
            _pattern(common, common["footer"], loose=("model", "effort")),
            _pattern(common, common["delegated_footer"], loose=("author", "model", "effort")),
        ]
        self._fact_types = {name: kind for kind, names in common["fact_types"].items() for name in names}

    @classmethod
    def load(cls, root: Path = DEFAULT_FORMATS) -> "Formats":
        root = Path(root)
        named = re.fullmatch(r"v([1-9][0-9]*)", root.name)
        if named is None:
            raise FormatError("the folder of the definitions must be named after their version, such as v1")
        version = int(named.group(1))
        common = _read_json(root / "common.json")
        need = ("id", "sha", "commit", "issue", "footer", "delegated_footer", "repo", "number", "short", "heading")
        if not isinstance(common, dict) or type(common.get("version")) is not int or common["version"] != version:
            raise FormatError("common.json is not of the version its folder names")
        if not all(isinstance(common.get(name), str) for name in need):
            raise FormatError("common.json lacks a pattern or template")
        if not isinstance(common.get("conditions"), dict) or not isinstance(common.get("fact_types"), dict):
            raise FormatError("common.json lacks its conditions or fact types")
        for kind in common["fact_types"]:
            if kind not in _FACT_SHAPES:
                raise FormatError("common.json names a fact type the checker does not know")
        cls._conditions_ok(common["conditions"], common["fact_types"])
        kinds: dict[str, dict[str, Any]] = {}
        for path in sorted(root.glob("*.json")):
            if path.name == "common.json":
                continue
            spec = _read_json(path)
            if not isinstance(spec, dict) or type(spec.get("version")) is not int or spec["version"] != version or spec.get("kind") != path.stem:
                raise FormatError(f"{path.name} does not carry its own name and the version of its folder")
            if path.stem not in _CHECKERS:
                raise FormatError(f"the checker does not know the kind {path.stem}")
            shared = spec.get("shared_conditions")
            if not isinstance(shared, list) or not all(name in common["conditions"] for name in shared):
                raise FormatError(f"{path.name} refers to a condition that common.json does not define")
            if not isinstance(spec.get("conditions"), dict) or not isinstance(spec.get("footer"), bool):
                raise FormatError(f"{path.name} lacks its conditions or its footer setting")
            cls._conditions_ok(spec["conditions"], common["fact_types"])
            cls._meanings_ok(path.name, spec, _MEANINGS.get(path.stem, {}))
            cls._block_ok(path.name, spec)
            kinds[path.stem] = spec
        if not kinds:
            raise FormatError("there is no definition to check against")
        if "review" in kinds and "pr_checklist" not in kinds:
            raise FormatError("review.json reads the policies that pr_checklist.json defines")
        return cls(root, common, kinds)

    @staticmethod
    def _meanings_ok(name: str, spec: dict[str, Any], meanings: dict[str, str]) -> None:
        """A named value stands exactly once in its list, and two names never share a value."""
        named: list[tuple[str, Any]] = []
        for key, values in meanings.items():
            if not isinstance(spec.get(values), list) or spec[values].count(spec.get(key)) != 1:
                raise FormatError(f"{name} must name with {key} one value that stands once in {values}")
            named.append((values, spec[key]))
        if len(set(named)) != len(named):
            raise FormatError(f"{name} gives one value two meanings")

    @staticmethod
    def _block_ok(name: str, spec: dict[str, Any]) -> None:
        block = spec.get("proposal_block")
        if block is None:
            return
        # A count of one, as a whole number: true and 1.0 compare equal to 1 and are not that.
        fine = isinstance(block, dict) and type(block.get("max_count")) is int and block["max_count"] == 1
        fine = fine and isinstance(block.get("require_content"), bool) and isinstance(block.get("info_pattern"), str)
        try:
            fine = fine and bool(re.compile(block["info_pattern"]))
        except (re.error, KeyError, TypeError):
            fine = False
        if not fine or not isinstance(spec.get("lines"), list) or not spec["lines"]:
            raise FormatError(f"{name} describes a code block the checker cannot read")

    @staticmethod
    def _conditions_ok(conditions: dict[str, Any], fact_types: dict[str, Any]) -> None:
        known = {name for names in fact_types.values() for name in names}
        for spec in conditions.values():
            if not isinstance(spec, dict) or spec.get("layer") not in LAYERS:
                raise FormatError("a condition does not say which layer it belongs to")
            if spec["layer"] == "facts":
                needs = spec.get("needs")
                if not isinstance(needs, list) or not all(name in known for name in needs):
                    raise FormatError("a condition needs a fact that has no type")

    def conditions(self, kind: str) -> dict[str, dict[str, Any]]:
        spec = self._spec(kind)
        merged = {name: self.common["conditions"][name] for name in spec["shared_conditions"]}
        merged.update(spec["conditions"])
        return merged

    def _spec(self, kind: str) -> dict[str, Any]:
        if kind not in self.kinds:
            raise FormatError("there is no definition of this kind")
        return self.kinds[kind]

    # Values

    def is_id(self, value: str) -> bool:
        return bool(self._id.match(value))

    def commit_sha(self, value: str) -> Optional[str]:
        """The full hash of a commit link whose label is the first seven characters of it."""
        found = self._commit.match(value)
        if found is None or not found.group("sha").startswith(found.group("short")):
            return None
        return found.group("sha")

    def issue_number(self, value: str) -> Optional[int]:
        found = self._issue.match(value)
        return int(found.group("number")) if found else None

    def heading(self, line: Line) -> Optional[tuple[int, str]]:
        if line.inert:
            return None
        found = self._heading.match(line.text)
        return (int(found.group("number")), found.group("title")) if found else None

    def judge(self, spec: dict[str, Any], name: str, value: Optional[str]) -> Optional[str]:
        """The condition a field raises, or None when the field is fine."""
        condition = FIELD_CONDITIONS.get(name, "unexpected_line")
        if value is None:
            return condition
        text = value.strip()
        if name == "mark":
            fine = value in spec["mark"]
        elif name == "verdict":
            fine = text in spec["events"]
        elif isinstance(spec.get(name), list):
            fine = text in spec[name]
        elif name == "id":
            fine = self.is_id(text)
        elif name == "commit":
            fine = self.commit_sha(text) is not None
        elif name == "issue":
            fine = self.issue_number(text) is not None
        elif name in ("text", "evidence"):
            fine = bool(text)
        else:
            raise FormatError(f"a template uses the field {name}, which the checker does not know")
        return None if fine else condition

    def read(self, spec: dict[str, Any], template: Template, line: Line) -> tuple[dict[str, str], Optional[str]]:
        """Read a line by a template: the fields that hold, and the first condition raised."""
        values = template.read(line.text)
        if values is None:
            return {}, "unexpected_line"
        good: dict[str, str] = {}
        for name, value in values:
            condition = self.judge(spec, name, value)
            if condition is not None:
                return good, condition
            good[name] = value if name == "mark" else (value or "").strip()
        return good, None

    # Footer

    def take_footer(self, spec: dict[str, Any], lines: list[Line]) -> tuple[list[Line], list[Finding]]:
        """Judge the footer and hand back the text without it."""
        found = [line for line in lines if not line.inert and _FOOTER_LIKE.match(line.text)]
        rest = [line for line in lines if line not in found]
        while rest and rest[-1].blank:
            rest.pop()
        if not spec["footer"]:
            return rest, [Finding(line.place, "invalid_footer") for line in found]
        last = next((line for line in reversed(lines) if not line.blank), None)
        fine = len(found) == 1 and found[0] is last and any(one.match(found[0].text.strip()) for one in self._footers)
        return rest, [] if fine else [Finding(found[-1].place if found else "body", "invalid_footer")]

    # Checking

    def read_body(self, kind: str, body: str) -> tuple[list[Finding], dict[str, Any]]:
        """The body layer alone: its findings, and the fields it read.

        The fields can be relied on only when nothing was found.
        """
        spec = self._spec(kind)
        if not isinstance(body, str):
            raise FormatError("the text to check must be a string")
        lines, findings = self.take_footer(spec, read_lines(body))
        found, parsed = _CHECKERS[kind][0](self, spec, lines)
        return self._reported(kind, findings + found), parsed

    def without_marks(self, body: str) -> str:
        """A pull request body with the marks of its review items left out.

        Two bodies that differ only in which items are checked give the same
        text. A line that is not read as an item stays as it is, so any other
        change shows.
        """
        spec = self._spec("pr_checklist")
        if not isinstance(body, str):
            raise FormatError("the text to read must be a string")
        title = spec["sections"][0][0]
        row = Template(spec["row"])
        lines = read_lines(body)
        kept = {line.number: line.text for line in lines}
        for _, found, _, content in _sections(self, lines):
            if found != title:
                continue
            for line in content:
                if line.inert or not row.starts(line.text):
                    continue
                fields, condition = self.read(spec, row, line)
                if condition is None:
                    kept[line.number] = row.lead + line.text[len(row.lead) + len(fields["mark"]) :]
        return "\n".join(kept[line.number] for line in lines)

    def check(self, kind: str, body: str, facts: Optional[dict[str, Any]] = None, body_only: bool = False) -> list[Finding]:
        """The findings of a text, body layer first. An empty list means the text passes."""
        findings, parsed = self.read_body(kind, body)
        if not findings and not body_only:
            if not isinstance(facts, dict):
                raise FormatError("the facts must be given as an object, or the check must be asked for the body only")
            findings = findings + _CHECKERS[kind][1](self, self._spec(kind), parsed, Facts(self, facts))
        return self._reported(kind, findings)

    def _reported(self, kind: str, findings: list[Finding]) -> list[Finding]:
        allowed = self.conditions(kind)
        unique: list[Finding] = []
        for finding in findings:
            if finding.condition not in allowed:
                raise FormatError(f"the checker raised {finding.condition}, which the definition of {kind} does not list")
            if finding not in unique:
                unique.append(finding)
        return unique


# --- Facts -------------------------------------------------------------------


def _is_number(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _is_location(value: Any) -> bool:
    return (
        isinstance(value, list)
        and len(value) == 3
        and isinstance(value[0], str)
        and bool(value[0])
        and _is_number(value[1])
        and value[2] in SIDES
    )


def _all(test: Callable[[Any], bool]) -> Callable[[Any], bool]:
    return lambda value: isinstance(value, list) and all(test(one) for one in value)


_FACT_SHAPES: dict[str, Callable[["Formats", Any], bool]] = {
    "sha": lambda formats, value: isinstance(value, str) and bool(formats._sha.match(value)),
    "sha[]": lambda formats, value: _all(lambda one: isinstance(one, str) and bool(formats._sha.match(one)))(value),
    "id[]": lambda formats, value: _all(lambda one: isinstance(one, str) and formats.is_id(one))(value),
    "number": lambda formats, value: _is_number(value),
    "number|null": lambda formats, value: value is None or _is_number(value),
    "number[]": lambda formats, value: _all(_is_number)(value),
    "string": lambda formats, value: isinstance(value, str) and bool(value.strip()),
    "boolean": lambda formats, value: isinstance(value, bool),
    "map<id,policy>": lambda formats, value: isinstance(value, dict)
    and all(isinstance(key, str) and formats.is_id(key) for key in value)
    and all(one in formats.kinds["pr_checklist"]["policy"] for one in value.values()),
    "[path,number,side]": lambda formats, value: _is_location(value),
    "[path,number,side][]": lambda formats, value: _all(_is_location)(value),
}


class Facts:
    """The values the caller looked up. A value that is absent or misshapen is not used."""

    def __init__(self, formats: Formats, values: dict[str, Any]) -> None:
        self._formats = formats
        self._values = values

    def need(self, *names: str) -> Optional[tuple[Any, ...]]:
        """All the named values, or None when any of them cannot be relied on."""
        out = []
        for name in names:
            shape = self._formats._fact_types.get(name)
            if shape is None:
                raise FormatError(f"the fact {name} has no type in the common definition")
            if name not in self._values or not _FACT_SHAPES[shape](self._formats, self._values[name]):
                return None
            out.append(self._values[name])
        return tuple(out)


MISSING = Finding("facts", "facts_missing")


def _fact(condition: str) -> Finding:
    return Finding("facts", condition)


def _thread(facts: Facts) -> list[Finding]:
    got = facts.need("pr", "thread_pr", "reply_to", "root_id", "actor", "role_actor")
    if got is None:
        return [MISSING]
    pr, thread_pr, reply_to, root_id, actor, role_actor = got
    return [] if (pr, reply_to, actor) == (thread_pr, root_id, role_actor) else [_fact("wrong_thread")]


def _issue_known(facts: Facts, number: int) -> list[Finding]:
    got = facts.need("issues")
    if got is None:
        return [MISSING]
    return [] if number in got[0] else [_fact("unknown_issue")]


# --- Sections ----------------------------------------------------------------


def _sections(formats: Formats, lines: list[Line]) -> list[tuple[int, str, Line, list[Line]]]:
    """Every numbered heading with the lines up to the next one."""
    out: list[tuple[int, str, Line, list[Line]]] = []
    for line in lines:
        head = formats.heading(line)
        if head is not None:
            out.append((head[0], head[1], line, []))
        elif out:
            out[-1][3].append(line)
    return out


def _content(lines: list[Line]) -> list[Line]:
    return [line for line in lines if not line.blank]


# --- pr_checklist ------------------------------------------------------------


def _body_pr_checklist(formats: Formats, spec: dict[str, Any], lines: list[Line]) -> tuple[list[Finding], dict[str, Any]]:
    title = spec["sections"][0][0]
    found = [section for section in _sections(formats, lines) if section[1] == title]
    if not found:
        return [Finding("body", "missing_section")], {}
    if len(found) > 1:
        return [Finding(found[1][2].place, "duplicate_section")], {}
    row = Template(spec["row"])
    findings: list[Finding] = []
    marks: dict[str, str] = {}
    policies: dict[str, str] = {}
    started = closed = False
    for line in found[0][3]:
        item = not line.inert and row.starts(line.text)
        if not started:
            if not item:
                # Guidance before the first item is a paragraph. A line written as an item,
                # yet not the way the definition writes one, must not pass as guidance.
                if listed(line):
                    findings.append(Finding(line.place, "unexpected_line"))
                continue
            started = True
        if line.blank:
            closed = True
            continue
        if closed or not item:
            findings.append(Finding(line.place, "unexpected_line"))
            continue
        fields, condition = formats.read(spec, row, line)
        if condition is not None:
            findings.append(Finding(line.place, condition))
        elif fields["id"] in marks:
            findings.append(Finding(line.place, "duplicate_id"))
        else:
            marks[fields["id"]] = fields["mark"]
            policies[fields["id"]] = fields["policy"]
    if not started:
        findings.append(Finding(found[0][2].place, "unexpected_line"))
    return findings, {"marks": marks, "policies": policies}


def _facts_pr_checklist(formats: Formats, spec: dict[str, Any], parsed: dict[str, Any], facts: Facts) -> list[Finding]:
    findings: list[Finding] = []
    marks: dict[str, str] = parsed["marks"]
    checked = facts.need("checked_ids")
    if checked is None:
        findings.append(MISSING)
    elif {name for name, mark in marks.items() if mark.strip()} != set(checked[0]):
        findings.append(_fact("invalid_mark"))
    retired = facts.need("retired_ids")
    if retired is None:
        findings.append(MISSING)
    elif set(marks) & set(retired[0]):
        findings.append(_fact("reused_id"))
    return findings


# --- review ------------------------------------------------------------------


def _body_review(formats: Formats, spec: dict[str, Any], lines: list[Line]) -> tuple[list[Finding], dict[str, Any]]:
    titles = [title for title, _ in spec["sections"]]
    sections = _sections(formats, lines)
    found = [section[1] for section in sections]
    findings = [Finding("body", "missing_section") for title, required in spec["sections"] if required and title not in found]
    findings += [
        Finding(section[2].place, "duplicate_section")
        for index, section in enumerate(sections)
        if section[1] in titles and section[1] in found[:index]
    ]
    if findings:
        return findings, {}
    before = [line for line in lines if not line.blank and line.number < sections[0][2].number]
    findings += [Finding(line.place, "unexpected_line") for line in before]
    findings += [Finding(section[2].place, "unexpected_line") for section in sections if section[1] not in titles]
    known = [section for section in sections if section[1] in titles]
    wanted = list(enumerate(titles, 1))
    stands = [(number, title) for number, title, _, _ in known]
    if stands != wanted:
        # The place is the first heading that is not the one expected there.
        at = next((index for index, pair in enumerate(stands) if [pair] != wanted[index : index + 1]), len(stands) - 1)
        findings.append(Finding(known[at][2].place, "section_order"))
    if findings:
        return findings, {}

    parsed: dict[str, Any] = {"results": {}, "transfers": {}}
    readers = {
        "decision": _read_decision,
        "row": _read_rows,
        "paragraph": _read_paragraph,
        "transfer_or_paragraph": _read_transfers,
    }
    for (_, _, head, content), what in zip(known, spec["content"]):
        if what not in readers:
            raise FormatError(f"the definition asks for the content {what}, which the checker does not know")
        if not _content(content):
            findings.append(Finding(head.place, "unexpected_line"))
            continue
        findings += readers[what](formats, spec, content, parsed)
    moved = {name for name, result in parsed["results"].items() if result == spec["transfer_result"]}
    if not findings and moved != set(parsed["transfers"]):
        findings.append(Finding("body", "transfer_mismatch"))
    return findings, parsed


def _read_decision(formats: Formats, spec: dict[str, Any], content: list[Line], parsed: dict[str, Any]) -> list[Finding]:
    template = Template(spec["decision"])
    lines = _content(content)
    # The decision is the line that reads as one. With none, the first line is judged.
    chosen = next((line for line in lines if not line.inert and formats.read(spec, template, line)[1] is None), lines[0])
    findings = [Finding(line.place, "unexpected_line") for line in lines if line is not chosen]
    fields, condition = formats.read(spec, template, chosen)
    if condition is not None:
        return [Finding(chosen.place, condition)] + findings
    parsed["verdict"] = fields["verdict"]
    parsed["head"] = formats.commit_sha(fields["commit"])
    return findings


def _read_rows(formats: Formats, spec: dict[str, Any], content: list[Line], parsed: dict[str, Any]) -> list[Finding]:
    row = Template(spec["row"])
    findings: list[Finding] = []
    for line in _content(content):
        if line.inert or not row.starts(line.text):
            findings.append(Finding(line.place, "unexpected_line"))
            continue
        fields, condition = formats.read(spec, row, line)
        if condition is not None:
            findings.append(Finding(line.place, condition))
        elif fields["id"] in parsed["results"]:
            findings.append(Finding(line.place, "duplicate_id"))
        else:
            parsed["results"][fields["id"]] = fields["result"]
    return findings


def _read_paragraph(formats: Formats, spec: dict[str, Any], content: list[Line], parsed: dict[str, Any]) -> list[Finding]:
    return []


def _read_transfers(formats: Formats, spec: dict[str, Any], content: list[Line], parsed: dict[str, Any]) -> list[Finding]:
    row = Template(spec["transfer"])
    findings: list[Finding] = []
    for line in _content(content):
        if line.inert or not row.starts(line.text):
            # A paragraph about other follow-up work may stand here. A list line may not:
            # one that is not written as a transfer would hide a transfer from the comparison.
            if listed(line):
                findings.append(Finding(line.place, "unexpected_line"))
            continue
        named = (dict(row.read(line.text) or []).get("id") or "").strip()
        fields, condition = formats.read(spec, row, line)
        if formats.is_id(named):
            if named in parsed["transfers"]:
                condition = "duplicate_id"
            parsed["transfers"].setdefault(named, None)
        if condition is not None:
            findings.append(Finding(line.place, condition))
        else:
            parsed["transfers"][fields["id"]] = formats.issue_number(fields["issue"])
    return findings


def _facts_review(formats: Formats, spec: dict[str, Any], parsed: dict[str, Any], facts: Facts) -> list[Finding]:
    findings: list[Finding] = []
    results: dict[str, str] = parsed["results"]
    moved = spec["transfer_result"]
    policies = facts.need("policies")
    if policies is None:
        findings.append(MISSING)
    else:
        if set(results) != set(policies[0]):
            findings.append(_fact("id_set_mismatch"))
        allowed = formats.kinds["pr_checklist"]["transferable_policy"]
        if any(result == moved and policies[0].get(name, allowed) != allowed for name, result in results.items()):
            findings.append(_fact("invalid_transfer"))
    event = facts.need("event")
    if event is None:
        findings.append(MISSING)
    elif spec["events"][parsed["verdict"]] != event[0]:
        findings.append(_fact("event_mismatch"))
    heads = facts.need("commit_id", "reviewed_head", "head")
    if heads is None:
        findings.append(MISSING)
    elif {parsed["head"], *heads} != {parsed["head"]}:
        findings.append(_fact("stale_head"))
    if spec["events"][parsed["verdict"]] == "APPROVE":
        blocking = facts.need("blocking")
        open_results = [result for result in results.values() if result not in (spec["satisfied_result"], moved)]
        if blocking is None:
            findings.append(MISSING)
        if open_results or (blocking is not None and blocking[0]):
            findings.append(_fact("approval_blocked"))
    for number in parsed["transfers"].values():
        findings += _issue_known(facts, number)
    return findings


# --- inline ------------------------------------------------------------------


def _read_fixed(
    formats: Formats, spec: dict[str, Any], lines: list[Line], templates: Sequence[str], after: Optional[Line]
) -> tuple[list[Finding], dict[str, str]]:
    """Lines that must come once each, in order, with nothing else among them.

    A line belongs to the template whose leading text it begins with. A
    template is missing only when no line belongs to it, so a line that is
    there but out of place is not also reported as missing. A line that
    belongs nowhere, repeats, or comes out of order is unexpected.
    """
    findings: list[Finding] = []
    values: dict[str, str] = {}
    known = [Template(text) for text in templates]
    present: set[int] = set()
    last = -1
    for line in lines:
        index = None if line.inert else next((at for at, one in enumerate(known) if one.starts(line.text)), None)
        if index is not None:
            present.add(index)
        if index is None or index <= last:
            findings.append(Finding(line.place, "unexpected_line"))
            continue
        last = index
        fields, condition = formats.read(spec, known[index], line)
        if condition is not None:
            findings.append(Finding(line.place, condition))
        values.update(fields)
    where = after.place if after is not None else "body"
    for index, template in enumerate(known):
        if index not in present:
            findings.append(Finding(where, FIELD_CONDITIONS.get(template.fields[-1], "unexpected_line")))
    return findings, values


def _without_first(content: list[Line], templates: Sequence[str]) -> bool:
    """The text opens with one of the fixed lines, so its first line was left out."""
    return not content[0].inert and any(Template(text).starts(content[0].text) for text in templates)


def _take_block(spec: dict[str, Any], lines: list[Line]) -> tuple[list[Line], list[Finding]]:
    """Take out the code block that may stand on the line right after the last fixed line.

    Only a block that opens there and closes is taken. It is fine when its
    opening names a language and it holds more than blanks. Any other
    fenced line stays in the text, where the fixed lines refuse it.
    """
    block = spec.get("proposal_block")
    if block is None:
        return lines, []
    last = Template(spec["lines"][-1])
    at = next((index for index, line in enumerate(lines) if not line.inert and last.starts(line.text)), None)
    opening = _FENCE.match(lines[at + 1].text) if at is not None and at + 1 < len(lines) and lines[at + 1].inert else None
    if at is None or opening is None:
        return lines, []
    fence = opening.group(1)
    end = None
    for index in range(at + 2, len(lines)):
        closing = _FENCE.match(lines[index].text)
        if closing and closing.group(1)[0] == fence[0] and len(closing.group(1)) >= len(fence) and not closing.group(2).strip():
            end = index
            break
    if end is None:
        return lines, []
    named = re.fullmatch(block["info_pattern"], opening.group(2).strip()) is not None
    filled = any(not line.blank for line in lines[at + 2 : end]) or not block["require_content"]
    findings = [] if named and filled else [Finding(lines[at + 1].place, "unexpected_line")]
    return lines[: at + 1] + lines[end + 1 :], findings


def _body_inline(formats: Formats, spec: dict[str, Any], lines: list[Line]) -> tuple[list[Finding], dict[str, Any]]:
    lines, block = _take_block(spec, lines)
    content = _content(lines)
    if not content:
        return [Finding("body", "unexpected_line")], {}
    if _without_first(content, spec["lines"]):
        return [Finding("body", "unexpected_line")] + _read_fixed(formats, spec, content, spec["lines"], None)[0] + block, {}
    fields, condition = formats.read(spec, Template(spec["first"]), content[0])
    findings = [Finding(content[0].place, condition)] if condition is not None or content[0].inert else []
    more, _ = _read_fixed(formats, spec, content[1:], spec["lines"], content[0])
    return findings + more + block, fields


def _facts_inline(formats: Formats, spec: dict[str, Any], parsed: dict[str, Any], facts: Facts) -> list[Finding]:
    findings: list[Finding] = []
    heads = facts.need("commit_id", "head")
    if heads is None:
        findings.append(MISSING)
    elif heads[0] != heads[1]:
        findings.append(_fact("stale_head"))
    where = facts.need("location", "locations")
    if where is None:
        findings.append(MISSING)
    elif where[0] not in where[1]:
        findings.append(_fact("invalid_location"))
    return findings


# --- author_reply ------------------------------------------------------------


def _body_author_reply(formats: Formats, spec: dict[str, Any], lines: list[Line]) -> tuple[list[Finding], dict[str, Any]]:
    content = _content(lines)
    if not content:
        return [Finding("body", "unexpected_line")], {}
    if _without_first(content, spec["lines"]):
        return [Finding("body", "unexpected_line")] + _read_fixed(formats, spec, content, spec["lines"], None)[0], {}
    first = content[0]
    cases = [Template(text) for text in spec["cases"].values()]
    chosen = None if first.inert else next((one for one in cases if one.starts(first.text)), None)
    short = None if first.inert else next((one for one in cases if one.cut_short(first.text)), None)
    fields: dict[str, str] = {}
    if chosen is not None:
        fields, condition = formats.read(spec, chosen, first)
        findings = [Finding(first.place, condition)] if condition is not None else []
    elif short is not None:
        # The word of a case with nothing after it: what the case asks for is missing.
        findings = [Finding(first.place, FIELD_CONDITIONS.get(short.fields[-1], "unexpected_line"))]
    else:
        findings = [Finding(first.place, "unexpected_line")]
    more, _ = _read_fixed(formats, spec, content[1:], spec["lines"], first)
    return findings + more, fields


def _facts_author_reply(formats: Formats, spec: dict[str, Any], parsed: dict[str, Any], facts: Facts) -> list[Finding]:
    findings = _thread(facts)
    if "commit" in parsed:
        commits = facts.need("commits")
        if commits is None:
            findings.append(MISSING)
        elif formats.commit_sha(parsed["commit"]) not in commits[0]:
            findings.append(_fact("unknown_commit"))
    if "issue" in parsed:
        findings += _issue_known(facts, formats.issue_number(parsed["issue"]) or 0)
    return findings


# --- reviewer_reply ----------------------------------------------------------


def _body_reviewer_reply(formats: Formats, spec: dict[str, Any], lines: list[Line]) -> tuple[list[Finding], dict[str, Any]]:
    content = _content(lines)
    if not content:
        return [Finding("body", "unexpected_line")], {}
    if _without_first(content, [spec["transfer_line"], *spec["lines"]]):
        # Which lines it owes is not known without the first line: a follow-up line is read when there is one.
        follow = Template(spec["transfer_line"])
        carried = [spec["transfer_line"]] if any(not line.inert and follow.starts(line.text) for line in content) else []
        return [Finding("body", "unexpected_line")] + _read_fixed(formats, spec, content, carried + list(spec["lines"]), None)[0], {}
    first = content[0]
    fields, condition = formats.read(spec, Template(spec["first"]), first)
    findings = [Finding(first.place, condition)] if condition is not None or first.inert else []
    agreed = fields.get("resolution") == spec["transfer_resolution"]
    templates = ([spec["transfer_line"]] if agreed else []) + list(spec["lines"])
    more, values = _read_fixed(formats, spec, content[1:], templates, first)
    return findings + more, {**fields, **values}


def _facts_reviewer_reply(formats: Formats, spec: dict[str, Any], parsed: dict[str, Any], facts: Facts) -> list[Finding]:
    findings = _thread(facts)
    heads = facts.need("reviewed_head", "head")
    if heads is None:
        findings.append(MISSING)
    elif {formats.commit_sha(parsed["commit"]), *heads} != {heads[1]}:
        findings.append(_fact("stale_head"))
    if "issue" in parsed:
        number = formats.issue_number(parsed["issue"]) or 0
        proposed = facts.need("proposed_issue")
        if proposed is None:
            findings.append(MISSING)
        elif proposed[0] != number:
            findings.append(_fact("issue_mismatch"))
        findings += _issue_known(facts, number)
    return findings


_CHECKERS: dict[str, tuple[Callable[..., tuple[list[Finding], dict[str, Any]]], Callable[..., list[Finding]]]] = {
    "pr_checklist": (_body_pr_checklist, _facts_pr_checklist),
    "review": (_body_review, _facts_review),
    "inline": (_body_inline, _facts_inline),
    "author_reply": (_body_author_reply, _facts_author_reply),
    "reviewer_reply": (_body_reviewer_reply, _facts_reviewer_reply),
}


# --- Cases -------------------------------------------------------------------


def load_cases(formats: Formats) -> dict[str, list[dict[str, Any]]]:
    """The example cases of every kind. A kind without cases is an error."""
    out: dict[str, list[dict[str, Any]]] = {}
    for kind in formats.kinds:
        cases = _read_json(formats.root / "cases" / f"{kind}.json")
        fine = isinstance(cases, list) and cases and all(
            isinstance(case, dict)
            and set(case) == {"name", "body", "facts", "expected"}
            and isinstance(case["name"], str)
            and isinstance(case["body"], str)
            and isinstance(case["facts"], dict)
            and isinstance(case["expected"], list)
            for case in cases
        )
        if not fine:
            raise FormatError(f"the cases of {kind} do not have the expected form")
        out[kind] = cases
    return out


def run_cases(formats: Formats) -> list[tuple[str, int, list[str], list[str]]]:
    """Every case whose result differs: kind, position, expected and actual conditions."""
    wrong = []
    for kind, cases in load_cases(formats).items():
        for position, case in enumerate(cases, 1):
            got = sorted({finding.condition for finding in formats.check(kind, case["body"], case["facts"])})
            if got != sorted(set(case["expected"])):
                wrong.append((kind, position, sorted(set(case["expected"])), got))
    return wrong


# --- Command line ------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Check that a text follows the format defined for its kind.")
    parser.add_argument("--formats", default=str(DEFAULT_FORMATS), help="folder of the definitions (default: formats/v1)")
    sub = parser.add_subparsers(dest="command", required=True)
    chk = sub.add_parser("check", help="check one text against the definition of its kind")
    chk.add_argument("kind")
    chk.add_argument("file", help="the text as a file")
    how = chk.add_mutually_exclusive_group(required=True)
    how.add_argument("--facts", help="JSON file with the values to compare the text with")
    how.add_argument("--body-only", action="store_true", help="check the text alone and compare no facts")
    sub.add_parser("cases", help="run the example cases that ship with the definitions")
    return parser


def run(args: argparse.Namespace) -> tuple[int, dict[str, Any], list[str]]:
    formats = Formats.load(Path(args.formats))
    if args.command == "cases":
        wrong = run_cases(formats)
        total = sum(len(cases) for cases in load_cases(formats).values())
        lines = [f"{kind} case {position} | expected {expected} | got {got}" for kind, position, expected, got in wrong]
        return (EXIT_BLOCKED if wrong else EXIT_OK), {"cases": total, "differing": len(wrong)}, lines
    try:
        body = Path(args.file).read_text(encoding="utf-8")
    except (OSError, ValueError):
        raise FormatError("the file could not be read as text") from None
    facts = None if args.body_only else _read_json(Path(args.facts))
    findings = formats.check(args.kind, body, facts, body_only=args.body_only)
    report = {"kind": args.kind, "layers": ["body"] if args.body_only else list(LAYERS), "findings": len(findings)}
    return (EXIT_BLOCKED if findings else EXIT_OK), report, [finding.shown() for finding in findings]


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        code, report, lines = run(args)
    except FormatError as stop:
        print(f"error: {stop}", file=sys.stderr)
        return EXIT_STOPPED
    except Exception as stop:  # noqa: BLE001 - a traceback could carry the text that was being checked
        print(f"error: unexpected failure ({type(stop).__name__})", file=sys.stderr)
        return EXIT_STOPPED
    for line in lines:
        print(f"  {line}", file=sys.stderr)
    if code == EXIT_OK:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(f"blocked: {len(lines)} place(s) do not follow the format", file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
