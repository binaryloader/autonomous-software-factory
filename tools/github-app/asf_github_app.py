#!/usr/bin/env python3
"""Give each agent its own GitHub App identity on one repository.

  register  The account owner creates the app from a manifest in the browser.
            The private key goes into the macOS Keychain. The owner then
            installs the app on the repository and the tool confirms it.
  status    Shows what is registered and installed. Prints no secrets.
  api       Reads one REST path under /repos/<repository>/ as the agent's app.

Writing is not a command here. tools/publish/asf_publish.py checks what is
about to be published and then calls api() and push() of this module. push()
replays local commits through the Git Data API. Its requests name no author,
committer or signature, so GitHub fills those in for the app that made them.

Keys and tokens never reach stdout, stderr, argv, the environment or a file.
Only the Python standard library, /usr/bin/security, /usr/bin/openssl and git
are used.

Two agents that run as the same macOS user can read each other's Keychain
items. The separation here labels who wrote what. It is not a security
boundary between the agents.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import ctypes
import errno
import fcntl
import hmac
import html
import http.client
import http.server
import json
import os
import re
import secrets
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Optional, Sequence

API = "https://api.github.com"
API_VERSION = "2022-11-28"
USER_AGENT = "asf-github-app"
OWNER = "binaryloader"
REPO_NAME = "autonomous-software-factory"
REPO = f"{OWNER}/{REPO_NAME}"
REPO_URL = f"https://github.com/{REPO}"
AGENTS = {
    "claude": {
        "name": "binaryloader-asf-claude",
        "description": (
            "Claude agent for Autonomous Software Factory, operated by binaryloader. "
            "Unofficial and independent of Anthropic."
        ),
    },
    "codex": {
        "name": "binaryloader-asf-codex",
        "description": (
            "Codex agent for Autonomous Software Factory, operated by binaryloader. "
            "Unofficial and independent of OpenAI."
        ),
    },
}
# What the agents need: branches and commits, issue comments, reviews and merges.
PERMISSIONS = {
    "contents": "write",
    "issues": "write",
    "metadata": "read",
    "pull_requests": "write",
}
# What one request asks its token for. PERMISSIONS is what the app holds; no
# request asks for all of it.
_ASK_META = {"metadata": "read"}
_ASK_ISSUE_READ = {"issues": "read", "metadata": "read", "pull_requests": "read"}
_ASK_PULL_READ = {"metadata": "read", "pull_requests": "read"}
_ASK_ISSUE = {"issues": "write", "metadata": "read"}
# An issue number can be a pull request, and GitHub then wants the other permission.
_ASK_TALK = {"issues": "write", "metadata": "read", "pull_requests": "write"}
_ASK_PULL = {"metadata": "read", "pull_requests": "write"}
_ASK_BRANCH_READ = {"contents": "read", "metadata": "read"}
_ASK_BRANCH = {"contents": "write", "metadata": "read"}
# The requests api() sends under /repos/<owner>/<name> and what each is asked
# with. A request that no row names is refused before a token is asked for,
# and a refusal by GitHub is never answered with a wider request.
NEEDS: tuple[tuple[str, str, Mapping[str, str]], ...] = (
    ("GET", r"", _ASK_META),
    ("GET", r"/(?:issues|labels|milestones)(?:/.*)?", _ASK_ISSUE_READ),
    ("GET", r"/pulls(?:/.*)?", _ASK_PULL_READ),
    ("GET", r"/(?:git|commits|compare|contents|activity|branches)(?:/.*)?", _ASK_BRANCH_READ),
    ("POST", r"/issues", _ASK_ISSUE),
    ("PATCH", r"/issues/\d+", _ASK_TALK),
    ("POST", r"/issues/\d+/comments", _ASK_TALK),
    ("PATCH", r"/issues/comments/\d+", _ASK_TALK),
    ("DELETE", r"/issues/comments/\d+", _ASK_TALK),
    ("POST", r"/issues/\d+/labels", _ASK_TALK),
    ("PUT", r"/issues/\d+/labels", _ASK_TALK),
    ("DELETE", r"/issues/\d+/labels/[^/]+", _ASK_TALK),
    ("POST", r"/labels", _ASK_TALK),
    ("PATCH", r"/labels/[^/]+", _ASK_TALK),
    ("POST", r"/milestones", _ASK_TALK),
    ("PATCH", r"/milestones/\d+", _ASK_TALK),
    ("POST", r"/pulls", _ASK_PULL),
    ("PATCH", r"/pulls/\d+", _ASK_PULL),
    ("POST", r"/pulls/\d+/reviews", _ASK_PULL),
    ("PUT", r"/pulls/\d+/reviews/\d+", _ASK_PULL),
    ("POST", r"/pulls/\d+/comments", _ASK_PULL),
    ("POST", r"/pulls/\d+/comments/\d+/replies", _ASK_PULL),
    ("PATCH", r"/pulls/comments/\d+", _ASK_PULL),
    ("DELETE", r"/pulls/comments/\d+", _ASK_PULL),
    ("PUT", r"/pulls/\d+/merge", _ASK_BRANCH),
)
_LEVELS = {"read": 1, "write": 2}
# The bots this environment may act as, and the one a run acts as.
ALLOWED_FILE = "allowed.json"
ALLOWED_VERSION = 1
ACTING_ENV = "ASF_BOT"
KEYCHAIN_SERVICE = "asf-github-app"
SECURITY = "/usr/bin/security"
OPENSSL = "/usr/bin/openssl"
# `security -i` splits a command line at 4096 bytes, which would store a
# truncated key. Stay well below that.
SECURITY_LINE_LIMIT = 4000
SECURITY_NOT_FOUND = 44  # exit status of /usr/bin/security when the entry does not exist
SUBPROCESS_TIMEOUT = 20
HTTP_TIMEOUT = 30
REQUEST_TIMEOUT = 5  # seconds the local server waits for the next bytes of a request
REQUEST_TOTAL = 10  # seconds one local request may take from connect to answer
MIN_TIMEOUT = 30
MAX_TIMEOUT = 3300  # the manifest flow must finish within one hour
POLL_SECONDS = 3
JWT_REFRESH_SECONDS = 300

_CODE = re.compile(r"\A[A-Za-z0-9_-]{8,200}\Z")
_SLUG = re.compile(r"\A[a-z0-9][a-z0-9-]{0,99}\Z")
_APP_NAME = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9 -]{0,33}\Z")
_SHA = re.compile(r"\A[0-9a-f]{40}\Z")
_BRANCH = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9._/-]{0,119}\Z")
_API_PATH = re.compile(r"\A[A-Za-z0-9._~/+@:,-]*\Z")
_API_QUERY = re.compile(r"\A[A-Za-z0-9._~%+=&,:@/-]*\Z")
_METHODS = ("GET", "POST", "PATCH", "PUT", "DELETE")
_BLOB_MODES = ("100644", "100755", "120000")
# Paths that hand out or manage credentials. The app has no permission for
# them; refusing them here keeps a mistake from ever printing one.
_FORBIDDEN_PATH_WORDS = ("token", "/secrets", "/keys", "/hooks", "/actions/")

CALLBACK_PAGE = (
    "<!doctype html><meta charset=\"utf-8\"><title>GitHub App</title>"
    "<p>GitHub answered. Check the terminal for the result of the registration.</p>"
    "<script>history.replaceState(null, '', '/')</script>"
)


class AppError(Exception):
    """A failure the caller sees as one line. It never carries a secret."""


class NotAllowed(AppError):
    """This environment may not act as the bot that was named. Nothing was read or sent."""


class ApiError(AppError):
    """GitHub answered with an error status."""

    def __init__(self, status: int, shown: str, message: str, explain: bool) -> None:
        text = f"GitHub answered HTTP {status} for {shown}"
        if explain and message:
            text = f"{text}: {message}"
        super().__init__(text)
        self.status = status
        self.message = message


class RequestTimeout(AppError):
    """GitHub did not answer within the time the call was given."""


class CommandTimeout(AppError):
    """A local command did not finish in time, so what it did is not known."""


# --- HTTP -------------------------------------------------------------------


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects. Following one would send the Authorization header on."""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _open(req: urllib.request.Request, timeout: float) -> Any:
    return _OPENER.open(req, timeout=timeout)


def _timed_out(err: BaseException) -> bool:
    """Whether a failed request ran out of time. urllib wraps a connect timeout in URLError."""
    kinds = (socket.timeout, TimeoutError)
    return isinstance(err, kinds) or isinstance(getattr(err, "reason", None), kinds)


def _github_message(err: urllib.error.HTTPError, bearer: Optional[str]) -> str:
    """GitHub's own explanation of an error, on one line. Empty when unusable.

    An answer that repeats the credential of the request is dropped whole.
    """
    try:
        raw = err.read(65536).decode("utf-8", "replace")
        data = json.loads(raw)
    except Exception:  # noqa: BLE001 - an unreadable error body is not an error
        return ""
    if not isinstance(data, dict) or (bearer and bearer in raw):
        return ""
    parts = []
    if isinstance(data.get("message"), str):
        parts.append(data["message"][:300])
    if data.get("errors") is not None:
        parts.append(json.dumps(data["errors"], ensure_ascii=False)[:600])
    text = "".join(char if char.isprintable() else " " for char in "; ".join(parts))
    return "" if bearer and bearer in text else text


def github_call(
    method: str,
    path: str,
    bearer: Optional[str] = None,
    body: Any = None,
    label: Optional[str] = None,
    explain: bool = False,
    opener: Optional[Callable[..., Any]] = None,
    timeout: float = HTTP_TIMEOUT,
    data: Optional[bytes] = None,
) -> Any:
    """One request to api.github.com. Errors come back as one safe line.

    `label` replaces the path in messages when the path itself is sensitive.
    `explain` adds GitHub's error text; use it only for calls whose payload the
    caller wrote. `data` is a JSON body that is already serialised; it is sent
    byte for byte, so what a caller checked is what leaves.
    """
    if body is not None and data is not None:
        raise AppError("give the request body once, as a value or as bytes")
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": API_VERSION,
    }
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"
    if body is not None:
        data = json.dumps(body).encode("utf-8")
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(f"{API}{path}", data=data, method=method, headers=headers)
    shown = label or f"{method} {path}"
    try:
        with (opener or _open)(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as err:
        message = _github_message(err, bearer)
        err.close()
        raise ApiError(err.code, shown, message, explain) from None
    except (OSError, http.client.HTTPException) as err:
        if _timed_out(err):
            raise RequestTimeout(f"GitHub did not answer {shown} in time") from None
        raise AppError(f"could not reach GitHub for {shown}") from None
    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except ValueError:
        raise AppError(f"GitHub's answer to {shown} is not JSON") from None


# --- Manifest ---------------------------------------------------------------


def build_manifest(agent: str, name: str, redirect_url: str) -> dict[str, Any]:
    """The manifest GitHub turns into an app: private, no webhook, no events."""
    return {
        "name": name,
        "url": REPO_URL,
        "description": AGENTS[agent]["description"],
        "hook_attributes": {"url": REPO_URL, "active": False},
        "redirect_url": redirect_url,
        "public": False,
        "default_permissions": dict(PERMISSIONS),
        "default_events": [],
    }


def start_page(manifest: Mapping[str, Any], state: str) -> str:
    """HTML that posts the manifest to GitHub as soon as it loads."""
    action = "https://github.com/settings/apps/new?" + urllib.parse.urlencode({"state": state})
    return (
        "<!doctype html><meta charset=\"utf-8\"><title>Register GitHub App</title>"
        f"<form id=\"f\" action=\"{html.escape(action, quote=True)}\" method=\"post\">"
        f"<input type=\"hidden\" name=\"manifest\" value=\"{html.escape(json.dumps(manifest), quote=True)}\">"
        "<button type=\"submit\">Continue to GitHub</button></form>"
        "<script>document.getElementById('f').submit()</script>"
    )


def checked_app(data: Any, need_pem: bool) -> dict[str, Any]:
    """Keep the public fields of an app after checking their form and owner.

    Everything else in GitHub's answer (client secret, webhook secret) is
    dropped here so that it lives no longer than this call.
    """
    if not isinstance(data, dict):
        raise AppError("GitHub's answer about the app is not an object")
    app_id = data.get("id")
    if not isinstance(app_id, int) or isinstance(app_id, bool) or app_id <= 0:
        raise AppError("GitHub's answer has no usable app id")
    slug = data.get("slug")
    if not isinstance(slug, str) or not _SLUG.match(slug):
        raise AppError("GitHub's answer has no usable app slug")
    name = data.get("name")
    if not isinstance(name, str) or not 0 < len(name) <= 100:
        raise AppError("GitHub's answer has no usable app name")
    html_url = data.get("html_url")
    if not isinstance(html_url, str) or not html_url.startswith("https://github.com/"):
        raise AppError("GitHub's answer has no usable app address")
    owner = data.get("owner")
    login = owner.get("login") if isinstance(owner, dict) else owner
    if login != OWNER:
        raise AppError("the app belongs to another account; nothing was saved")
    kept: dict[str, Any] = {"id": app_id, "slug": slug, "name": name, "html_url": html_url, "owner": OWNER}
    if need_pem:
        pem = data.get("pem")
        if not isinstance(pem, str) or not pem.startswith("-----BEGIN ") or "PRIVATE KEY-----" not in pem:
            raise AppError("GitHub's answer has no usable private key")
        kept["pem"] = pem
    return kept


def exchange_code(code: str, opener: Optional[Callable[..., Any]] = None) -> dict[str, Any]:
    """Trade the temporary code from the redirect for the app and its key."""
    if not _CODE.match(code):
        raise AppError("the code GitHub sent back has an unexpected form")
    data = github_call(
        "POST", f"/app-manifests/{code}/conversions", label="the manifest code exchange", opener=opener
    )
    return checked_app(data, need_pem=True)


# --- Keychain ---------------------------------------------------------------


def _run(cmd: Sequence[str], runner: Callable[..., Any], **kwargs: Any) -> Any:
    try:
        return runner(list(cmd), capture_output=True, timeout=SUBPROCESS_TIMEOUT, **kwargs)
    except subprocess.TimeoutExpired:
        raise CommandTimeout(f"{os.path.basename(cmd[0])} did not finish in time") from None
    except OSError:
        raise AppError(f"could not run {cmd[0]}") from None


def keychain_account(agent: str, app_id: int) -> str:
    """One Keychain entry per app, so a new app never touches an older key."""
    return f"{KEYCHAIN_SERVICE}-{agent}-{app_id}"


def keychain_has(agent: str, app_id: int, runner: Callable[..., Any] = subprocess.run) -> bool:
    """Whether the entry exists. A lookup that fails is an error, not an absence."""
    allow(agent)
    account = keychain_account(agent, app_id)
    done = _run([SECURITY, "find-generic-password", "-a", account, "-s", KEYCHAIN_SERVICE], runner, text=True)
    if done.returncode == 0:
        return True
    if done.returncode == SECURITY_NOT_FOUND:
        return False
    raise AppError(f"could not look up the Keychain entry '{account}'")


def keychain_load(agent: str, app_id: int, runner: Callable[..., Any] = subprocess.run) -> str:
    allow(agent)
    account = keychain_account(agent, app_id)
    done = _run([SECURITY, "find-generic-password", "-a", account, "-s", KEYCHAIN_SERVICE, "-w"], runner, text=True)
    if done.returncode == SECURITY_NOT_FOUND:
        raise AppError(f"no key for '{agent}' in the Keychain")
    if done.returncode != 0:
        raise AppError(f"could not read the Keychain entry '{account}'")
    try:
        return base64.b64decode(done.stdout.strip(), validate=True).decode("utf-8")
    except ValueError:
        raise AppError(f"the Keychain entry '{account}' is not in the expected format") from None


def keychain_delete(agent: str, app_id: int, runner: Callable[..., Any] = subprocess.run) -> None:
    """Remove the entry. An entry that is already gone is not an error."""
    allow(agent)
    account = keychain_account(agent, app_id)
    done = _run([SECURITY, "delete-generic-password", "-a", account, "-s", KEYCHAIN_SERVICE], runner, text=True)
    if done.returncode not in (0, SECURITY_NOT_FOUND):
        raise AppError(f"could not remove the Keychain entry '{account}'; remove it by hand in Keychain Access")


class _KeyClaim:
    """Whether this run put the entry into the Keychain, and so may remove it."""

    def __init__(self) -> None:
        self.added = False


def keychain_store(
    agent: str,
    app_id: int,
    pem: str,
    runner: Callable[..., Any] = subprocess.run,
    claim: Optional[_KeyClaim] = None,
) -> None:
    """Store the key, then read it back and compare.

    `security -i` takes its command on stdin, so the key never appears in the
    process list. An existing entry is never overwritten. `claim.added` turns
    true once the Keychain has accepted the new entry and not before: an entry
    that was found, or that made the Keychain refuse, is not this run's to
    remove, whatever it holds. When the add command runs out of time its
    outcome is unknown, so the error names the entry and nothing is removed.
    """
    allow(agent)
    if keychain_has(agent, app_id, runner):
        raise AppError("a key for this app is already in the Keychain; it was left untouched")
    account = keychain_account(agent, app_id)
    packed = base64.b64encode(pem.encode("utf-8")).decode("ascii")
    command = f"add-generic-password -a {account} -s {KEYCHAIN_SERVICE} -l {account} -w {packed}\n"
    if len(command.encode("utf-8")) > SECURITY_LINE_LIMIT:
        raise AppError("the private key is too long to hand to the Keychain safely; nothing was stored")
    try:
        done = _run([SECURITY, "-i"], runner, input=command, text=True)
    except CommandTimeout:
        # The command may have gone through. Nothing is removed here: an entry
        # found now could as well be one this run did not make.
        raise AppError(
            f"the Keychain did not finish storing the key in time. If it now holds an entry '{account}', "
            "that entry may be from this run; check it in Keychain Access"
        ) from None
    if done.returncode != 0:
        raise AppError("the Keychain refused to store the key")
    if claim is not None:
        claim.added = True
    try:
        stored: Optional[str] = keychain_load(agent, app_id, runner)
    except AppError:
        stored = None
    if stored is None or not hmac.compare_digest(stored.encode("utf-8"), pem.encode("utf-8")):
        keychain_delete(agent, app_id, runner)
        raise AppError("the key read back from the Keychain differs from the one GitHub sent; the entry was removed")


def _remove_if_ours(agent: str, app_id: int, pem: str, runner: Callable[..., Any]) -> None:
    """After a failed registration, remove the entry this run added.

    Call it only when the run's own add succeeded. The content is compared as
    a second guard, in case the entry was replaced meanwhile. Problems are
    warnings so that they do not hide the failure.
    """
    account = keychain_account(agent, app_id)
    try:
        if not keychain_has(agent, app_id, runner):
            return
        stored = keychain_load(agent, app_id, runner)
        if not hmac.compare_digest(stored.encode("utf-8"), pem.encode("utf-8")):
            print(f"warning: the Keychain entry '{account}' holds another key and was left untouched", file=sys.stderr)
            return
        keychain_delete(agent, app_id, runner)
    except AppError as cleanup:
        print(f"warning: {cleanup}", file=sys.stderr)


# --- Metadata ---------------------------------------------------------------


def config_dir() -> Path:
    base = os.environ.get("ASF_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".config", "asf", "github-apps")
    return Path(base)


def metadata_path(agent: str) -> Path:
    return config_dir() / f"{agent}.json"


_ACL_TYPE_EXTENDED = 0x00000100
_ACL_FIRST_ENTRY, _ACL_NEXT_ENTRY = 0, -1
_ACL_EXTENDED_ALLOW = 1


def _acl_lets_in(path: Path) -> bool:
    """Whether an access control list on the path grants anything.

    The mode bits say nothing about it: a file that reads 0644 can still let a
    named group write. An entry that only denies grants nothing, and macOS puts
    such entries on home folders, so those pass. What cannot be read counts as
    an error for the caller to refuse on.
    """
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        libc.acl_get_link_np.restype = ctypes.c_void_p
        libc.acl_get_link_np.argtypes = [ctypes.c_char_p, ctypes.c_int]
        libc.acl_get_entry.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)]
        libc.acl_get_tag_type.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
        libc.acl_free.argtypes = [ctypes.c_void_p]
    except AttributeError:
        raise OSError(errno.ENOTSUP, "access control lists cannot be read on this system") from None
    acl = libc.acl_get_link_np(os.fsencode(path), _ACL_TYPE_EXTENDED)
    if not acl:
        code = ctypes.get_errno()
        if code == errno.ENOENT:
            return False
        raise OSError(code, "the access control list could not be read")
    try:
        entry, which = ctypes.c_void_p(), _ACL_FIRST_ENTRY
        while libc.acl_get_entry(acl, which, ctypes.byref(entry)) == 0:
            tag = ctypes.c_int()
            if libc.acl_get_tag_type(entry, ctypes.byref(tag)) != 0:
                raise OSError(ctypes.get_errno(), "the access control list could not be read")
            if tag.value == _ACL_EXTENDED_ALLOW:
                return True
            which = _ACL_NEXT_ENTRY
        return False
    finally:
        libc.acl_free(acl)


def _no_repeats(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Build a JSON object, refusing one that names a key twice instead of keeping the last."""
    made: dict[str, Any] = {}
    for key, value in pairs:
        if key in made:
            raise ValueError(f"the key '{key}' appears more than once")
        made[key] = value
    return made


def allowed_bots() -> tuple[str, ...]:
    """The bots this environment may act as, as the account owner wrote them down.

    There is no default. A missing or unreadable list allows nothing.
    """
    directory = config_dir()
    path = directory / ALLOWED_FILE
    try:
        if directory.is_symlink() or path.is_symlink():
            raise NotAllowed("the list of allowed bots is behind a symbolic link; nothing was read or sent")
        for place, is_kind in ((directory, stat.S_ISDIR), (path, stat.S_ISREG)):
            info = os.lstat(place)
            if not is_kind(info.st_mode):
                raise NotAllowed("the list of allowed bots is not a regular file in a directory; nothing was read or sent")
            if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o022 or _acl_lets_in(place):
                raise NotAllowed(
                    "the list of allowed bots belongs to another user or lets others write to it; "
                    "nothing was read or sent"
                )
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_no_repeats)
    except FileNotFoundError:
        raise NotAllowed(f"no bot is allowed in this environment; the account owner lists them in {ALLOWED_FILE}") from None
    except (OSError, ValueError):
        raise NotAllowed("the list of allowed bots could not be read; nothing was read or sent") from None
    bots = data.get("bots") if isinstance(data, dict) else None
    fine = (
        isinstance(data, dict)
        and set(data) == {"version", "bots"}
        and type(data["version"]) is int
        and data["version"] == ALLOWED_VERSION
        and isinstance(bots, list)
        and bool(bots)
        and all(isinstance(one, str) and one in AGENTS for one in bots)
        and len(set(bots)) == len(bots)
    )
    if not fine:
        raise NotAllowed("the list of allowed bots has an unexpected form; nothing was read or sent")
    return tuple(bots)


def allow(agent: str) -> None:
    """Stop unless this environment may act as `agent` in this run.

    It comes before the Keychain, the network and any other lookup made for
    the agent. Where more than one bot is allowed, the run has to name the one
    it acts as, so that a mistyped name stops here.

    This keeps a mistake from going out. It is no boundary: a process of the
    same macOS user can read the list and the Keychain itself.
    """
    bots = allowed_bots()
    if agent not in bots:
        raise NotAllowed(f"this environment may not act as '{agent}'; nothing was read or sent")
    if len(bots) > 1 and os.environ.get(ACTING_ENV) != agent:
        raise NotAllowed(
            f"this environment may act as more than one bot, so {ACTING_ENV} has to name the one this run acts as; "
            "nothing was read or sent"
        )


def is_registered(agent: str) -> bool:
    path = metadata_path(agent)
    return path.exists() or path.is_symlink()


def _metadata_state(agent: str, app_id: int) -> str:
    """What the metadata file says about one app: 'ours', 'not-ours' or 'unknown'.

    'not-ours' is a file that is known to be absent, or one that names another
    app. 'unknown' is everything that could not be settled: a file whose
    presence could not be checked, or one that cannot be read as metadata.
    Callers keep the key on 'unknown', so nothing here may raise.
    """
    try:
        os.lstat(metadata_path(agent))
    except FileNotFoundError:
        return "not-ours"
    except OSError:
        return "unknown"
    try:
        return "ours" if load_metadata(agent)["id"] == app_id else "not-ours"
    except (AppError, OSError, ValueError):
        return "unknown"


def prepare_config_dir() -> Path:
    """Create the metadata directory for this user only, or check the one that exists.

    A directory that is already there is never changed. It is refused when
    another user owns it or when group or others may write to it: whoever can
    write there can swap the file that says which app an agent uses.
    """
    directory = config_dir()
    try:
        if directory.is_symlink():
            raise AppError("the metadata directory is a symbolic link; nothing was changed")
        if not directory.exists():
            directory.mkdir(parents=True)
            os.chmod(directory, 0o700)
            return directory
        info = directory.stat()
    except OSError:
        raise AppError("could not prepare the metadata directory") from None
    if not stat.S_ISDIR(info.st_mode):
        raise AppError("the metadata location is not a directory; nothing was changed")
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o022:
        raise AppError(
            "the metadata directory belongs to another user or lets others write to it; "
            "tighten it or point ASF_CONFIG_DIR at a directory of its own. Nothing was changed"
        )
    return directory


@contextlib.contextmanager
def registration_lock(directory: Path) -> Iterator[None]:
    """Let one registration at a time use the metadata directory.

    The lock sits on the directory itself, so it leaves no file behind and
    ends when the process does.
    """
    try:
        handle = os.open(str(directory), os.O_RDONLY)
    except OSError:
        raise AppError("could not open the metadata directory") from None
    try:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise AppError("another registration is running; wait for it to finish") from None
        yield
    finally:
        os.close(handle)


def save_metadata(agent: str, data: Mapping[str, Any]) -> Path:
    """Write what is not secret, readable by this user only. A file that is there stays."""
    directory = prepare_config_dir()
    path = metadata_path(agent)
    kept = {key: data[key] for key in ("id", "slug", "name", "html_url", "owner")}
    if path.is_symlink():
        raise AppError("the metadata location is a symbolic link; nothing was written")
    tmp = None
    try:
        handle, tmp = tempfile.mkstemp(dir=str(directory), prefix=f".{agent}.", suffix=".tmp")
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(json.dumps(kept, indent=2) + "\n")
        os.chmod(tmp, 0o600)
        # A hard link fails when the name is taken. os.replace would instead
        # drop the file that another registration wrote.
        os.link(tmp, path)
    except FileExistsError:
        raise AppError("this agent's metadata file already exists; it was left untouched") from None
    except OSError:
        raise AppError("could not write the app's metadata file") from None
    finally:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    return path


def load_metadata(agent: str) -> dict[str, Any]:
    path = metadata_path(agent)
    if path.is_symlink():
        raise AppError("the app's metadata file is a symbolic link")
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise AppError(f"no app is registered for '{agent}'; run register first") from None
    except OSError:
        raise AppError("could not read the app's metadata file") from None
    except UnicodeError:
        raise AppError("the app's metadata file is not UTF-8 text") from None
    try:
        data = json.loads(raw)
    except ValueError:
        raise AppError("the app's metadata file is not JSON") from None
    return checked_app(data, need_pem=False)


# --- Tokens -----------------------------------------------------------------


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def make_jwt(app_id: int, pem: str, now: Optional[int] = None, runner: Callable[..., Any] = subprocess.run) -> str:
    """RS256 JWT that identifies the app. Valid for nine minutes.

    The key goes to openssl on stdin and the text to sign through a pipe, so
    neither touches the disk.
    """
    issued = int(time.time() if now is None else now)
    header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
    claims = _b64url(
        json.dumps({"iat": issued - 60, "exp": issued + 540, "iss": str(app_id)}, separators=(",", ":")).encode()
    )
    signing_input = f"{header}.{claims}"
    reader, writer = os.pipe()
    try:
        os.write(writer, signing_input.encode("ascii"))
        os.close(writer)
        writer = -1
        done = _run(
            [OPENSSL, "dgst", "-sha256", "-sign", "/dev/stdin", "-binary", f"/dev/fd/{reader}"],
            runner,
            input=pem.encode("utf-8"),
            pass_fds=(reader,),
        )
    finally:
        os.close(reader)
        if writer != -1:
            os.close(writer)
    if done.returncode != 0 or not done.stdout:
        raise AppError("openssl could not sign with the stored key")
    return f"{signing_input}.{_b64url(done.stdout)}"


def app_jwt(agent: str, runner: Callable[..., Any] = subprocess.run) -> str:
    allow(agent)
    meta = load_metadata(agent)
    return make_jwt(meta["id"], keychain_load(agent, meta["id"], runner), runner=runner)


def installation(
    jwt: str, opener: Optional[Callable[..., Any]] = None, timeout: float = HTTP_TIMEOUT
) -> Optional[dict[str, Any]]:
    """The app's installation on the repository, or None when there is none."""
    try:
        data = github_call(
            "GET",
            f"/repos/{REPO}/installation",
            bearer=jwt,
            label="the installation lookup",
            opener=opener,
            timeout=timeout,
        )
    except ApiError as err:
        if err.status == 404:
            return None
        raise
    if not isinstance(data, dict) or not isinstance(data.get("id"), int) or isinstance(data.get("id"), bool):
        raise AppError("GitHub's answer about the installation has an unexpected form")
    return data


def needs(method: str, path: str) -> dict[str, str]:
    """What a request is asked with. A request that no row of NEEDS names is refused here."""
    route = urllib.parse.urlsplit(path).path
    prefix = f"/repos/{REPO}"
    if route == prefix or route.startswith(prefix + "/"):
        for verb, pattern, wanted in NEEDS:
            if verb == method and re.fullmatch(pattern, route[len(prefix) :]):
                return dict(wanted)
    raise AppError("no permission is defined for this request; no token was asked for")


def _held(permissions: Mapping[str, str]) -> dict[str, str]:
    """The permissions as they go into a token request, or an error when the app does not hold them."""
    asked = dict(permissions)
    fine = bool(asked) and all(
        name in PERMISSIONS and level in _LEVELS and _LEVELS[level] <= _LEVELS[PERMISSIONS[name]]
        for name, level in asked.items()
    )
    if not fine:
        raise AppError("the token was asked for more than the app holds; no token was asked for")
    return asked


def installation_token(
    agent: str,
    opener: Optional[Callable[..., Any]] = None,
    runner: Callable[..., Any] = subprocess.run,
    *,
    permissions: Mapping[str, str],
) -> str:
    """A one-hour token limited to the one repository and to `permissions`. Never print it.

    The caller names what the request needs. There is no default and no second,
    wider request when GitHub refuses.
    """
    allow(agent)
    asked = _held(permissions)
    jwt = app_jwt(agent, runner)
    found = installation(jwt, opener)
    if found is None:
        raise AppError(f"the app for '{agent}' is not installed on {REPO}")
    if found.get("repository_selection") != "selected":
        raise AppError("the app is installed on every repository of the account; limit it to the one repository first")
    granted = github_call(
        "POST",
        f"/app/installations/{found['id']}/access_tokens",
        bearer=jwt,
        body={"repositories": [REPO_NAME], "permissions": asked},
        label="the installation token request",
        opener=opener,
    )
    token = granted.get("token") if isinstance(granted, dict) else None
    if not isinstance(token, str) or not token:
        raise AppError("GitHub returned no installation token")
    return token


# --- Registration -----------------------------------------------------------


def _same(left: str, right: str) -> bool:
    """Constant-time comparison that also accepts non-ASCII input."""
    return hmac.compare_digest(left.encode("utf-8", "replace"), right.encode("utf-8", "replace"))


class _Flow:
    """State shared between the local web handler and the register command."""

    def __init__(
        self, manifest: Mapping[str, Any], state: str, nonce: str, port: int, deadline: float = float("inf")
    ) -> None:
        self.manifest = manifest
        self.state = state
        self.nonce = nonce
        self.host = f"127.0.0.1:{port}"
        self.deadline = deadline  # on the time.monotonic() clock
        self.started = False
        self.code: Optional[str] = None


class _LocalServer(http.server.HTTPServer):
    """The one-request-at-a-time server of the registration flow."""

    def handle_error(self, request: Any, client_address: Any) -> None:
        # The default prints a traceback. One line is enough, and it cannot
        # quote a request.
        kind = type(sys.exc_info()[1]).__name__
        print(f"warning: a local request was dropped ({kind})", file=sys.stderr)


def make_handler(flow: _Flow) -> type:
    class Handler(http.server.BaseHTTPRequestHandler):
        # Without this a connection that sends nothing would block the server.
        timeout = REQUEST_TIMEOUT

        def setup(self) -> None:
            super().setup()
            # The socket timeout only bounds the wait for the next bytes. A
            # client that keeps sending a little would hold this
            # single-threaded server past the deadline, so every connection
            # also gets a hard end.
            limit = max(0.0, min(REQUEST_TOTAL, flow.deadline - time.monotonic()))
            self._guard = threading.Timer(limit, self._cut)
            self._guard.daemon = True
            self._guard.start()

        def _cut(self) -> None:
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        def finish(self) -> None:
            self._guard.cancel()
            try:
                super().finish()
            except OSError:  # the guard closed the connection first
                pass

        def log_message(self, *args: Any) -> None:  # keep the terminal quiet
            return

        def _send(self, status: int, body: str) -> None:
            raw = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:  # noqa: N802 - name fixed by BaseHTTPRequestHandler
            # A page on another origin must not reach this server under a
            # different name (DNS rebinding).
            if not _same(self.headers.get("Host", ""), flow.host):
                self._send(400, "<p>Bad request.</p>")
                return
            url = urllib.parse.urlsplit(self.path)
            if _same(url.path, f"/start/{flow.nonce}"):
                if flow.started:
                    self._send(410, "<p>This page was already used.</p>")
                    return
                flow.started = True
                self._send(200, start_page(flow.manifest, flow.state))
            elif url.path == "/callback":
                try:
                    query = urllib.parse.parse_qs(
                        url.query, keep_blank_values=True, strict_parsing=True, max_num_fields=8
                    )
                except ValueError:
                    query = {}
                states = query.get("state", [])
                codes = query.get("code", [])
                accepted = (
                    flow.started
                    and time.monotonic() < flow.deadline
                    and len(states) == 1
                    and len(codes) == 1
                    and _same(states[0], flow.state)
                    and _CODE.match(codes[0]) is not None
                )
                # A wrong or late callback is refused but does not end the
                # wait: the real one may still come.
                if not accepted:
                    self._send(400, "<p>This request was ignored.</p>")
                    return
                if flow.code is None:
                    flow.code = codes[0]
                self._send(200, CALLBACK_PAGE)
            else:
                self._send(404, "<p>Not found.</p>")

    return Handler


def wait_for_installation(
    agent: str,
    deadline: float,
    opener: Optional[Callable[..., Any]] = None,
    runner: Callable[..., Any] = subprocess.run,
    sleeper: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> Optional[dict[str, Any]]:
    """Poll until the installation shows up or the deadline passes.

    A lookup starts only while time is left, measured after the token is
    signed, and gets no more time than is left. So an installation counts only
    when its lookup began before the deadline. A lookup counts as not seen
    only when it ran out of a time limit that the deadline had shortened. Any
    other failure is an error, however little time is left.
    """
    jwt = ""
    signed_at = 0.0
    while True:
        if deadline - clock() <= 0:
            return None
        if not jwt or clock() - signed_at > JWT_REFRESH_SECONDS:
            jwt = app_jwt(agent, runner)
            signed_at = clock()
        # Signing takes time as well, so what is left is read again here.
        left = deadline - clock()
        if left <= 0:
            return None
        limit = min(HTTP_TIMEOUT, left)
        try:
            found = installation(jwt, opener, timeout=limit)
        except RequestTimeout:
            if limit < HTTP_TIMEOUT:
                return None
            raise
        if found is not None:
            return found
        sleeper(min(POLL_SECONDS, max(0.0, deadline - clock())))


def register(
    agent: str,
    name: str,
    port: int,
    open_browser: bool,
    timeout: float,
    opener: Optional[Callable[..., Any]] = None,
    runner: Callable[..., Any] = subprocess.run,
    browser: Callable[[str], Any] = webbrowser.open,
    sleeper: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    allow(agent)
    if not _APP_NAME.match(name):
        raise AppError("the app name may hold letters, digits, spaces and hyphens, 34 characters at most")
    with registration_lock(prepare_config_dir()):
        return _register(agent, name, port, open_browser, timeout, opener, runner, browser, sleeper)


def _register(
    agent: str,
    name: str,
    port: int,
    open_browser: bool,
    timeout: float,
    opener: Optional[Callable[..., Any]],
    runner: Callable[..., Any],
    browser: Callable[[str], Any],
    sleeper: Callable[[float], None],
) -> dict[str, Any]:
    if is_registered(agent):
        raise AppError(
            f"an app is already registered for '{agent}'; run status to see it. Replacing it is a separate job: "
            "the old app, its metadata file and its Keychain entry have to go first"
        )
    deadline = time.monotonic() + timeout
    server = _LocalServer(("127.0.0.1", port), http.server.BaseHTTPRequestHandler)
    try:
        actual_port = server.server_address[1]
        flow = _Flow(
            build_manifest(agent, name, f"http://127.0.0.1:{actual_port}/callback"),
            secrets.token_urlsafe(24),
            secrets.token_urlsafe(16),
            actual_port,
            deadline,
        )
        server.RequestHandlerClass = make_handler(flow)
        server.timeout = 1
        start = f"http://127.0.0.1:{actual_port}/start/{flow.nonce}"
        if open_browser:
            browser(start)
            print("Opened the registration page. Click \"Create GitHub App\" on the GitHub page.", file=sys.stderr)
        else:
            print(f"Open {start} in the account owner's browser.", file=sys.stderr)
        while flow.code is None and time.monotonic() < deadline:
            server.handle_request()
    finally:
        server.server_close()
    if flow.code is None:
        raise AppError("timed out waiting for GitHub to redirect back; nothing was saved")

    app = exchange_code(flow.code, opener)
    pem = app.pop("pem")
    created = f"The app was created on GitHub (id {app['id']}, {app['html_url']})"
    account = keychain_account(agent, app["id"])
    claim = _KeyClaim()
    try:
        keychain_store(agent, app["id"], pem, runner, claim)
        # The key counts as stored only once GitHub accepts a signature made with it.
        jwt = make_jwt(app["id"], keychain_load(agent, app["id"], runner), runner=runner)
        seen = checked_app(github_call("GET", "/app", bearer=jwt, label="the app's self check", opener=opener), False)
        if seen["id"] != app["id"]:
            raise AppError("the stored key signs for a different app")
        save_metadata(agent, app)
    except BaseException as failure:
        # The disk is read once. That one answer decides what is removed and
        # what the message says, so the two cannot disagree. The key and the
        # metadata that points at it stay together.
        state = _metadata_state(agent, app["id"])
        if state == "ours":
            advice = f"{created} and its metadata was saved; the key was kept with it. Run status to check the app"
        elif state == "unknown":
            advice = (
                f"{created}. Its metadata file could not be checked or read, so the Keychain entry '{account}' "
                f"was left in place. Compare the app id in that file with {app['id']} before removing anything"
            )
        else:
            # Only an entry this run added is this run's to remove.
            if claim.added:
                _remove_if_ours(agent, app["id"], pem, runner)
            advice = (
                f"{created} but is not usable from here: delete it in the account's developer settings, "
                "then run register again"
            )
        if isinstance(failure, AppError):
            raise AppError(f"{failure}. {advice}") from None
        print(f"error: the registration was interrupted. {advice}", file=sys.stderr)
        if state == "not-ours" and not claim.added:
            print(
                f"warning: if the Keychain now holds an entry '{account}', "
                "it may be from this run; check it in Keychain Access",
                file=sys.stderr,
            )
        raise
    finally:
        pem = ""

    install_url = f"https://github.com/apps/{app['slug']}/installations/new"
    print(f"Registered. Now install the app on {REPO} only: {install_url}", file=sys.stderr)
    if open_browser:
        browser(install_url)
    found = wait_for_installation(agent, deadline, opener, runner, sleeper)
    return {
        "agent": agent,
        "id": app["id"],
        "slug": app["slug"],
        "name": app["name"],
        "html_url": app["html_url"],
        "installed": found is not None,
        "repository_selection": found.get("repository_selection") if found else None,
    }


def status(
    agent: str, opener: Optional[Callable[..., Any]] = None, runner: Callable[..., Any] = subprocess.run
) -> dict[str, Any]:
    allow(agent)
    report: dict[str, Any] = {"agent": agent, "registered": False}
    if not is_registered(agent):
        return report
    meta = load_metadata(agent)
    report.update(
        registered=True,
        app={key: meta[key] for key in ("id", "slug", "name", "html_url")},
        key_in_keychain=keychain_has(agent, meta["id"], runner),
    )
    if report["key_in_keychain"]:
        found = installation(app_jwt(agent, runner), opener)
        report["installed"] = found is not None
        if found:
            report["repository_selection"] = found.get("repository_selection")
            report["permissions"] = found.get("permissions")
    return report


# --- Acting as the app ------------------------------------------------------


def checked_api_path(path: str) -> str:
    """Accept only paths of the one repository and nothing that yields secrets."""
    parts = urllib.parse.urlsplit(path)
    prefix = f"/repos/{REPO}"
    inside = parts.path == prefix or parts.path.startswith(prefix + "/")
    if parts.scheme or parts.netloc or parts.fragment or not inside:
        raise AppError(f"only paths under {prefix}/ are allowed")
    if not _API_PATH.match(parts.path) or ".." in parts.path.split("/") or not _API_QUERY.match(parts.query):
        raise AppError("the path holds characters that are not allowed")
    lowered = parts.path.lower()
    if any(word in lowered for word in _FORBIDDEN_PATH_WORDS):
        raise AppError("this path is not allowed")
    return parts.path + (f"?{parts.query}" if parts.query else "")


def api(
    agent: str,
    method: str,
    path: str,
    body: Any = None,
    opener: Optional[Callable[..., Any]] = None,
    runner: Callable[..., Any] = subprocess.run,
    data: Optional[bytes] = None,
) -> str:
    """One REST call as the agent's app. Returns the response as JSON text.

    Pass the request body either as `body` or, already serialised, as `data`.
    """
    allow(agent)
    if method not in _METHODS:
        raise AppError(f"the method must be one of {', '.join(_METHODS)}")
    checked = checked_api_path(path)
    token = installation_token(agent, opener, runner, permissions=needs(method, checked))
    answer = github_call(method, checked, bearer=token, body=body, explain=True, opener=opener, data=data)
    text = json.dumps(answer, ensure_ascii=False, indent=2)
    if token in text:
        raise AppError("the response held the token; the output was withheld")
    return text


def _git(repo_dir: str, args: Sequence[str], runner: Callable[..., Any], check: bool = True) -> Any:
    try:
        done = runner(["git", "-C", repo_dir, *args], capture_output=True, timeout=60)
    except subprocess.TimeoutExpired:
        raise AppError(f"git {args[0]} did not finish in time") from None
    except OSError:
        raise AppError("could not run git") from None
    if check and done.returncode != 0:
        raise AppError(f"git {args[0]} failed")
    return done


def _git_text(repo_dir: str, args: Sequence[str], runner: Callable[..., Any]) -> str:
    return _git(repo_dir, args, runner).stdout.decode("utf-8", "replace").strip()


def _changes(raw: bytes) -> Iterator[tuple[str, str, str, str, str]]:
    """Parse `git diff-tree -r -z`: (old mode, new mode, new hash, status, path)."""
    fields = raw.split(b"\0")
    for index in range(0, len(fields) - 1, 2):
        meta = fields[index].decode("ascii").lstrip(":").split(" ")
        try:
            path = fields[index + 1].decode("utf-8")
        except UnicodeDecodeError:
            raise AppError("a changed path is not valid UTF-8") from None
        yield meta[0], meta[1], meta[3], meta[4][:1], path


def _checked_branch(repo_dir: str, branch: str, runner: Callable[..., Any]) -> str:
    """The local ref of a branch that may be pushed. Sends nothing."""
    if not _BRANCH.match(branch) or ".." in branch or "//" in branch or branch.endswith(("/", ".lock")):
        raise AppError("the branch name has an unexpected form")
    if branch in ("main", "master"):
        raise AppError("the default branch only changes through pull requests")
    local_ref = f"refs/heads/{branch}"
    _git(repo_dir, ["rev-parse", "--verify", "--quiet", f"{local_ref}^{{commit}}"], runner)
    return local_ref


def checked_branch(repo_dir: str, branch: str, runner: Callable[..., Any] = subprocess.run) -> str:
    """The local ref of a branch that may be pushed, for a caller that works on the same branch. Sends nothing."""
    return _checked_branch(repo_dir, branch, runner)


def _branch_plan(
    call: Callable[..., Any], repo_dir: str, branch: str, local_ref: str, runner: Callable[..., Any]
) -> tuple[Optional[str], str, list[str]]:
    """What a push of `branch` would publish: (head on GitHub or None, base, commits).

    Sends GET requests only. The base is the branch's head on GitHub, or the
    head of main when the branch is new. The commits are the local ones after
    the base, oldest first, and form one straight line.
    """

    def remote_head(name: str) -> Optional[str]:
        try:
            found = call("GET", f"/git/ref/heads/{name}")
        except ApiError as err:
            if err.status == 404:
                return None
            raise
        sha = found.get("object", {}).get("sha") if isinstance(found, dict) else None
        if not isinstance(sha, str) or not _SHA.match(sha):
            raise AppError("GitHub's answer about the branch has an unexpected form")
        return sha

    existing = remote_head(branch)
    start = existing or remote_head("main")
    if start is None:
        raise AppError("the repository has no main branch")
    if _git(repo_dir, ["merge-base", "--is-ancestor", start, local_ref], runner, check=False).returncode != 0:
        raise AppError("the branch on GitHub is not an ancestor of the local branch; fetch and rebase first")
    commits = _git_text(repo_dir, ["rev-list", "--reverse", "--topo-order", f"{start}..{local_ref}"], runner).split()
    expected_parent = start
    for commit in commits:
        parents = _git_text(repo_dir, ["rev-list", "--parents", "-n", "1", commit], runner).split()[1:]
        if parents != [expected_parent]:
            raise AppError("only a straight line of single-parent commits can be replayed")
        expected_parent = commit
    return existing, start, commits


def push_plan(
    agent: str,
    repo_dir: str,
    branch: str,
    opener: Optional[Callable[..., Any]] = None,
    runner: Callable[..., Any] = subprocess.run,
) -> dict[str, Any]:
    """Tell what push() would publish, without publishing anything. Its token can only read."""
    allow(agent)
    local_ref = _checked_branch(repo_dir, branch, runner)
    token = installation_token(agent, opener, runner, permissions=_ASK_BRANCH_READ)

    def call(method: str, path: str) -> Any:
        return github_call(method, f"/repos/{REPO}{path}", bearer=token, explain=True, opener=opener)

    existing, start, commits = _branch_plan(call, repo_dir, branch, local_ref, runner)
    return {"branch": branch, "base": start, "new_branch": existing is None, "commits": commits}


def push(
    agent: str,
    repo_dir: str,
    branch: str,
    opener: Optional[Callable[..., Any]] = None,
    runner: Callable[..., Any] = subprocess.run,
    expected_base: Optional[str] = None,
    expected_commits: Optional[Sequence[str]] = None,
    before_send: Optional[Callable[[], None]] = None,
) -> dict[str, Any]:
    """Recreate the local commits of `branch` on GitHub as the agent's app.

    Each commit is rebuilt through the Git Data API. The request leaves out
    author, committer and signature; what GitHub records in their place is
    GitHub's decision and is not checked here. The tree GitHub builds must
    have the same hash as the local one, otherwise nothing is published.

    `expected_base` and `expected_commits` name what a caller checked before
    the push, as push_plan() returned it. If the base or the commits are no
    longer those, the push stops before the first object is sent.

    `before_send` is the caller's last look. It runs once, when there is
    something to send and the plan was compared, and only local reads come
    between it and the first object. If it raises, nothing is sent.
    """
    allow(agent)
    local_ref = _checked_branch(repo_dir, branch, runner)
    token = installation_token(agent, opener, runner, permissions=_ASK_BRANCH)

    def call(method: str, path: str, body: Any = None) -> Any:
        return github_call(method, f"/repos/{REPO}{path}", bearer=token, body=body, explain=True, opener=opener)

    existing, start, commits = _branch_plan(call, repo_dir, branch, local_ref, runner)
    if expected_base is not None and start != expected_base:
        raise AppError("the branch on GitHub moved after the check; nothing was published")
    if expected_commits is not None and commits != list(expected_commits):
        raise AppError("the commits to publish are not the ones that were checked; nothing was published")
    if commits and before_send is not None:
        before_send()
    pushed: list[dict[str, str]] = []
    local_parent, remote_parent = start, start
    for commit in commits:
        tree = _git_text(repo_dir, ["rev-parse", f"{commit}^{{tree}}"], runner)
        base_tree = _git_text(repo_dir, ["rev-parse", f"{local_parent}^{{tree}}"], runner)
        raw = _git(repo_dir, ["diff-tree", "-r", "--no-renames", "--no-commit-id", "-z", local_parent, commit], runner)
        entries: list[dict[str, Any]] = []
        for old_mode, new_mode, new_sha, change, path in _changes(raw.stdout):
            if change == "D":
                entries.append({"path": path, "mode": old_mode, "type": "blob", "sha": None})
                continue
            if new_mode not in _BLOB_MODES:
                raise AppError(f"{path} is not a regular file or link and cannot be replayed")
            content = _git(repo_dir, ["cat-file", "blob", new_sha], runner).stdout
            blob = call("POST", "/git/blobs", {"content": base64.b64encode(content).decode("ascii"), "encoding": "base64"})
            if not isinstance(blob, dict) or blob.get("sha") != new_sha:
                raise AppError(f"GitHub stored {path} under a different hash; nothing was published")
            entries.append({"path": path, "mode": new_mode, "type": "blob", "sha": new_sha})
        if entries:
            built = call("POST", "/git/trees", {"base_tree": base_tree, "tree": entries})
            if not isinstance(built, dict) or built.get("sha") != tree:
                raise AppError("the tree GitHub built differs from the local one; nothing was published")
        elif tree != base_tree:
            raise AppError("a commit changes the tree in a way that cannot be replayed")
        message = _git_text(repo_dir, ["log", "-1", "--format=%B", commit], runner)
        made = call("POST", "/git/commits", {"message": message, "tree": tree, "parents": [remote_parent]})
        sha = made.get("sha") if isinstance(made, dict) else None
        if not isinstance(sha, str) or not _SHA.match(sha):
            raise AppError("GitHub's answer about the new commit has an unexpected form")
        pushed.append({"local": commit, "remote": sha, "subject": message.split("\n", 1)[0]})
        local_parent, remote_parent = commit, sha
    if pushed:
        if existing:
            call("PATCH", f"/git/refs/heads/{branch}", {"sha": remote_parent, "force": False})
        else:
            call("POST", "/git/refs", {"ref": local_ref, "sha": remote_parent})
    return {"branch": branch, "head": remote_parent, "created": existing is None and bool(pushed), "commits": pushed}


# --- Command line -----------------------------------------------------------


def _timeout(value: str) -> int:
    try:
        seconds = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a whole number of seconds") from None
    if not MIN_TIMEOUT <= seconds <= MAX_TIMEOUT:
        raise argparse.ArgumentTypeError(f"must be between {MIN_TIMEOUT} and {MAX_TIMEOUT}")
    return seconds


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Per-agent GitHub App identities for one repository.")
    sub = parser.add_subparsers(dest="command", required=True)

    reg = sub.add_parser("register", help="create and install the app for one agent")
    reg.add_argument("agent", choices=sorted(AGENTS))
    reg.add_argument("--name", help="app name, if the default one is taken on GitHub")
    reg.add_argument("--port", type=int, default=0, help="local port (default: any free port)")
    reg.add_argument("--no-browser", action="store_true", help="print the local address instead of opening it")
    reg.add_argument("--timeout", type=_timeout, default=900, help="seconds to wait for the account owner")

    sta = sub.add_parser("status", help="show what is registered and installed")
    sta.add_argument("agent", choices=sorted(AGENTS))

    call = sub.add_parser("api", help="read one REST path under the repository as the agent's app")
    call.add_argument("agent", choices=sorted(AGENTS))
    call.add_argument("method", choices=("GET",), help="writes go through tools/publish/asf_publish.py")
    call.add_argument("path", help=f"path that starts with /repos/{REPO}/")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "register":
            name = args.name or AGENTS[args.agent]["name"]
            result = register(args.agent, name, args.port, not args.no_browser, args.timeout)
            print(json.dumps(result, indent=2))
            if not result["installed"]:
                print("error: the app is registered but no installation was seen in time; check with status", file=sys.stderr)
                return 2
            if result["repository_selection"] != "selected":
                print("error: the app is installed on every repository; limit it to the one repository", file=sys.stderr)
                return 2
        elif args.command == "status":
            print(json.dumps(status(args.agent), indent=2))
        else:
            print(api(args.agent, args.method, args.path))
    except AppError as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("error: interrupted", file=sys.stderr)
        return 130
    except Exception as err:  # noqa: BLE001 - a traceback could quote a URL or a response
        print(f"error: unexpected failure ({type(err).__name__})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
