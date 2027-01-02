"""Offline tests for asf_github_app.py.

Nothing here talks to GitHub. By default nothing touches the real Keychain
either: one opt-in test (ASF_TEST_KEYCHAIN=1) writes, reads and deletes a
throwaway entry in the login Keychain. Keys are generated in memory with
openssl and never written to disk.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import html
import http.client
import http.server
import io
import json
import os
import re
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Optional
from unittest import mock

import asf_github_app as app

# Built from two parts so that this file passes the publication check of tools/publish.
TOKEN = "ghs_" + "FAKEinstallationTOKEN0123456789"
CODE = "a180b1a3d263c81bc6441d7b990bae27d4c10679"
# What the tests expect is written here on its own, not read from the code under test.
REPO_NAME = "autonomous-software-factory"
READ = {"contents": "read", "metadata": "read"}
_KEY: Optional[str] = None


def test_key() -> str:
    """A real-size RSA key, generated once per run and kept in memory."""
    global _KEY
    if _KEY is None:
        done = subprocess.run([app.OPENSSL, "genrsa", "2048"], capture_output=True, check=True)
        _KEY = done.stdout.decode("ascii")
    return _KEY


def app_answer(**changes: Any) -> dict[str, Any]:
    answer = {
        "id": 4242,
        "slug": "binaryloader-asf-claude",
        "name": "binaryloader-asf-claude",
        "html_url": "https://github.com/apps/binaryloader-asf-claude",
        "owner": {"login": app.OWNER},
        "pem": test_key(),
        "client_id": "Iv1.public",
        "client_secret": "CLIENT-SECRET-VALUE",
        "webhook_secret": "WEBHOOK-SECRET-VALUE",
    }
    answer.update(changes)
    return answer


class FakeResponse:
    def __init__(self, status: int, payload: Any) -> None:
        self.status = status
        self._raw = b"" if payload is None else json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: Any) -> bool:
        return False


class FakeGitHub:
    """Stands in for api.github.com. Routes are matched in the order added."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.routes: list[tuple[str, str, Callable[..., tuple[int, Any]]]] = []
        self.installed = True
        self.selection = "selected"

    def on(self, method: str, pattern: str, handler: Callable[..., tuple[int, Any]]) -> None:
        self.routes.append((method, pattern, handler))

    def with_app(self, answer: Optional[dict[str, Any]] = None) -> "FakeGitHub":
        answer = answer or app_answer()
        public = {key: value for key, value in answer.items() if "secret" not in key and key != "pem"}
        self.on("POST", r"/app-manifests/[^/]+/conversions", lambda m, b: (201, answer))
        self.on("GET", r"/app", lambda m, b: (200, public))
        self.on(
            "GET",
            rf"/repos/{app.REPO}/installation",
            lambda m, b: (200, {"id": 77, "repository_selection": self.selection, "permissions": app.PERMISSIONS})
            if self.installed
            else (404, {"message": "Not Found"}),
        )
        self.on("POST", r"/app/installations/77/access_tokens", lambda m, b: (201, {"token": TOKEN}))
        return self

    def __call__(self, req: urllib.request.Request, timeout: Optional[float] = None) -> FakeResponse:
        path = req.full_url[len(app.API):]
        body = json.loads(req.data) if req.data else None
        self.requests.append(
            {
                "method": req.get_method(),
                "path": path,
                "auth": req.get_header("Authorization"),
                "content_type": req.get_header("Content-type"),
                "body": body,
                "raw": req.data,
            }
        )
        for method, pattern, handler in self.routes:
            match = re.fullmatch(pattern, path)
            if method == req.get_method() and match:
                status, payload = handler(match, body)
                if status >= 400:
                    raise urllib.error.HTTPError(
                        req.full_url, status, "error", {}, io.BytesIO(json.dumps(payload).encode("utf-8"))  # type: ignore[arg-type]
                    )
                return FakeResponse(status, payload)
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, io.BytesIO(b'{"message":"Not Found"}'))  # type: ignore[arg-type]

    def sent(self, method: str, pattern: str) -> list[dict[str, Any]]:
        return [r for r in self.requests if r["method"] == method and re.fullmatch(pattern, r["path"])]


class FakeKeychain:
    """Stands in for /usr/bin/security. Every other command runs for real."""

    def __init__(self) -> None:
        self.items: dict[tuple[str, str], str] = {}
        self.calls: list[tuple[list[str], dict[str, Any]]] = []
        self.corrupt = False
        self.fail_delete = False
        self.fail_query = False
        self.hide_once = False
        self.interrupt_on_load = False
        self.add_times_out = ""  # "before" or "after" the entry went in

    def __call__(self, cmd: list[str], **kwargs: Any) -> Any:
        self.calls.append((list(cmd), dict(kwargs)))
        if cmd[0] != app.SECURITY:
            return subprocess.run(cmd, **kwargs)

        def done(code: int, out: str = "") -> subprocess.CompletedProcess:
            return subprocess.CompletedProcess(cmd, code, out, "")

        if cmd[1] == "-i":
            words = kwargs["input"].split()
            options = dict(zip(words[1::2], words[2::2]))
            key = (options["-a"], options["-s"])
            if words[0] != "add-generic-password" or key in self.items:
                return done(1)
            if self.add_times_out == "before":
                raise subprocess.TimeoutExpired(cmd, 1)
            self.items[key] = options["-w"][:-8] if self.corrupt else options["-w"]
            if self.add_times_out == "after":
                raise subprocess.TimeoutExpired(cmd, 1)
            return done(0)
        options = dict(zip(cmd[2::2], cmd[3::2]))
        key = (options["-a"], options["-s"])
        if cmd[1] == "find-generic-password":
            if self.fail_query:
                return done(36)
            if self.hide_once:
                self.hide_once = False
                return done(44)
            if self.interrupt_on_load and "-w" in cmd:
                self.interrupt_on_load = False
                raise KeyboardInterrupt()
        if key not in self.items:
            return done(44)
        if cmd[1] == "delete-generic-password":
            if self.fail_delete:
                return done(1)
            del self.items[key]
            return done(0)
        return done(0, self.items[key] + "\n" if "-w" in cmd else "attributes only\n")

    def argv_text(self) -> str:
        return "\n".join(" ".join(cmd) for cmd, _ in self.calls)


class ConfigCase(unittest.TestCase):
    """Points the metadata directory at a throwaway place."""

    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.tmp = Path(holder.name)
        patcher = mock.patch.dict(os.environ, {"ASF_CONFIG_DIR": str(self.tmp / "config")})
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop(app.ACTING_ENV, None)
        self.keychain = FakeKeychain()
        self.allow_bots("claude", "codex")
        # Most tests act as whichever bot they name. The ones about the choice itself call stop_following().
        self._following = mock.patch.object(app, "allow", self._follow(app.allow))
        self._following.start()
        self.addCleanup(self.stop_following)

    @staticmethod
    def _follow(real: Callable[[str], None]) -> Callable[[str], None]:
        def allow(agent: str) -> None:
            with mock.patch.dict(os.environ, {app.ACTING_ENV: agent}):
                real(agent)

        return allow

    def stop_following(self) -> None:
        if self._following is not None:
            self._following.stop()
            self._following = None

    def allow_bots(self, *bots: str, raw: Optional[str] = None) -> Path:
        """Write the list of bots this environment may act as, the way the account owner would."""
        folder = self.tmp / "config"
        folder.mkdir(mode=0o700, exist_ok=True)
        path = folder / app.ALLOWED_FILE
        text = raw if raw is not None else json.dumps({"version": app.ALLOWED_VERSION, "bots": list(bots)})
        path.write_text(text, encoding="utf-8")
        path.chmod(0o600)
        return path

    def install_app(self, agent: str = "claude") -> None:
        answer = app.checked_app(app_answer(), need_pem=True)
        app.keychain_store(agent, answer["id"], answer.pop("pem"), self.keychain)
        app.save_metadata(agent, answer)


def verify_signature(pem: str, signing_input: str, signature: bytes) -> bool:
    """Check an RS256 signature with openssl, passing everything through pipes."""
    public = subprocess.run([app.OPENSSL, "rsa", "-pubout"], input=pem.encode(), capture_output=True, check=True).stdout
    key_r, key_w = os.pipe()
    sig_r, sig_w = os.pipe()
    try:
        os.write(key_w, public)
        os.close(key_w)
        os.write(sig_w, signature)
        os.close(sig_w)
        done = subprocess.run(
            [app.OPENSSL, "dgst", "-sha256", "-verify", f"/dev/fd/{key_r}", "-signature", f"/dev/fd/{sig_r}"],
            input=signing_input.encode(),
            capture_output=True,
            pass_fds=(key_r, sig_r),
        )
    finally:
        os.close(key_r)
        os.close(sig_r)
    return done.returncode == 0


def unpad(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


class ManifestTest(unittest.TestCase):
    def test_app_is_private_without_webhook_or_events(self) -> None:
        manifest = app.build_manifest("claude", "n", "http://127.0.0.1:1/callback")
        self.assertIs(manifest["public"], False)
        self.assertIs(manifest["hook_attributes"]["active"], False)
        self.assertEqual(manifest["default_events"], [])
        self.assertEqual(manifest["redirect_url"], "http://127.0.0.1:1/callback")

    def test_permissions_are_the_declared_set(self) -> None:
        manifest = app.build_manifest("codex", "n", "http://127.0.0.1:1/callback")
        self.assertEqual(
            manifest["default_permissions"],
            {"contents": "write", "issues": "write", "metadata": "read", "pull_requests": "write"},
        )

    def test_description_says_the_app_is_unofficial(self) -> None:
        self.assertIn("independent of Anthropic", app.build_manifest("claude", "n", "u")["description"])
        self.assertIn("independent of OpenAI", app.build_manifest("codex", "n", "u")["description"])

    def test_default_names_fit_githubs_limit(self) -> None:
        for agent in app.AGENTS.values():
            self.assertRegex(agent["name"], app._APP_NAME)

    def test_start_page_posts_to_github_and_escapes_the_manifest(self) -> None:
        page = app.start_page({"name": "a\"><script>x</script>"}, "st&ate")
        self.assertIn("action=\"https://github.com/settings/apps/new?state=st%26ate\"", page)
        self.assertNotIn("<script>x</script>", page)
        self.assertIn("method=\"post\"", page)


class HttpTest(unittest.TestCase):
    def test_redirects_are_refused(self) -> None:
        req = urllib.request.Request("https://api.github.com/app", headers={"Authorization": "Bearer secret"})
        for target in ("https://evil.example/", "http://api.github.com/app"):
            self.assertIsNone(app._NoRedirect().redirect_request(req, None, 302, "Found", {}, target))

    def test_error_status_becomes_one_line_without_a_chained_exception(self) -> None:
        github = FakeGitHub()
        github.on("GET", r"/x", lambda m, b: (422, {"message": "Validation Failed", "errors": [{"field": "body"}]}))
        with self.assertRaises(app.ApiError) as caught:
            app.github_call("GET", "/x", bearer="SECRET-BEARER", explain=True, opener=github)
        self.assertEqual(caught.exception.status, 422)
        self.assertIn("Validation Failed", str(caught.exception))
        self.assertNotIn("SECRET-BEARER", str(caught.exception))
        self.assertIsNone(caught.exception.__cause__)
        self.assertTrue(caught.exception.__suppress_context__)

    def test_githubs_text_is_left_out_unless_asked_for(self) -> None:
        github = FakeGitHub()
        github.on("GET", r"/x", lambda m, b: (403, {"message": "detail from GitHub"}))
        with self.assertRaises(app.ApiError) as caught:
            app.github_call("GET", "/x", label="the lookup", opener=github)
        self.assertEqual(str(caught.exception), "GitHub answered HTTP 403 for the lookup")

    def test_an_error_that_repeats_the_credential_is_dropped(self) -> None:
        github = FakeGitHub()
        github.on("GET", r"/a", lambda m, b: (422, {"message": f"bad token {TOKEN}"}))
        github.on("GET", r"/b", lambda m, b: (422, {"message": "x", "errors": [{"value": TOKEN}]}))
        for path in ("/a", "/b"):
            with self.assertRaises(app.ApiError) as caught:
                app.github_call("GET", path, bearer=TOKEN, explain=True, opener=github)
            self.assertEqual(str(caught.exception), f"GitHub answered HTTP 422 for GET {path}")
            self.assertEqual(caught.exception.message, "")

    def test_error_text_stays_on_one_line(self) -> None:
        github = FakeGitHub()
        github.on("GET", r"/x", lambda m, b: (422, {"message": "first\nsecond\r\n\x1b[31mthird"}))
        with self.assertRaises(app.ApiError) as caught:
            app.github_call("GET", "/x", bearer=TOKEN, explain=True, opener=github)
        self.assertNotRegex(str(caught.exception), r"[\n\r\x1b]")
        self.assertIn("first second", str(caught.exception))

    def test_network_failures_and_bad_json_become_app_errors(self) -> None:
        def unreachable(req: Any, timeout: Any = None) -> Any:
            raise urllib.error.URLError("https://api.github.com/secret-path refused")

        def timed_out(req: Any, timeout: Any = None) -> Any:
            raise TimeoutError("timed out")

        class NotJson(FakeResponse):
            def read(self) -> bytes:
                return b"<html>"

        for opener in (unreachable, timed_out, lambda req, timeout=None: NotJson(200, None)):
            with self.assertRaises(app.AppError) as caught:
                app.github_call("GET", "/x", label="the lookup", opener=opener)
            self.assertNotIn("secret-path", str(caught.exception))

    def test_body_is_sent_as_json(self) -> None:
        github = FakeGitHub()
        github.on("POST", r"/x", lambda m, b: (201, {"ok": True}))
        self.assertEqual(app.github_call("POST", "/x", body={"a": 1}, opener=github), {"ok": True})
        self.assertEqual(github.requests[0]["body"], {"a": 1})
        self.assertEqual(github.requests[0]["content_type"], "application/json")

    def test_serialised_bytes_are_sent_unchanged(self) -> None:
        github = FakeGitHub()
        github.on("POST", r"/x", lambda m, b: (201, {"ok": True}))
        raw = '{ "b" :  "한글",\n "a": 1 }'.encode("utf-8")
        self.assertEqual(app.github_call("POST", "/x", data=raw, opener=github), {"ok": True})
        self.assertEqual(github.requests[0]["raw"], raw)
        self.assertEqual(github.requests[0]["content_type"], "application/json")

    def test_a_body_given_twice_is_refused_before_any_request(self) -> None:
        github = FakeGitHub()
        with self.assertRaises(app.AppError):
            app.github_call("POST", "/x", body={"a": 1}, data=b'{"a": 2}', opener=github)
        self.assertEqual(github.requests, [])


class ExchangeTest(unittest.TestCase):
    def test_exchange_posts_the_code_and_keeps_only_what_is_needed(self) -> None:
        github = FakeGitHub().with_app()
        kept = app.exchange_code(CODE, github)
        self.assertEqual(github.requests[0]["path"], f"/app-manifests/{CODE}/conversions")
        self.assertIsNone(github.requests[0]["auth"])
        self.assertEqual(sorted(kept), ["html_url", "id", "name", "owner", "pem", "slug"])

    def test_codes_with_an_unexpected_form_are_refused_before_any_request(self) -> None:
        github = FakeGitHub().with_app()
        for code in ("", "short", "a/../../b" * 3, "１２３４５６７８９０", "x" * 201, "abc def ghi jkl"):
            with self.assertRaises(app.AppError):
                app.exchange_code(code, github)
        self.assertEqual(github.requests, [])

    def test_an_app_of_another_account_is_refused(self) -> None:
        github = FakeGitHub().with_app(app_answer(owner={"login": "someone-else"}))
        with self.assertRaises(app.AppError) as caught:
            app.exchange_code(CODE, github)
        self.assertIn("another account", str(caught.exception))

    def test_answers_with_wrong_types_are_refused(self) -> None:
        for changes in (
            {"id": "4242"},
            {"id": True},
            {"id": 0},
            {"slug": "Has Spaces"},
            {"name": ""},
            {"html_url": "http://github.com/apps/x"},
            {"owner": None},
            {"pem": None},
            {"pem": "not a key"},
        ):
            with self.assertRaises(app.AppError, msg=str(changes)):
                app.exchange_code(CODE, FakeGitHub().with_app(app_answer(**changes)))
        with self.assertRaises(app.AppError):
            app.checked_app(["not", "an", "object"], need_pem=False)

    def test_error_does_not_show_the_code(self) -> None:
        with self.assertRaises(app.ApiError) as caught:
            app.exchange_code(CODE, FakeGitHub())
        self.assertNotIn(CODE, str(caught.exception))


class KeychainTest(ConfigCase):
    def test_key_round_trips_and_stays_off_every_command_line(self) -> None:
        app.keychain_store("claude", 4242, test_key(), self.keychain)
        self.assertEqual(app.keychain_load("claude", 4242, self.keychain), test_key())
        packed = base64.b64encode(test_key().encode()).decode()
        self.assertNotIn(packed, self.keychain.argv_text())
        self.assertNotIn("PRIVATE KEY", self.keychain.argv_text())

    def test_agents_and_apps_get_separate_entries(self) -> None:
        app.keychain_store("claude", 1, test_key(), self.keychain)
        app.keychain_store("codex", 2, test_key(), self.keychain)
        self.assertEqual(len(self.keychain.items), 2)
        self.assertNotEqual(app.keychain_account("claude", 1), app.keychain_account("claude", 2))

    def test_real_size_key_fits_the_line_limit_and_a_longer_one_is_refused(self) -> None:
        account = app.keychain_account("claude", 4242)
        packed = base64.b64encode(test_key().encode()).decode()
        self.assertLess(len(f"add-generic-password -a {account} -s x -l {account} -w {packed}\n"), app.SECURITY_LINE_LIMIT)
        with self.assertRaises(app.AppError) as caught:
            app.keychain_store("claude", 4242, test_key() * 2, self.keychain)
        self.assertIn("too long", str(caught.exception))
        self.assertEqual(self.keychain.items, {})
        self.assertFalse(any(cmd[1] == "-i" for cmd, _ in self.keychain.calls))

    def test_an_existing_entry_is_never_overwritten(self) -> None:
        app.keychain_store("claude", 4242, test_key(), self.keychain)
        before = dict(self.keychain.items)
        with self.assertRaises(app.AppError):
            app.keychain_store("claude", 4242, test_key().replace("A", "B", 1), self.keychain)
        self.assertEqual(self.keychain.items, before)
        self.assertFalse(any("-U" in kwargs.get("input", "") for _, kwargs in self.keychain.calls))

    def test_a_key_that_reads_back_differently_is_removed(self) -> None:
        self.keychain.corrupt = True
        with self.assertRaises(app.AppError) as caught:
            app.keychain_store("claude", 4242, test_key(), self.keychain)
        self.assertIn("differs", str(caught.exception))
        self.assertEqual(self.keychain.items, {})

    def test_missing_or_foreign_entries_are_errors(self) -> None:
        with self.assertRaises(app.AppError):
            app.keychain_load("claude", 4242, self.keychain)
        self.keychain.items[(app.keychain_account("claude", 4242), app.KEYCHAIN_SERVICE)] = "%%% not base64 %%%"
        with self.assertRaises(app.AppError):
            app.keychain_load("claude", 4242, self.keychain)

    def test_a_failed_removal_is_reported_with_the_entry_name(self) -> None:
        app.keychain_store("claude", 4242, test_key(), self.keychain)
        self.keychain.fail_delete = True
        with self.assertRaises(app.AppError) as caught:
            app.keychain_delete("claude", 4242, self.keychain)
        self.assertIn(app.keychain_account("claude", 4242), str(caught.exception))
        self.keychain.fail_delete = False
        app.keychain_delete("claude", 4242, self.keychain)
        app.keychain_delete("claude", 4242, self.keychain)  # already gone: not an error
        self.assertEqual(self.keychain.items, {})

    def test_a_lookup_that_fails_is_not_taken_for_an_absent_entry(self) -> None:
        app.keychain_store("claude", 4242, test_key(), self.keychain)
        before = dict(self.keychain.items)
        self.keychain.fail_query = True
        for action in (app.keychain_has, app.keychain_load):
            with self.assertRaises(app.AppError) as caught:
                action("claude", 4242, self.keychain)
            self.assertIn(app.keychain_account("claude", 4242), str(caught.exception))
        with self.assertRaises(app.AppError):
            app.keychain_store("claude", 4242, test_key(), self.keychain)
        self.assertEqual(self.keychain.items, before)

    def test_a_hanging_command_becomes_an_app_error(self) -> None:
        def hang(cmd: list[str], **kwargs: Any) -> Any:
            raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

        with self.assertRaises(app.AppError):
            app.keychain_has("claude", 4242, hang)

    @unittest.skipUnless(os.environ.get("ASF_TEST_KEYCHAIN") == "1", "touches the login Keychain; opt in")
    def test_real_keychain_round_trip(self) -> None:
        app_id = 900000000 + int(time.time()) % 1000000
        self.assertFalse(app.keychain_has("claude", app_id), "an entry with this name exists; it was left alone")
        try:
            app.keychain_store("claude", app_id, test_key())
            self.assertTrue(app.keychain_has("claude", app_id))
            self.assertEqual(app.keychain_load("claude", app_id), test_key())
            with self.assertRaises(app.AppError):
                app.keychain_store("claude", app_id, test_key())
        finally:
            app.keychain_delete("claude", app_id)
        self.assertFalse(app.keychain_has("claude", app_id))


class MetadataTest(ConfigCase):
    def setUp(self) -> None:
        super().setUp()
        # These tests start where no directory is there yet.
        (app.config_dir() / app.ALLOWED_FILE).unlink()
        app.config_dir().rmdir()

    def test_only_public_fields_are_written_for_this_user_only(self) -> None:
        path = app.save_metadata("claude", app.checked_app(app_answer(), need_pem=True))
        text = path.read_text()
        self.assertEqual(sorted(json.loads(text)), ["html_url", "id", "name", "owner", "slug"])
        for secret in ("PRIVATE KEY", "CLIENT-SECRET-VALUE", "WEBHOOK-SECRET-VALUE"):
            self.assertNotIn(secret, text)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
        self.assertEqual([p.name for p in path.parent.iterdir()], ["claude.json"])

    def test_a_directory_that_is_already_there_keeps_its_permissions(self) -> None:
        directory = app.config_dir()
        directory.mkdir(parents=True)
        os.chmod(directory, 0o755)
        app.save_metadata("claude", app.checked_app(app_answer(), need_pem=False))
        self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o755)
        self.assertEqual(app.load_metadata("claude")["id"], 4242)

    def test_a_directory_others_can_write_to_is_refused_unchanged(self) -> None:
        directory = app.config_dir()
        directory.mkdir(parents=True)
        os.chmod(directory, 0o777)
        with self.assertRaises(app.AppError):
            app.save_metadata("claude", app.checked_app(app_answer(), need_pem=False))
        self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o777)
        self.assertEqual(list(directory.iterdir()), [])

    def test_a_second_save_keeps_the_first_file(self) -> None:
        app.save_metadata("claude", app.checked_app(app_answer(), need_pem=False))
        with self.assertRaises(app.AppError) as caught:
            app.save_metadata("claude", app.checked_app(app_answer(id=999), need_pem=False))
        self.assertIn("already exists", str(caught.exception))
        self.assertEqual(app.load_metadata("claude")["id"], 4242)
        self.assertEqual([p.name for p in app.config_dir().iterdir()], ["claude.json"])

    def test_round_trip_checks_the_owner_again(self) -> None:
        app.save_metadata("claude", app.checked_app(app_answer(), need_pem=False))
        self.assertEqual(app.load_metadata("claude")["id"], 4242)
        path = app.metadata_path("claude")
        path.write_text(json.dumps({**json.loads(path.read_text()), "owner": "someone-else"}))
        with self.assertRaises(app.AppError):
            app.load_metadata("claude")

    def test_symbolic_links_are_refused(self) -> None:
        directory = app.config_dir()
        directory.mkdir(parents=True)
        target = self.tmp / "elsewhere.json"
        target.write_text("{}")
        os.symlink(target, directory / "claude.json")
        with self.assertRaises(app.AppError):
            app.save_metadata("claude", app.checked_app(app_answer(), need_pem=False))
        with self.assertRaises(app.AppError):
            app.load_metadata("claude")
        self.assertEqual(target.read_text(), "{}")
        self.assertTrue(app.is_registered("claude"))

    def test_missing_and_broken_files_are_errors(self) -> None:
        with self.assertRaises(app.AppError):
            app.load_metadata("claude")
        app.config_dir().mkdir(parents=True)
        app.metadata_path("claude").write_text("{not json")
        with self.assertRaises(app.AppError):
            app.load_metadata("claude")


class JwtTest(unittest.TestCase):
    def test_claims_identify_the_app_for_nine_minutes(self) -> None:
        header, claims, _ = app.make_jwt(4242, test_key(), now=1_000_000).split(".")
        self.assertEqual(json.loads(unpad(header)), {"alg": "RS256", "typ": "JWT"})
        self.assertEqual(json.loads(unpad(claims)), {"iat": 999_940, "exp": 1_000_540, "iss": "4242"})

    def test_signature_verifies_with_the_public_key(self) -> None:
        header, claims, signature = app.make_jwt(4242, test_key()).split(".")
        self.assertTrue(verify_signature(test_key(), f"{header}.{claims}", unpad(signature)))
        self.assertFalse(verify_signature(test_key(), f"{header}.{claims}x", unpad(signature)))

    def test_nothing_is_written_to_disk_and_the_key_stays_off_the_command_line(self) -> None:
        keychain = FakeKeychain()
        with mock.patch("tempfile.mkstemp", side_effect=AssertionError("no temporary file")), mock.patch(
            "tempfile.NamedTemporaryFile", side_effect=AssertionError("no temporary file")
        ):
            app.make_jwt(4242, test_key(), runner=keychain)
        cmd, kwargs = keychain.calls[0]
        self.assertEqual(cmd[:5], [app.OPENSSL, "dgst", "-sha256", "-sign", "/dev/stdin"])
        self.assertNotIn("PRIVATE KEY", " ".join(cmd))
        self.assertEqual(kwargs["input"], test_key().encode())

    def test_a_key_openssl_rejects_is_an_app_error(self) -> None:
        with self.assertRaises(app.AppError):
            app.make_jwt(4242, "-----BEGIN RSA " + "PRIVATE KEY-----\nnope\n-----END RSA " + "PRIVATE KEY-----\n")


class TokenTest(ConfigCase):
    def test_token_is_limited_to_the_one_repository_and_the_declared_permissions(self) -> None:
        self.install_app()
        github = FakeGitHub().with_app()
        asked = {"issues": "write", "metadata": "read"}
        self.assertEqual(app.installation_token("claude", github, self.keychain, permissions=asked), TOKEN)
        request = github.sent("POST", r"/app/installations/77/access_tokens")[0]
        self.assertEqual(request["body"], {"repositories": [REPO_NAME], "permissions": {"issues": "write", "metadata": "read"}})
        header, claims, signature = request["auth"].split(" ", 1)[1].split(".")
        self.assertTrue(verify_signature(test_key(), f"{header}.{claims}", unpad(signature)))

    def test_an_installation_on_every_repository_is_refused(self) -> None:
        self.install_app()
        github = FakeGitHub().with_app()
        github.selection = "all"
        with self.assertRaises(app.AppError) as caught:
            app.installation_token("claude", github, self.keychain, permissions=READ)
        self.assertIn("every repository", str(caught.exception))
        self.assertEqual(github.sent("POST", r"/app/installations/.*"), [])

    def test_missing_installation_and_missing_token_are_errors(self) -> None:
        self.install_app()
        github = FakeGitHub().with_app()
        github.installed = False
        with self.assertRaises(app.AppError):
            app.installation_token("claude", github, self.keychain, permissions=READ)
        empty = FakeGitHub()
        empty.on("GET", rf"/repos/{app.REPO}/installation", lambda m, b: (200, {"id": 77, "repository_selection": "selected"}))
        empty.on("POST", r"/app/installations/77/access_tokens", lambda m, b: (201, {"token": ""}))
        with self.assertRaises(app.AppError):
            app.installation_token("claude", empty, self.keychain, permissions=READ)

    def test_unregistered_agent_is_an_error(self) -> None:
        with self.assertRaises(app.AppError):
            app.installation_token("codex", FakeGitHub().with_app(), self.keychain, permissions=READ)


class ServerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.flow = app._Flow({"name": "x"}, "S" * 32, "N" * 22, 0)
        self.server = app._LocalServer(("127.0.0.1", 0), app.make_handler(self.flow))
        self.port = self.server.server_address[1]
        self.flow.host = f"127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)

    def get(self, path: str, host: Optional[str] = None) -> tuple[http.client.HTTPResponse, str]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.putrequest("GET", path, skip_host=True)
        conn.putheader("Host", self.flow.host if host is None else host)
        conn.endheaders()
        resp = conn.getresponse()
        body = resp.read().decode("utf-8")
        conn.close()
        return resp, body

    def start(self) -> None:
        self.assertEqual(self.get(f"/start/{self.flow.nonce}")[0].status, 200)

    def callback(self, **params: Any) -> int:
        return self.get("/callback?" + urllib.parse.urlencode(params, doseq=True))[0].status

    def test_other_host_names_are_refused(self) -> None:
        for host in ("evil.example", f"localhost:{self.port}", f"127.0.0.1:{self.port + 1}", ""):
            resp, body = self.get(f"/start/{self.flow.nonce}", host=host)
            self.assertEqual(resp.status, 400, host)
            self.assertNotIn(self.flow.state, body)
        self.assertFalse(self.flow.started)

    def test_start_page_needs_the_nonce_and_is_served_once(self) -> None:
        for path in ("/", "/start/", "/start/wrong", f"/start/{self.flow.nonce}x"):
            resp, body = self.get(path)
            self.assertEqual(resp.status, 404, path)
            self.assertNotIn(self.flow.state, body)
        resp, body = self.get(f"/start/{self.flow.nonce}")
        self.assertEqual(resp.status, 200)
        self.assertIn(self.flow.state, body)
        self.assertEqual(resp.getheader("Cache-Control"), "no-store")
        self.assertEqual(resp.getheader("Referrer-Policy"), "no-referrer")
        resp, body = self.get(f"/start/{self.flow.nonce}")
        self.assertEqual(resp.status, 410)
        self.assertNotIn(self.flow.state, body)

    def test_callback_before_the_start_page_is_ignored(self) -> None:
        self.assertEqual(self.callback(code=CODE, state=self.flow.state), 400)
        self.assertIsNone(self.flow.code)

    def test_wrong_callbacks_are_ignored_and_the_right_one_still_works(self) -> None:
        self.start()
        wrong = (
            {"code": CODE, "state": "wrong"},
            {"code": CODE},
            {"state": self.flow.state},
            {"code": [CODE, CODE], "state": self.flow.state},
            {"code": CODE, "state": [self.flow.state, self.flow.state]},
            {"code": CODE, "state": [self.flow.state, ""]},
            {"code": [CODE, ""], "state": self.flow.state},
            {"code": CODE, "state": "１２３" + self.flow.state},
            {"code": "bad code!", "state": self.flow.state},
            {"code": "１２３４５６７８９０", "state": self.flow.state},
        )
        for params in wrong:
            self.assertEqual(self.callback(**params), 400, params)
            self.assertIsNone(self.flow.code)
        self.assertEqual(self.get("/callback")[0].status, 400)
        resp, body = self.get("/callback?" + urllib.parse.urlencode({"code": CODE, "state": self.flow.state}))
        self.assertEqual(resp.status, 200)
        self.assertEqual(self.flow.code, CODE)
        self.assertNotIn(CODE, body)
        self.assertNotIn("Done", body)

    def test_a_callback_after_the_deadline_is_not_taken(self) -> None:
        self.start()
        self.flow.deadline = time.monotonic() - 1
        status: Optional[int]
        with contextlib.redirect_stderr(io.StringIO()):
            try:
                status = self.callback(code=CODE, state=self.flow.state)
            except (OSError, http.client.HTTPException):
                status = None  # the connection was cut before an answer went out
        self.assertIn(status, (None, 400))
        self.assertIsNone(self.flow.code)

    def test_first_valid_code_is_kept(self) -> None:
        self.start()
        self.callback(code=CODE, state=self.flow.state)
        self.callback(code="f" * 40, state=self.flow.state)
        self.assertEqual(self.flow.code, CODE)


class RegisterTest(ConfigCase):
    def setUp(self) -> None:
        super().setUp()
        self.github = FakeGitHub().with_app()
        self.github.installed = False
        self.opened: list[str] = []

    def browser(self, complete: bool = True, install: bool = True) -> Callable[[str], bool]:
        def visit(url: str) -> None:
            parts = urllib.parse.urlsplit(url)
            if parts.hostname != "127.0.0.1":
                self.github.installed = install
                return
            if not complete:
                return
            conn = http.client.HTTPConnection("127.0.0.1", parts.port, timeout=5)
            conn.request("GET", parts.path)
            page = html.unescape(conn.getresponse().read().decode("utf-8"))
            conn.close()
            state = re.search(r"state=([A-Za-z0-9_-]+)", page).group(1)  # type: ignore[union-attr]
            conn = http.client.HTTPConnection("127.0.0.1", parts.port, timeout=5)
            conn.request("GET", f"/callback?code={CODE}&state={state}")
            conn.getresponse().read()
            conn.close()

        def opener(url: str) -> bool:
            self.opened.append(url)
            threading.Thread(target=visit, args=(url,), daemon=True).start()
            return True

        return opener

    def run_register(self, timeout: float = 10, **kwargs: Any) -> tuple[Any, str]:
        err = io.StringIO()
        options: dict[str, Any] = {"opener": self.github, "runner": self.keychain, "sleeper": lambda s: time.sleep(0.01)}
        options.update(kwargs)
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(err):
            try:
                result = app.register("claude", "binaryloader-asf-claude", 0, True, timeout, **options)
            except app.AppError as failure:
                result = failure
        return result, err.getvalue()

    def assert_no_secret(self, *texts: str) -> None:
        for text in texts:
            for secret in ("PRIVATE KEY", "CLIENT-SECRET-VALUE", "WEBHOOK-SECRET-VALUE", CODE, TOKEN):
                self.assertNotIn(secret, text)

    def test_owner_creates_and_installs_the_app(self) -> None:
        result, printed = self.run_register(browser=self.browser())
        self.assertEqual(
            result,
            {
                "agent": "claude",
                "id": 4242,
                "slug": "binaryloader-asf-claude",
                "name": "binaryloader-asf-claude",
                "html_url": "https://github.com/apps/binaryloader-asf-claude",
                "installed": True,
                "repository_selection": "selected",
            },
        )
        self.assertEqual(app.keychain_load("claude", 4242, self.keychain), test_key())
        self.assertEqual(app.load_metadata("claude")["slug"], "binaryloader-asf-claude")
        self.assertEqual(self.opened[1], "https://github.com/apps/binaryloader-asf-claude/installations/new")
        self.assert_no_secret(printed, json.dumps(result), app.metadata_path("claude").read_text())
        self.assertNotIn("/start/", printed)
        manifest = self.github.sent("GET", r"/app")
        self.assertEqual(len(manifest), 1)

    def test_second_registration_is_refused_before_anything_starts(self) -> None:
        self.run_register(browser=self.browser())
        before = (len(self.opened), len(self.github.requests), dict(self.keychain.items))
        result, _ = self.run_register(browser=self.browser())
        self.assertIsInstance(result, app.AppError)
        self.assertIn("already registered", str(result))
        self.assertEqual((len(self.opened), len(self.github.requests), dict(self.keychain.items)), before)

    def test_app_of_another_account_saves_nothing(self) -> None:
        self.github = FakeGitHub().with_app(app_answer(owner={"login": "someone-else"}))
        result, printed = self.run_register(browser=self.browser())
        self.assertIsInstance(result, app.AppError)
        self.assertEqual(self.keychain.items, {})
        self.assertFalse(app.is_registered("claude"))
        self.assert_no_secret(printed, str(result))

    def test_failure_after_the_key_is_stored_removes_it_and_names_the_app(self) -> None:
        with mock.patch.object(app, "save_metadata", side_effect=app.AppError("could not write the app's metadata file")):
            result, printed = self.run_register(browser=self.browser())
        self.assertIsInstance(result, app.AppError)
        self.assertIn("id 4242", str(result))
        self.assertIn("https://github.com/apps/binaryloader-asf-claude", str(result))
        self.assertEqual(self.keychain.items, {})
        self.assertFalse(app.is_registered("claude"))
        self.assert_no_secret(printed, str(result))

    def test_cleanup_failure_does_not_hide_the_first_error(self) -> None:
        self.keychain.fail_delete = True
        with mock.patch.object(app, "save_metadata", side_effect=app.AppError("could not write the app's metadata file")):
            result, printed = self.run_register(browser=self.browser())
        self.assertIsInstance(result, app.AppError)
        self.assertIn("could not write the app's metadata file", str(result))
        self.assertIn("id 4242", str(result))
        self.assertIn(f"warning: could not remove the Keychain entry '{app.keychain_account('claude', 4242)}'", printed)
        self.assert_no_secret(printed, str(result))

    def test_interrupt_before_the_metadata_is_written_removes_the_key(self) -> None:
        for failure in (KeyboardInterrupt(), RuntimeError("boom")):
            err = io.StringIO()
            with mock.patch.object(app, "save_metadata", side_effect=failure), contextlib.redirect_stderr(err):
                with self.assertRaises(type(failure)):
                    app.register(
                        "claude", "binaryloader-asf-claude", 0, True, 10,
                        opener=self.github, runner=self.keychain, browser=self.browser(),
                    )
            self.assertEqual(self.keychain.items, {})
            self.assertFalse(app.is_registered("claude"))
            self.assertIn("id 4242", err.getvalue())
            self.assert_no_secret(err.getvalue())

    def other_entry(self) -> tuple[tuple[str, str], str]:
        key = (app.keychain_account("claude", 4242), app.KEYCHAIN_SERVICE)
        value = base64.b64encode(b"a key that was here before").decode()
        self.keychain.items[key] = value
        return key, value

    def test_an_entry_that_was_there_before_survives_a_failed_registration(self) -> None:
        key, value = self.other_entry()
        result, printed = self.run_register(browser=self.browser())
        self.assertIsInstance(result, app.AppError)
        self.assertIn("already in the Keychain", str(result))
        self.assertEqual(self.keychain.items, {key: value})
        self.assertNotIn("warning", printed)
        self.assertFalse(app.is_registered("claude"))

    def test_an_entry_the_first_lookup_missed_is_left_alone(self) -> None:
        key, value = self.other_entry()
        self.keychain.hide_once = True
        result, printed = self.run_register(browser=self.browser())
        self.assertIsInstance(result, app.AppError)
        self.assertIn("refused to store", str(result))
        self.assertEqual(self.keychain.items, {key: value})
        self.assertFalse(app.is_registered("claude"))

    def same_key_entry(self) -> tuple[tuple[str, str], str]:
        key = (app.keychain_account("claude", 4242), app.KEYCHAIN_SERVICE)
        value = base64.b64encode(test_key().encode("utf-8")).decode("ascii")
        self.keychain.items[key] = value
        return key, value

    def test_an_earlier_entry_with_the_very_same_key_survives(self) -> None:
        key, value = self.same_key_entry()
        result, printed = self.run_register(browser=self.browser())
        self.assertIsInstance(result, app.AppError)
        self.assertIn("already in the Keychain", str(result))
        self.assertEqual(self.keychain.items, {key: value})
        self.assertNotIn("warning", printed)

    def test_the_very_same_key_survives_when_the_first_lookup_missed_it(self) -> None:
        key, value = self.same_key_entry()
        self.keychain.hide_once = True
        result, _ = self.run_register(browser=self.browser())
        self.assertIsInstance(result, app.AppError)
        self.assertIn("refused to store", str(result))
        self.assertEqual(self.keychain.items, {key: value})

    def test_an_unsafe_directory_is_refused_before_anything_starts(self) -> None:
        directory = app.config_dir()
        os.chmod(directory, 0o777)
        result, _ = self.run_register(browser=self.browser())
        self.assertIsInstance(result, app.AppError)
        self.assertEqual((self.opened, self.github.requests, self.keychain.items), ([], [], {}))
        self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o777)

    def test_a_registration_that_is_running_blocks_a_second_one(self) -> None:
        with app.registration_lock(app.prepare_config_dir()):
            result, _ = self.run_register(browser=self.browser())
        self.assertIsInstance(result, app.AppError)
        self.assertIn("another registration is running", str(result))
        self.assertEqual((self.opened, self.github.requests), ([], []))
        # The lock goes away with the registration that held it.
        result, _ = self.run_register(browser=self.browser())
        self.assertIs(result["installed"], True)

    def test_metadata_that_appeared_meanwhile_is_kept_and_the_new_key_removed(self) -> None:
        earlier = app.checked_app(app_answer(id=999), need_pem=False)
        real = app.save_metadata

        def racing(agent: str, data: Any) -> Path:
            real(agent, earlier)  # another registration got there first
            return real(agent, data)

        with mock.patch.object(app, "save_metadata", side_effect=racing):
            result, _ = self.run_register(browser=self.browser())
        self.assertIsInstance(result, app.AppError)
        self.assertIn("already exists", str(result))
        self.assertIn("id 4242", str(result))
        self.assertEqual(app.load_metadata("claude")["id"], 999)
        self.assertEqual(self.keychain.items, {})

    def test_interrupt_right_after_the_key_went_in_removes_it(self) -> None:
        self.keychain.interrupt_on_load = True
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(KeyboardInterrupt):
            app.register(
                "claude", "binaryloader-asf-claude", 0, True, 10,
                opener=self.github, runner=self.keychain, browser=self.browser(),
            )
        self.assertEqual(self.keychain.items, {})
        self.assertIn("id 4242", err.getvalue())

    def interrupted_register(self) -> str:
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(KeyboardInterrupt):
            app.register(
                "claude", "binaryloader-asf-claude", 0, True, 10,
                opener=self.github, runner=self.keychain, browser=self.browser(),
            )
        return err.getvalue()

    def test_interrupt_once_the_metadata_is_in_place_keeps_the_key_with_it(self) -> None:
        real = os.unlink
        hit: list[str] = []

        def interrupted(path: Any, *args: Any, **kwargs: Any) -> None:
            if not hit and str(path).endswith(".tmp"):
                hit.append(str(path))
                raise KeyboardInterrupt()
            real(path, *args, **kwargs)

        with mock.patch.object(app.os, "unlink", side_effect=interrupted):
            printed = self.interrupted_register()
        self.assertEqual(len(hit), 1)
        self.assertEqual(app.load_metadata("claude")["id"], 4242)
        self.assertEqual(app.keychain_load("claude", 4242, self.keychain), test_key())
        self.assertIn("its metadata was saved", printed)
        self.assertNotIn("delete it", printed)
        report = app.status("claude", self.github, self.keychain)
        self.assertTrue(report["registered"] and report["key_in_keychain"])
        self.assert_no_secret(printed)

    def test_interrupt_between_the_saved_file_and_the_return_keeps_the_key(self) -> None:
        real = app.save_metadata

        def saved_then_interrupted(agent: str, data: Any) -> Path:
            real(agent, data)
            raise KeyboardInterrupt()

        with mock.patch.object(app, "save_metadata", side_effect=saved_then_interrupted):
            printed = self.interrupted_register()
        self.assertEqual(app.load_metadata("claude")["id"], 4242)
        self.assertEqual(app.keychain_load("claude", 4242, self.keychain), test_key())
        self.assertNotIn("delete it", printed)

    def unreadable_metadata(self, kind: str, failure: BaseException) -> Callable[..., Path]:
        def spoil(agent: str, data: Any) -> Path:
            path = app.metadata_path(agent)
            app.prepare_config_dir()
            path.write_bytes(b"\xff\xfe\x00" if kind == "not utf-8" else b"not json")
            if kind == "no permission":
                path.chmod(0)
            raise failure

        return spoil

    def assert_key_kept_without_delete_advice(self, text: str) -> None:
        self.assertEqual(app.keychain_load("claude", 4242, self.keychain), test_key())
        self.assertIn(app.keychain_account("claude", 4242), text)
        self.assertIn("left in place", text)
        self.assertIn("id 4242", text)
        self.assertNotIn("delete it", text)
        self.assert_no_secret(text)

    def reset_registration(self) -> None:
        path = app.metadata_path("claude")
        path.chmod(0o600)
        path.unlink()
        self.keychain.items.clear()

    def test_metadata_that_cannot_be_read_leaves_the_key_and_says_so(self) -> None:
        for kind in ("not json", "not utf-8", "no permission"):
            with self.subTest(kind=kind):
                spoil = self.unreadable_metadata(kind, KeyboardInterrupt())
                with mock.patch.object(app, "save_metadata", side_effect=spoil):
                    printed = self.interrupted_register()
                self.assert_key_kept_without_delete_advice(printed)
                self.reset_registration()

    def test_a_failure_with_unreadable_metadata_gives_no_delete_advice_either(self) -> None:
        for kind in ("not json", "not utf-8", "no permission"):
            with self.subTest(kind=kind):
                spoil = self.unreadable_metadata(kind, app.AppError("could not write the app's metadata file"))
                with mock.patch.object(app, "save_metadata", side_effect=spoil):
                    result, printed = self.run_register(browser=self.browser())
                self.assertIsInstance(result, app.AppError)
                self.assert_key_kept_without_delete_advice(str(result))
                self.assertNotIn("delete it", printed)
                self.reset_registration()

    def test_a_file_whose_presence_cannot_be_checked_keeps_the_key_and_the_interrupt(self) -> None:
        real_save, real_lstat = app.save_metadata, os.lstat
        blocked: list[str] = []

        def saved_then_interrupted(agent: str, data: Any) -> Path:
            real_save(agent, data)
            blocked.append(str(app.metadata_path(agent)))
            raise KeyboardInterrupt()

        def lstat(path: Any, *args: Any, **kwargs: Any) -> Any:
            if str(path) in blocked:
                raise PermissionError(13, "Permission denied")
            return real_lstat(path, *args, **kwargs)

        with mock.patch.object(app, "save_metadata", side_effect=saved_then_interrupted):
            with mock.patch.object(app.os, "lstat", side_effect=lstat):
                printed = self.interrupted_register()
        self.assertEqual(len(blocked), 1)
        self.assert_key_kept_without_delete_advice(printed)
        self.assertEqual(app.load_metadata("claude")["id"], 4242)

    def test_a_keychain_add_that_runs_out_of_time_names_the_entry_and_removes_nothing(self) -> None:
        for moment, entries in (("after", 1), ("before", 0)):
            self.keychain.items.clear()
            self.keychain.add_times_out = moment
            result, printed = self.run_register(browser=self.browser())
            self.assertIsInstance(result, app.AppError)
            self.assertIn(app.keychain_account("claude", 4242), str(result))
            self.assertIn("id 4242", str(result))
            self.assertEqual(len(self.keychain.items), entries)
            self.assertFalse(app.is_registered("claude"))
            self.assertFalse(any("delete-generic-password" in call[0] for call in self.keychain.calls))
            self.assert_no_secret(str(result), printed)

    def test_a_lookup_failure_during_cleanup_is_a_warning(self) -> None:
        def break_keychain(agent: str, data: Any) -> None:
            self.keychain.fail_query = True
            raise app.AppError("could not write the app's metadata file")

        with mock.patch.object(app, "save_metadata", side_effect=break_keychain):
            result, printed = self.run_register(browser=self.browser())
        self.assertIsInstance(result, app.AppError)
        self.assertIn("could not write the app's metadata file", str(result))
        self.assertIn(f"warning: could not look up the Keychain entry '{app.keychain_account('claude', 4242)}'", printed)
        self.assertEqual(len(self.keychain.items), 1)

    def test_key_github_does_not_accept_is_removed(self) -> None:
        self.github.routes.insert(0, ("GET", r"/app", lambda m, b: (401, {"message": "bad signature"})))
        result, _ = self.run_register(browser=self.browser())
        self.assertIsInstance(result, app.AppError)
        self.assertEqual(self.keychain.items, {})
        self.assertFalse(app.is_registered("claude"))

    def test_no_click_times_out_and_saves_nothing(self) -> None:
        started = time.monotonic()
        result, _ = self.run_register(timeout=1.2, browser=self.browser(complete=False))
        self.assertIsInstance(result, app.AppError)
        self.assertIn("timed out", str(result))
        self.assertLess(time.monotonic() - started, 5)
        self.assertEqual(self.github.requests, [])

    def test_a_silent_connection_does_not_outlast_the_deadline(self) -> None:
        held: list[socket.socket] = []

        def stall(url: str) -> bool:
            held.append(socket.create_connection(("127.0.0.1", urllib.parse.urlsplit(url).port), timeout=5))
            return True

        started = time.monotonic()
        with mock.patch.object(app, "REQUEST_TIMEOUT", 0.3):
            result, _ = self.run_register(timeout=1.0, browser=stall)
        for conn in held:
            conn.close()
        self.assertIsInstance(result, app.AppError)
        self.assertLess(time.monotonic() - started, 4)

    def test_a_connection_that_drips_bytes_does_not_outlast_the_deadline(self) -> None:
        stop = threading.Event()

        def drip(url: str) -> bool:
            def feed() -> None:
                try:
                    with socket.create_connection(("127.0.0.1", urllib.parse.urlsplit(url).port), timeout=5) as conn:
                        while not stop.wait(0.05):
                            conn.sendall(b"G")
                except OSError:
                    pass

            threading.Thread(target=feed, daemon=True).start()
            return True

        started = time.monotonic()
        with mock.patch.object(app, "REQUEST_TIMEOUT", 0.3), mock.patch.object(app, "REQUEST_TOTAL", 0.4):
            result, _ = self.run_register(timeout=1.0, browser=drip)
        stop.set()
        self.assertIsInstance(result, app.AppError)
        self.assertIn("timed out", str(result))
        self.assertLess(time.monotonic() - started, 4)
        self.assertEqual(self.github.requests, [])

    def test_missing_installation_is_reported(self) -> None:
        result, _ = self.run_register(timeout=3, browser=self.browser(install=False))
        self.assertIs(result["installed"], False)
        self.assertIsNone(result["repository_selection"])
        self.assertTrue(app.is_registered("claude"))

    def test_unusual_app_names_are_refused_before_anything_starts(self) -> None:
        for name in ("", "x" * 35, "na<me", "-leading"):
            err = io.StringIO()
            with contextlib.redirect_stderr(err), self.assertRaises(app.AppError):
                app.register("claude", name, 0, True, 5, browser=self.browser())
        self.assertEqual(self.opened, [])


class MetadataStateTest(ConfigCase):
    """Only a file known to be absent, or one that names another app, is not ours."""

    def test_each_state(self) -> None:
        self.assertEqual(app._metadata_state("claude", 4242), "not-ours")
        self.install_app()
        mine = app.load_metadata("claude")["id"]
        self.assertEqual(app._metadata_state("claude", mine), "ours")
        self.assertEqual(app._metadata_state("claude", mine + 1), "not-ours")
        path = app.metadata_path("claude")
        for spoiled in (b"not json", b"\xff\xfe\x00", b"[]"):
            path.write_bytes(spoiled)
            self.assertEqual(app._metadata_state("claude", mine), "unknown")
        with mock.patch.object(app.os, "lstat", side_effect=PermissionError(13, "Permission denied")):
            self.assertEqual(app._metadata_state("claude", mine), "unknown")

    def test_metadata_that_is_not_utf8_is_one_safe_line(self) -> None:
        self.install_app()
        app.metadata_path("claude").write_bytes(b"\xff\xfe\x00")
        with self.assertRaisesRegex(app.AppError, "not UTF-8"):
            app.load_metadata("claude")


class TimeoutKindTest(unittest.TestCase):
    """A request that ran out of time is told apart from every other failure."""

    def call(self, failure: BaseException) -> None:
        def opener(req: urllib.request.Request, timeout: Optional[float] = None) -> FakeResponse:
            raise failure

        app.github_call("GET", f"/repos/{app.REPO}", opener=opener)

    def test_timeouts_in_every_shape_urllib_gives_them(self) -> None:
        for failure in (
            socket.timeout("timed out"),
            TimeoutError("timed out"),
            urllib.error.URLError(socket.timeout("timed out")),
            urllib.error.URLError(TimeoutError("timed out")),
        ):
            with self.assertRaises(app.RequestTimeout):
                self.call(failure)

    def test_other_network_failures_are_not_timeouts(self) -> None:
        for failure in (
            ConnectionRefusedError("refused"),
            urllib.error.URLError(ConnectionRefusedError("refused")),
            urllib.error.URLError("name not known"),
            http.client.RemoteDisconnected("closed"),
        ):
            with self.assertRaises(app.AppError) as caught:
                self.call(failure)
            self.assertNotIsInstance(caught.exception, app.RequestTimeout)
            self.assertIn("could not reach GitHub", str(caught.exception))


class InstallationWaitTest(ConfigCase):
    """The wait runs on a clock the test moves, so no real time passes."""

    def setUp(self) -> None:
        super().setUp()
        self.install_app()
        self.github = FakeGitHub().with_app()
        self.now = 0.0
        self.timeouts: list[Optional[float]] = []
        self.slept: list[float] = []

    def opener(self, req: urllib.request.Request, timeout: Optional[float] = None) -> FakeResponse:
        self.timeouts.append(timeout)
        return self.github(req, timeout)

    def sleeper(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds

    def wait(self, deadline: float, opener: Optional[Callable[..., Any]] = None) -> Optional[dict[str, Any]]:
        return app.wait_for_installation(
            "claude", deadline, opener or self.opener, self.keychain, self.sleeper, lambda: self.now
        )

    def test_nothing_is_asked_once_the_deadline_has_passed(self) -> None:
        self.now = 100.0
        before = len(self.keychain.calls)
        self.assertIsNone(self.wait(100.0))
        self.assertEqual(self.github.requests, [])
        self.assertEqual(len(self.keychain.calls), before)

    def test_a_lookup_gets_no_more_time_than_is_left(self) -> None:
        self.now = 97.0
        found = self.wait(100.0)
        self.assertEqual(found["id"], 77)  # type: ignore[index]
        self.assertEqual(self.timeouts, [3.0])
        self.assertEqual(self.slept, [])

    def test_polling_ends_at_the_deadline_without_a_last_lookup(self) -> None:
        self.github.installed = False
        self.assertIsNone(self.wait(7.0))
        self.assertEqual(self.timeouts, [7.0, 4.0, 1.0])
        self.assertEqual(self.slept, [3, 3, 1.0])
        self.assertEqual(self.now, 7.0)

    def silent(self, req: urllib.request.Request, timeout: Optional[float] = None) -> FakeResponse:
        self.timeouts.append(timeout)
        raise socket.timeout("timed out")

    def test_a_lookup_the_deadline_cut_short_counts_as_not_seen(self) -> None:
        self.now = 99.0
        self.assertIsNone(self.wait(100.0, self.silent))
        self.assertEqual(self.timeouts, [1.0])

    def test_a_lookup_that_used_up_the_whole_normal_limit_is_an_error(self) -> None:
        with self.assertRaises(app.RequestTimeout):
            self.wait(1000.0, self.silent)
        self.assertEqual(self.timeouts, [app.HTTP_TIMEOUT])

    def test_other_failures_are_errors_however_little_time_is_left(self) -> None:
        def refused(req: urllib.request.Request, timeout: Optional[float] = None) -> FakeResponse:
            raise ConnectionRefusedError("refused")

        for left in (29.0, 31.0):
            self.now = 100.0 - left
            with self.assertRaises(app.AppError) as caught:
                self.wait(100.0, refused)
            self.assertNotIsInstance(caught.exception, app.RequestTimeout)
        self.github.routes.insert(
            0, ("GET", rf"/repos/{app.REPO}/installation", lambda m, b: (200, {"id": "seventy-seven"}))
        )
        for left in (29.0, 31.0):
            self.now = 100.0 - left
            with self.assertRaisesRegex(app.AppError, "unexpected form"):
                self.wait(100.0)

    def test_a_deadline_that_passes_while_signing_starts_no_lookup(self) -> None:
        def slow(cmd: list[str], **kwargs: Any) -> Any:
            done = self.keychain(cmd, **kwargs)
            self.now += 2.0  # each command of the signing takes two seconds
            return done

        self.now = 99.0
        found = app.wait_for_installation("claude", 100.0, self.opener, slow, self.sleeper, lambda: self.now)
        self.assertIsNone(found)
        self.assertGreater(self.now, 100.0)
        self.assertEqual(self.github.requests, [])

    def test_an_error_answer_from_github_is_never_taken_for_not_installed(self) -> None:
        self.github.routes.insert(
            0, ("GET", rf"/repos/{app.REPO}/installation", lambda m, b: (401, {"message": "Bad credentials"}))
        )
        self.now = 99.0
        with self.assertRaises(app.ApiError):
            self.wait(100.0)


class StatusTest(ConfigCase):
    def test_status_reports_without_secrets(self) -> None:
        self.assertEqual(app.status("claude", FakeGitHub(), self.keychain), {"agent": "claude", "registered": False})
        self.install_app()
        github = FakeGitHub().with_app()
        report = app.status("claude", github, self.keychain)
        self.assertTrue(report["registered"] and report["key_in_keychain"] and report["installed"])
        self.assertEqual(report["repository_selection"], "selected")
        self.assertNotIn("PRIVATE KEY", json.dumps(report))
        github.installed = False
        self.assertIs(app.status("claude", github, self.keychain)["installed"], False)


class ApiTest(ConfigCase):
    def setUp(self) -> None:
        super().setUp()
        self.install_app()
        self.github = FakeGitHub().with_app()
        self.base = f"/repos/{app.REPO}"

    def test_only_paths_of_the_one_repository_are_allowed(self) -> None:
        refused = (
            "/repos/binaryloader/other/issues",
            f"/repos/{app.REPO}-fork/issues",
            f"https://api.github.com{self.base}/issues",
            f"//evil.example{self.base}/issues",
            f"{self.base}/../other/issues",
            f"{self.base}/%2e%2e/other",
            f"{self.base}/issues#frag",
            f"{self.base}/issues?q=a b",
            "/app/installations/77/access_tokens",
            "/user",
            f"{self.base}/actions/runners/registration-token",
            f"{self.base}/actions/secrets/public-key",
            f"{self.base}/keys",
            f"{self.base}/hooks",
        )
        for path in refused:
            with self.assertRaises(app.AppError, msg=path):
                app.api("claude", "GET", path, opener=self.github, runner=self.keychain)
        self.assertEqual(self.github.requests, [])
        self.assertEqual(app.checked_api_path(f"{self.base}/issues?per_page=100&state=all"), f"{self.base}/issues?per_page=100&state=all")
        self.assertEqual(app.checked_api_path(f"{self.base}/git/ref/heads/docs/a-b_c.d"), f"{self.base}/git/ref/heads/docs/a-b_c.d")

    def test_call_runs_as_the_app_and_never_shows_the_token(self) -> None:
        self.github.on("POST", rf"{self.base}/issues/101/comments", lambda m, b: (201, {"id": 9, "body": b["body"]}))
        out = app.api("claude", "POST", f"{self.base}/issues/101/comments", {"body": "안녕"}, self.github, self.keychain)
        self.assertEqual(json.loads(out), {"id": 9, "body": "안녕"})
        self.assertIn("안녕", out)
        request = self.github.sent("POST", rf"{self.base}/issues/101/comments")[0]
        self.assertEqual(request["auth"], f"Bearer {TOKEN}")
        self.assertNotIn(TOKEN, out)

    def test_a_response_that_echoes_the_token_is_withheld(self) -> None:
        self.github.on("GET", rf"{self.base}/issues/7", lambda m, b: (200, {"oops": TOKEN}))
        with self.assertRaises(app.AppError) as caught:
            app.api("claude", "GET", f"{self.base}/issues/7", opener=self.github, runner=self.keychain)
        self.assertNotIn(TOKEN, str(caught.exception))

    def test_githubs_explanation_is_shown_for_refused_calls(self) -> None:
        self.github.on("POST", rf"{self.base}/pulls/1/reviews", lambda m, b: (422, {"message": "Can not approve your own pull request"}))
        with self.assertRaises(app.ApiError) as caught:
            app.api("claude", "POST", f"{self.base}/pulls/1/reviews", {"event": "APPROVE"}, self.github, self.keychain)
        self.assertIn("Can not approve your own pull request", str(caught.exception))
        self.assertNotIn(TOKEN, str(caught.exception))

    def test_empty_answers_and_unknown_methods(self) -> None:
        self.github.on("DELETE", rf"{self.base}/issues/comments/9", lambda m, b: (204, None))
        self.assertEqual(app.api("claude", "DELETE", f"{self.base}/issues/comments/9", opener=self.github, runner=self.keychain), "null")

    def test_serialised_bytes_reach_github_as_they_were_given(self) -> None:
        self.github.on("POST", rf"{self.base}/issues/101/comments", lambda m, b: (201, {"id": 5}))
        raw = '{"body":  "검사한 글"}'.encode("utf-8")
        out = app.api("claude", "POST", f"{self.base}/issues/101/comments", opener=self.github, runner=self.keychain, data=raw)
        self.assertEqual(json.loads(out), {"id": 5})
        self.assertEqual(self.github.sent("POST", r".*/comments")[0]["raw"], raw)
        with self.assertRaises(app.AppError):
            app.api("claude", "TRACE", f"{self.base}/issues", opener=self.github, runner=self.keychain)


GIT = ["git", "-c", "user.name=tester", "-c", "user.email=tester@example.invalid", "-c", "commit.gpgsign=false"]


def git(cwd: Path, *args: str, stdin: Optional[bytes] = None, env: Optional[dict[str, str]] = None) -> str:
    done = subprocess.run([*GIT, "-C", str(cwd), *args], input=stdin, capture_output=True, env=env)
    if done.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {done.stderr.decode()}")
    return done.stdout.decode().strip()


class MirrorGitHub(FakeGitHub):
    """Answers the Git Data API from a bare repository, using real git."""

    def __init__(self, bare: Path) -> None:
        super().__init__()
        self.with_app()
        self.bare = bare
        self.wrong_blob = False
        base = f"/repos/{app.REPO}"
        self.on("GET", rf"{base}/git/ref/heads/(.+)", self.get_ref)
        self.on("POST", rf"{base}/git/blobs", self.post_blob)
        self.on("POST", rf"{base}/git/trees", self.post_tree)
        self.on("POST", rf"{base}/git/commits", self.post_commit)
        self.on("POST", rf"{base}/git/refs", self.post_ref)
        self.on("PATCH", rf"{base}/git/refs/heads/(.+)", self.patch_ref)

    def has(self, ref: str) -> Optional[str]:
        done = subprocess.run(["git", "-C", str(self.bare), "rev-parse", "--verify", "--quiet", ref], capture_output=True)
        return done.stdout.decode().strip() if done.returncode == 0 else None

    def get_ref(self, match: Any, body: Any) -> tuple[int, Any]:
        sha = self.has(f"refs/heads/{match.group(1)}")
        return (200, {"object": {"sha": sha}}) if sha else (404, {"message": "Not Found"})

    def post_blob(self, match: Any, body: Any) -> tuple[int, Any]:
        content = base64.b64decode(body["content"])
        sha = git(self.bare, "hash-object", "-w", "--stdin", stdin=content)
        return 201, {"sha": hashlib.sha1(b"wrong").hexdigest() if self.wrong_blob else sha}

    def post_tree(self, match: Any, body: Any) -> tuple[int, Any]:
        with tempfile.TemporaryDirectory() as holder:
            env = {**os.environ, "GIT_INDEX_FILE": str(Path(holder) / "index")}
            git(self.bare, "read-tree", body["base_tree"], env=env)
            # Mode 0 removes a path. This form needs no work tree, so it works in a bare repository.
            lines = "".join(
                f"{'0' if entry['sha'] is None else entry['mode']} {entry['sha'] or '0' * 40}\t{entry['path']}\0"
                for entry in body["tree"]
            )
            git(self.bare, "update-index", "-z", "--index-info", stdin=lines.encode("utf-8"), env=env)
            return 201, {"sha": git(self.bare, "write-tree", env=env)}

    def post_commit(self, match: Any, body: Any) -> tuple[int, Any]:
        if any(field in body for field in ("author", "committer", "signature")):
            return 422, {"message": "the test expects no author, committer or signature"}
        # The names below are this mirror's own. What GitHub records for such a
        # request is GitHub's decision, and a mirror cannot show it.
        env = {
            **os.environ,
            "GIT_AUTHOR_NAME": "asf-app[bot]",
            "GIT_AUTHOR_EMAIL": "bot@example.invalid",
            "GIT_COMMITTER_NAME": "asf-app[bot]",
            "GIT_COMMITTER_EMAIL": "bot@example.invalid",
        }
        args = ["commit-tree", body["tree"], "-m", body["message"]]
        for parent in body["parents"]:
            args += ["-p", parent]
        return 201, {"sha": git(self.bare, *args, env=env)}

    def post_ref(self, match: Any, body: Any) -> tuple[int, Any]:
        if self.has(body["ref"]):
            return 422, {"message": "Reference already exists"}
        git(self.bare, "update-ref", body["ref"], body["sha"])
        return 201, {"ref": body["ref"]}

    def patch_ref(self, match: Any, body: Any) -> tuple[int, Any]:
        ref = f"refs/heads/{match.group(1)}"
        old = self.has(ref)
        forward = subprocess.run(["git", "-C", str(self.bare), "merge-base", "--is-ancestor", str(old), body["sha"]]).returncode == 0
        if not old or body.get("force") is not False or not forward:
            return 422, {"message": "Update is not a fast forward"}
        git(self.bare, "update-ref", ref, body["sha"])
        return 200, {"ref": ref}


class PushTest(ConfigCase):
    def setUp(self) -> None:
        super().setUp()
        self.install_app()
        self.local = self.tmp / "local"
        self.local.mkdir()
        git(self.local, "init", "-q", "-b", "main")
        (self.local / "keep.txt").write_text("keep\n")
        (self.local / "gone.txt").write_text("gone\n")
        (self.local / "docs").mkdir()
        (self.local / "docs" / "한글 이름.md").write_text("처음\n")
        git(self.local, "add", "-A")
        git(self.local, "commit", "-q", "-m", "base")
        self.bare = self.tmp / "remote.git"
        subprocess.run(["git", "clone", "-q", "--bare", str(self.local), str(self.bare)], check=True, capture_output=True)
        self.github = MirrorGitHub(self.bare)
        git(self.local, "checkout", "-q", "-b", "feat/tool")
        (self.local / "docs" / "한글 이름.md").write_text("처음\n둘째\n")
        (self.local / "run.sh").write_text("#!/bin/sh\necho hi\n")
        os.chmod(self.local / "run.sh", 0o755)
        (self.local / "bin.dat").write_bytes(bytes(range(256)))
        git(self.local, "rm", "-q", "gone.txt")
        git(self.local, "add", "-A")
        git(self.local, "commit", "-q", "-m", "feat: 도구 추가\n\n본문 한 줄\n\nRefs: #101")
        (self.local / "keep.txt").write_text("keep\nmore\n")
        git(self.local, "commit", "-q", "-am", "fix: 둘째 커밋")

    def push(self, branch: str = "feat/tool") -> dict[str, Any]:
        return app.push("claude", str(self.local), branch, self.github, self.keychain)

    def tokens_asked(self) -> list[Any]:
        return [one["body"] for one in self.github.sent("POST", r"/app/installations/77/access_tokens")]

    def test_the_look_before_a_push_asks_for_a_token_that_can_only_read(self) -> None:
        plan = app.push_plan("claude", str(self.local), "feat/tool", self.github, self.keychain)
        self.assertEqual(len(plan["commits"]), 2)
        self.assertEqual(
            self.tokens_asked(), [{"repositories": [REPO_NAME], "permissions": {"contents": "read", "metadata": "read"}}]
        )
        writes = [one for one in self.github.requests if one["method"] != "GET" and "access_tokens" not in one["path"]]
        self.assertEqual(writes, [])
        self.assertIsNone(self.github.has("refs/heads/feat/tool"))

    def test_a_push_asks_for_contents_and_nothing_else(self) -> None:
        self.push()
        self.assertEqual(
            self.tokens_asked(), [{"repositories": [REPO_NAME], "permissions": {"contents": "write", "metadata": "read"}}]
        )

    def test_commits_are_rebuilt_with_identical_trees_and_no_author(self) -> None:
        result = self.push()
        self.assertTrue(result["created"])
        self.assertEqual(len(result["commits"]), 2)
        self.assertEqual(result["head"], self.github.has("refs/heads/feat/tool"))
        self.assertEqual(git(self.bare, "rev-parse", "feat/tool^{tree}"), git(self.local, "rev-parse", "feat/tool^{tree}"))
        self.assertEqual(git(self.bare, "rev-parse", "feat/tool~1^{tree}"), git(self.local, "rev-parse", "feat/tool~1^{tree}"))
        self.assertEqual(git(self.bare, "rev-parse", "feat/tool~2"), git(self.local, "rev-parse", "main"))
        self.assertEqual(git(self.bare, "log", "--format=%B", "feat/tool~1", "-1"), "feat: 도구 추가\n\n본문 한 줄\n\nRefs: #101")
        self.assertEqual(git(self.bare, "log", "--format=%an", "feat/tool"), "asf-app[bot]\nasf-app[bot]\ntester")
        self.assertNotEqual(result["commits"][0]["remote"], result["commits"][0]["local"])
        self.assertIn("100755", git(self.bare, "ls-tree", "feat/tool", "run.sh"))
        self.assertEqual(git(self.bare, "ls-tree", "feat/tool", "gone.txt"), "")
        self.assertNotIn(TOKEN, json.dumps(result))
        for request in self.github.sent("POST", r".*/git/.*"):
            self.assertEqual(request["auth"], f"Bearer {TOKEN}")
        commits = self.github.sent("POST", r".*/git/commits")
        self.assertEqual(len(commits), 2)
        for request in commits:
            self.assertEqual(sorted(request["body"]), ["message", "parents", "tree"])

    def test_follow_up_commit_moves_the_branch_forward_without_force(self) -> None:
        first = self.push()
        subprocess.run(["git", "-C", str(self.local), "fetch", "-q", str(self.bare), "feat/tool"], check=True, capture_output=True)
        git(self.local, "reset", "-q", "--hard", first["head"])
        (self.local / "keep.txt").write_text("keep\nmore\nagain\n")
        git(self.local, "commit", "-q", "-am", "fix: 리뷰 반영")
        second = self.push()
        self.assertFalse(second["created"])
        self.assertEqual(len(second["commits"]), 1)
        patch = self.github.sent("PATCH", r".*/git/refs/heads/feat/tool")[0]
        self.assertIs(patch["body"]["force"], False)
        self.assertEqual(git(self.bare, "rev-parse", "feat/tool^{tree}"), git(self.local, "rev-parse", "feat/tool^{tree}"))
        subprocess.run(["git", "-C", str(self.local), "fetch", "-q", str(self.bare), "feat/tool"], check=True, capture_output=True)
        git(self.local, "reset", "-q", "--hard", second["head"])
        before = len(self.github.sent("POST", r".*/git/.*")) + len(self.github.sent("PATCH", r".*"))
        self.assertEqual(self.push()["commits"], [])
        self.assertEqual(len(self.github.sent("POST", r".*/git/.*")) + len(self.github.sent("PATCH", r".*")), before)

    def test_the_documented_way_to_follow_the_remote_branch_works(self) -> None:
        first = self.push()
        before = git(self.local, "rev-parse", "HEAD")
        git(self.local, "remote", "add", "origin", str(self.bare))
        git(self.local, "fetch", "-q", "origin")
        self.assertEqual(git(self.local, "status", "--porcelain"), "")
        self.assertEqual(git(self.local, "rev-parse", "origin/feat/tool"), first["head"])
        self.assertEqual(git(self.local, "diff", "HEAD", "origin/feat/tool"), "")
        git(self.local, "branch", "-m", "feat/tool", f"backup/feat/tool-{before}")
        git(self.local, "switch", "-q", "--track", "-c", "feat/tool", "origin/feat/tool")
        self.assertEqual(git(self.local, "rev-parse", "HEAD"), first["head"])
        self.assertEqual(git(self.local, "rev-parse", f"backup/feat/tool-{before}"), before)
        (self.local / "keep.txt").write_text("keep\nmore\nagain\n")
        git(self.local, "commit", "-q", "-am", "fix: 리뷰 반영")
        second = self.push()
        self.assertFalse(second["created"])
        self.assertEqual(len(second["commits"]), 1)
        self.assertEqual(git(self.bare, "rev-parse", "feat/tool~1"), first["head"])

    def test_local_history_that_left_the_remote_branch_is_refused(self) -> None:
        self.push()
        with self.assertRaises(app.AppError) as caught:
            self.push()
        self.assertIn("not an ancestor", str(caught.exception))

    def test_default_branch_and_odd_names_are_refused(self) -> None:
        for branch in ("main", "master", "-x", "a..b", "a//b", "a/", "x.lock", "has space", ""):
            with self.assertRaises(app.AppError, msg=branch):
                self.push(branch)
        self.assertEqual(self.github.requests, [])

    def plan(self, branch: str = "feat/tool") -> dict[str, Any]:
        return app.push_plan("claude", str(self.local), branch, self.github, self.keychain)

    def test_the_plan_names_base_and_commits_and_publishes_nothing(self) -> None:
        plan = self.plan()
        self.assertEqual(plan["base"], git(self.local, "rev-parse", "main"))
        self.assertEqual(plan["commits"], git(self.local, "rev-list", "--reverse", "main..feat/tool").split())
        self.assertTrue(plan["new_branch"])
        self.assertEqual([r for r in self.github.requests if r["method"] != "GET" and "/git/" in r["path"]], [])
        self.assertIsNone(self.github.has("refs/heads/feat/tool"))
        for branch in ("main", "a..b", ""):
            with self.assertRaises(app.AppError, msg=branch):
                self.plan(branch)

    def test_a_push_of_what_was_checked_goes_through(self) -> None:
        plan = self.plan()
        result = app.push(
            "claude", str(self.local), "feat/tool", self.github, self.keychain,
            expected_base=plan["base"], expected_commits=plan["commits"],
        )
        self.assertEqual([c["local"] for c in result["commits"]], plan["commits"])
        self.assertEqual(result["head"], self.github.has("refs/heads/feat/tool"))

    def test_the_callers_last_look_runs_once_with_only_local_reads_before_the_first_object(self) -> None:
        plan = self.plan()
        sent = lambda: [r for r in self.github.requests if r["method"] != "GET" and "/git/" in r["path"]]

        class Stop(Exception):
            pass

        def refuse() -> None:
            raise Stop()

        # A look that refuses: the plan was compared with GitHub, and not one object left.
        with self.assertRaises(Stop):
            app.push("claude", str(self.local), "feat/tool", self.github, self.keychain, before_send=refuse)
        self.assertEqual(sent(), [])
        self.assertIsNone(self.github.has("refs/heads/feat/tool"))
        # A look that lets it pass runs once, after the last lookup and before the first object.
        seen: list[tuple[int, int]] = []
        lookups = lambda: len([r for r in self.github.requests if r["method"] == "GET"])
        result = app.push(
            "claude", str(self.local), "feat/tool", self.github, self.keychain,
            expected_base=plan["base"], expected_commits=plan["commits"], before_send=lambda: seen.append((len(sent()), lookups())),
        )
        self.assertEqual(seen, [(0, lookups())])
        self.assertEqual(result["head"], self.github.has("refs/heads/feat/tool"))
        # A plan that no longer holds stops the push before the look, and with nothing to send there is no look.
        late: list[int] = []
        with self.assertRaises(app.AppError):
            app.push(
                "claude", str(self.local), "feat/tool", self.github, self.keychain,
                expected_base=plan["base"], expected_commits=plan["commits"][:1], before_send=lambda: late.append(1),
            )
        git(self.local, "checkout", "-q", "-b", "feat/empty", "main")
        self.assertEqual(app.push("claude", str(self.local), "feat/empty", self.github, self.keychain, before_send=lambda: late.append(1))["commits"], [])
        self.assertEqual(late, [])

    def test_a_commit_added_after_the_check_stops_the_push_before_the_first_object(self) -> None:
        plan = self.plan()
        (self.local / "late.txt").write_text("late\n")
        git(self.local, "add", "-A")
        git(self.local, "commit", "-q", "-m", "late")
        before = len(self.github.requests)
        with self.assertRaises(app.AppError) as caught:
            app.push(
                "claude", str(self.local), "feat/tool", self.github, self.keychain,
                expected_base=plan["base"], expected_commits=plan["commits"],
            )
        self.assertIn("not the ones that were checked", str(caught.exception))
        self.assertEqual([r for r in self.github.requests[before:] if r["method"] != "GET" and "/git/" in r["path"]], [])
        self.assertIsNone(self.github.has("refs/heads/feat/tool"))

    def test_a_branch_that_moved_after_the_check_stops_the_push_before_the_first_object(self) -> None:
        plan = self.plan()
        # Someone else published the first commit in the meantime.
        subprocess.run(
            ["git", "-C", str(self.local), "push", "-q", str(self.bare), "feat/tool~1:refs/heads/feat/tool"],
            check=True, capture_output=True,
        )
        before = len(self.github.requests)
        with self.assertRaises(app.AppError) as caught:
            app.push(
                "claude", str(self.local), "feat/tool", self.github, self.keychain,
                expected_base=plan["base"], expected_commits=plan["commits"],
            )
        self.assertIn("moved after the check", str(caught.exception))
        self.assertEqual([r for r in self.github.requests[before:] if r["method"] != "GET" and "/git/" in r["path"]], [])

    def test_merge_commits_are_refused_and_nothing_is_published(self) -> None:
        git(self.local, "checkout", "-q", "-b", "side", "main")
        (self.local / "side.txt").write_text("side\n")
        git(self.local, "add", "-A")
        git(self.local, "commit", "-q", "-m", "side")
        git(self.local, "checkout", "-q", "feat/tool")
        git(self.local, "merge", "-q", "--no-ff", "-m", "merge", "side")
        with self.assertRaises(app.AppError) as caught:
            self.push()
        self.assertIn("straight line", str(caught.exception))
        self.assertIsNone(self.github.has("refs/heads/feat/tool"))
        self.assertEqual(self.github.sent("POST", r".*/git/.*"), [])

    def test_a_blob_stored_under_another_hash_stops_the_push(self) -> None:
        self.github.wrong_blob = True
        with self.assertRaises(app.AppError) as caught:
            self.push()
        self.assertIn("different hash", str(caught.exception))
        self.assertIsNone(self.github.has("refs/heads/feat/tool"))
        self.assertEqual(self.github.sent("POST", r".*/git/(commits|refs)"), [])


class NeedsTest(unittest.TestCase):
    """What each request asks its token for. The expectations are written out here."""

    META = {"metadata": "read"}
    ISSUE_READ = {"issues": "read", "metadata": "read", "pull_requests": "read"}
    PULL_READ = {"metadata": "read", "pull_requests": "read"}
    BRANCH_READ = {"contents": "read", "metadata": "read"}
    ISSUE = {"issues": "write", "metadata": "read"}
    TALK = {"issues": "write", "metadata": "read", "pull_requests": "write"}
    PULL = {"metadata": "read", "pull_requests": "write"}
    BRANCH = {"contents": "write", "metadata": "read"}
    EXPECTED = (
        ("GET", "", META),
        ("GET", "/issues/5", ISSUE_READ),
        ("GET", "/issues/5/comments?per_page=100&page=2", ISSUE_READ),
        ("GET", "/issues/comments/9", ISSUE_READ),
        ("GET", "/labels", ISSUE_READ),
        ("GET", "/milestones/3", ISSUE_READ),
        ("GET", "/pulls/41", PULL_READ),
        ("GET", "/pulls/41/reviews", PULL_READ),
        ("GET", "/pulls/41/comments", PULL_READ),
        ("GET", "/pulls/41/files", PULL_READ),
        ("GET", "/pulls/41/commits", PULL_READ),
        ("GET", "/pulls/comments/9", PULL_READ),
        ("GET", "/git/ref/heads/main", BRANCH_READ),
        ("GET", "/git/trees/0a1b?recursive=1", BRANCH_READ),
        ("GET", "/git/blobs/0a1b", BRANCH_READ),
        ("GET", "/commits/0a1b", BRANCH_READ),
        ("GET", "/compare/main...feat/x", BRANCH_READ),
        ("GET", "/contents/config/bots.json?ref=0a1b", BRANCH_READ),
        ("GET", "/activity?ref=refs/heads/x&per_page=100", BRANCH_READ),
        ("GET", "/branches/main", BRANCH_READ),
        ("POST", "/issues", ISSUE),
        ("PATCH", "/issues/5", TALK),
        ("POST", "/issues/5/comments", TALK),
        ("PATCH", "/issues/comments/9", TALK),
        ("DELETE", "/issues/comments/9", TALK),
        ("POST", "/issues/5/labels", TALK),
        ("PUT", "/issues/5/labels", TALK),
        ("DELETE", "/issues/5/labels/type:bug", TALK),
        ("POST", "/labels", TALK),
        ("PATCH", "/labels/type:bug", TALK),
        ("POST", "/milestones", TALK),
        ("PATCH", "/milestones/3", TALK),
        ("POST", "/pulls", PULL),
        ("PATCH", "/pulls/41", PULL),
        ("POST", "/pulls/41/reviews", PULL),
        ("PUT", "/pulls/41/reviews/7", PULL),
        ("POST", "/pulls/41/comments", PULL),
        ("POST", "/pulls/41/comments/9/replies", PULL),
        ("PATCH", "/pulls/comments/9", PULL),
        ("DELETE", "/pulls/comments/9", PULL),
        ("PUT", "/pulls/41/merge", BRANCH),
    )
    REFUSED = (
        ("PATCH", ""),
        ("DELETE", ""),
        ("GET", "/hooks"),
        ("GET", "/collaborators"),
        ("GET", "/actions/runs"),
        ("GET", "/issuesX"),
        ("POST", "/git/refs"),
        ("PATCH", "/git/refs/heads/main"),
        ("DELETE", "/git/refs/heads/feat/x"),
        ("POST", "/git/blobs"),
        ("PUT", "/contents/README.md"),
        ("DELETE", "/contents/README.md"),
        ("DELETE", "/issues/5"),
        ("POST", "/issues/5/comments/"),
        ("POST", "/pulls/41/requested_reviewers"),
        ("PUT", "/pulls/41/update-branch"),
        ("DELETE", "/pulls/41/reviews/7"),
        ("PUT", "/pulls/41/reviews/7/dismissals"),
        ("POST", "/pulls/41/merge"),
        ("DELETE", "/labels/type:bug"),
        ("DELETE", "/milestones/3"),
        ("POST", "/forks"),
        ("TRACE", "/issues/5"),
    )

    def setUp(self) -> None:
        self.base = f"/repos/binaryloader/{REPO_NAME}"

    def test_every_request_asks_for_what_is_written_here(self) -> None:
        for method, path, wanted in self.EXPECTED:
            self.assertEqual(app.needs(method, self.base + path), wanted, f"{method} {path}")

    def test_no_row_of_the_table_is_left_without_an_expectation(self) -> None:
        for verb, pattern, _ in app.NEEDS:
            covered = [
                path
                for method, path, _ in self.EXPECTED
                if method == verb and re.fullmatch(pattern, urllib.parse.urlsplit(path).path)
            ]
            self.assertTrue(covered, f"{verb} {pattern}")

    def test_nothing_asks_for_all_the_app_holds_and_reads_never_ask_to_write(self) -> None:
        held = {"contents": "write", "issues": "write", "metadata": "read", "pull_requests": "write"}
        for verb, pattern, wanted in app.NEEDS:
            self.assertNotEqual(dict(wanted), held, f"{verb} {pattern}")
            self.assertEqual(wanted["metadata"], "read")
            if verb == "GET":
                self.assertEqual(set(wanted.values()), {"read"}, pattern)

    def test_requests_outside_the_table_are_refused(self) -> None:
        for method, path in self.REFUSED:
            with self.assertRaises(app.AppError, msg=f"{method} {path}"):
                app.needs(method, self.base + path)
        for path in ("/repos/binaryloader/other/issues/5", f"{self.base}-fork/issues/5", "/user", "/app"):
            with self.assertRaises(app.AppError, msg=path):
                app.needs("GET", path)

    def test_the_answer_is_a_copy(self) -> None:
        app.needs("GET", f"{self.base}/issues/5")["issues"] = "write"
        self.assertEqual(app.needs("GET", f"{self.base}/issues/5"), self.ISSUE_READ)


class NarrowTokenTest(ConfigCase):
    """The token of one request holds what that request needs and nothing else."""

    def setUp(self) -> None:
        super().setUp()
        self.install_app()
        self.github = FakeGitHub().with_app()
        self.base = f"/repos/binaryloader/{REPO_NAME}"
        self.looked_up = len(self.keychain.calls)

    def asked(self) -> list[Any]:
        return [one["body"] for one in self.github.sent("POST", r"/app/installations/77/access_tokens")]

    def test_each_call_asks_for_its_own_permissions(self) -> None:
        self.github.on("GET", rf"{self.base}/pulls/41", lambda m, b: (200, {"number": 41}))
        self.github.on("POST", rf"{self.base}/issues/5/comments", lambda m, b: (201, {"id": 1}))
        self.github.on("POST", rf"{self.base}/pulls/41/reviews", lambda m, b: (200, {"id": 2}))
        self.github.on("PUT", rf"{self.base}/pulls/41/merge", lambda m, b: (200, {"merged": True}))
        app.api("claude", "GET", f"{self.base}/pulls/41", opener=self.github, runner=self.keychain)
        app.api("claude", "POST", f"{self.base}/issues/5/comments", {"body": "글"}, self.github, self.keychain)
        app.api("claude", "POST", f"{self.base}/pulls/41/reviews", {"event": "COMMENT"}, self.github, self.keychain)
        app.api("claude", "PUT", f"{self.base}/pulls/41/merge", {"sha": "0a1b"}, self.github, self.keychain)
        self.assertEqual(
            self.asked(),
            [
                {"repositories": [REPO_NAME], "permissions": {"metadata": "read", "pull_requests": "read"}},
                {"repositories": [REPO_NAME], "permissions": {"issues": "write", "metadata": "read", "pull_requests": "write"}},
                {"repositories": [REPO_NAME], "permissions": {"metadata": "read", "pull_requests": "write"}},
                {"repositories": [REPO_NAME], "permissions": {"contents": "write", "metadata": "read"}},
            ],
        )

    def test_a_request_outside_the_table_reads_no_key_and_sends_nothing(self) -> None:
        for method, path in (("POST", "/git/refs"), ("PUT", "/contents/README.md"), ("GET", "/collaborators")):
            with self.assertRaises(app.AppError) as caught:
                app.api("claude", method, self.base + path, {"x": 1}, self.github, self.keychain)
            self.assertIn("no token was asked for", str(caught.exception))
        self.assertEqual(self.github.requests, [])
        self.assertEqual(len(self.keychain.calls), self.looked_up)

    def test_more_than_the_app_holds_is_refused_before_the_key_is_read(self) -> None:
        for wanted in (
            {},
            {"administration": "write", "metadata": "read"},
            {"contents": "admin"},
            {"metadata": "write"},
            {"workflows": "write"},
            {"contents": "write", "issues": "write", "metadata": "read", "pull_requests": "write", "actions": "read"},
        ):
            with self.assertRaises(app.AppError, msg=str(wanted)):
                app.installation_token("claude", self.github, self.keychain, permissions=wanted)
        with self.assertRaises(TypeError):
            app.installation_token("claude", self.github, self.keychain)  # type: ignore[call-arg]
        self.assertEqual(self.github.requests, [])
        self.assertEqual(len(self.keychain.calls), self.looked_up)

    def test_a_refusal_by_github_is_not_answered_with_a_wider_request(self) -> None:
        refusal = {"message": "Resource not accessible by integration"}
        self.github.on("POST", rf"{self.base}/issues/5/comments", lambda m, b: (403, refusal))
        with self.assertRaises(app.ApiError) as caught:
            app.api("claude", "POST", f"{self.base}/issues/5/comments", {"body": "글"}, self.github, self.keychain)
        self.assertEqual(caught.exception.status, 403)
        self.assertEqual(
            self.asked(),
            [{"repositories": [REPO_NAME], "permissions": {"issues": "write", "metadata": "read", "pull_requests": "write"}}],
        )
        self.assertEqual(len(self.github.sent("POST", rf"{self.base}/issues/5/comments")), 1)

    def test_a_token_github_will_not_narrow_is_not_asked_for_again(self) -> None:
        github = FakeGitHub()
        github.on("POST", r"/app/installations/77/access_tokens", lambda m, b: (422, {"message": "The permissions requested are not granted"}))
        github.with_app()
        with self.assertRaises(app.AppError):
            app.api("claude", "GET", f"{self.base}/issues/5", opener=github, runner=self.keychain)
        self.assertEqual(len(github.sent("POST", r"/app/installations/77/access_tokens")), 1)
        self.assertEqual(github.sent("GET", rf"{self.base}/issues/5"), [])


class AllowTest(ConfigCase):
    """Which bot this environment may act as. Nothing is looked up for a bot that is refused."""

    def setUp(self) -> None:
        super().setUp()
        self.install_app("claude")
        self.install_app("codex")
        self.stop_following()
        self.github = FakeGitHub().with_app()
        self.base = f"/repos/binaryloader/{REPO_NAME}"
        self.github.on("GET", rf"{self.base}/issues/5", lambda m, b: (200, {"number": 5}))
        self.opened: list[str] = []
        self.looked_up = len(self.keychain.calls)

    def acting(self, name: Optional[str]) -> Any:
        return mock.patch.dict(os.environ, {} if name is None else {app.ACTING_ENV: name})

    def entries(self, agent: str) -> tuple[Callable[[], Any], ...]:
        here = str(self.tmp)
        return (
            lambda: app.api(agent, "GET", f"{self.base}/issues/5", opener=self.github, runner=self.keychain),
            lambda: app.api(agent, "TRACE", "/user", opener=self.github, runner=self.keychain),
            lambda: app.status(agent, self.github, self.keychain),
            lambda: app.app_jwt(agent, self.keychain),
            lambda: app.installation_token(agent, self.github, self.keychain, permissions=READ),
            lambda: app.push_plan(agent, here, "feat/x", self.github, self.keychain),
            lambda: app.push(agent, here, "feat/x", self.github, self.keychain),
            lambda: app.register(agent, "not a valid name!!", 0, True, 10, self.github, self.keychain, self.opened.append),
            lambda: app.keychain_has(agent, 4242, self.keychain),
            lambda: app.keychain_load(agent, 4242, self.keychain),
            lambda: app.keychain_store(agent, 4242, test_key(), self.keychain),
            lambda: app.keychain_delete(agent, 4242, self.keychain),
        )

    def assert_refused(self, agent: str) -> None:
        for number, entry in enumerate(self.entries(agent), 1):
            with self.assertRaises(app.NotAllowed, msg=f"entry {number}"):
                entry()
        self.assertEqual(self.github.requests, [])
        self.assertEqual(len(self.keychain.calls), self.looked_up)
        self.assertEqual(self.opened, [])

    def assert_goes_through(self, agent: str) -> None:
        out = app.api(agent, "GET", f"{self.base}/issues/5", opener=self.github, runner=self.keychain)
        self.assertEqual(json.loads(out), {"number": 5})
        self.assertEqual(len(self.github.sent("GET", rf"{self.base}/issues/5")), 1)
        self.github.requests.clear()
        self.looked_up = len(self.keychain.calls)

    def test_without_a_list_no_bot_is_allowed(self) -> None:
        (app.config_dir() / app.ALLOWED_FILE).unlink()
        for name in (None, "claude", "codex"):
            with self.acting(name):
                self.assert_refused("claude")
                self.assert_refused("codex")

    def test_a_list_that_cannot_be_trusted_allows_nothing(self) -> None:
        broken = (
            "",
            "{not json",
            "[]",
            '["claude"]',
            '{"bots": ["claude"]}',
            '{"version": 1}',
            '{"version": 1, "bots": []}',
            '{"version": 1, "bots": "claude"}',
            '{"version": 1, "bots": ["claude", "claude"]}',
            '{"version": 1, "bots": ["claude", "gemini"]}',
            '{"version": 1, "bots": [["claude"]]}',
            '{"version": 2, "bots": ["claude"]}',
            '{"version": true, "bots": ["claude"]}',
            '{"version": "1", "bots": ["claude"]}',
            '{"version": 1, "bots": ["claude"], "default": "claude"}',
            '{"version": 1, "bots": ["codex"], "bots": ["claude"]}',
            '{"version": 1, "bots": ["claude"], "bots": ["claude"]}',
            '{"version": 2, "version": 1, "bots": ["claude"]}',
            '{"version": 1, "version": 1, "bots": ["claude"]}',
            '{"version": 1, "bots": ["Claude"]}',
            '{"version": 1, "bots": ["*"]}',
        )
        for raw in broken:
            self.allow_bots(raw=raw)
            with self.acting("claude"), self.subTest(raw=raw):
                self.assert_refused("claude")

    def test_a_list_others_could_have_written_allows_nothing(self) -> None:
        path = self.allow_bots("claude")
        with self.acting("claude"):
            self.assert_goes_through("claude")
            os.chmod(path, 0o666)
            self.assert_refused("claude")
            os.chmod(path, 0o600)
            os.chmod(path.parent, 0o777)
            self.assert_refused("claude")
            os.chmod(path.parent, 0o700)
            path.unlink()
            elsewhere = self.tmp / "elsewhere.json"
            elsewhere.write_text(json.dumps({"version": 1, "bots": ["claude"]}))
            os.symlink(elsewhere, path)
            self.assert_refused("claude")

    def test_a_key_named_twice_never_picks_the_bot(self) -> None:
        self.allow_bots(raw='{"version": 1, "bots": ["claude"], "bots": ["codex"]}')
        for name in (None, "claude", "codex"):
            with self.acting(name):
                self.assert_refused("claude")
                self.assert_refused("codex")

    @unittest.skipUnless(sys.platform == "darwin", "access control lists are read the macOS way")
    def test_a_list_an_access_control_list_opens_allows_nothing(self) -> None:
        path = self.allow_bots("claude")

        def acl(*args: str) -> None:
            subprocess.run(["/bin/chmod", *args], check=True, capture_output=True)

        with self.acting("claude"):
            self.assert_goes_through("claude")
            for place in (path, path.parent):
                grant = "everyone allow write" if place is path else "everyone allow add_file,delete_child"
                acl("+a", "everyone deny delete", str(place))
                self.assertEqual(stat.S_IMODE(os.lstat(place).st_mode) & 0o022, 0)
                self.assert_goes_through("claude")
                acl("+a", grant, str(place))
                self.assertEqual(stat.S_IMODE(os.lstat(place).st_mode) & 0o022, 0)
                self.assert_refused("claude")
                acl("-N", str(place))
                self.assert_goes_through("claude")

    def test_an_access_control_list_that_cannot_be_read_allows_nothing(self) -> None:
        self.allow_bots("claude")
        with self.acting("claude"):
            self.assert_goes_through("claude")
            with mock.patch.object(app, "_acl_lets_in", side_effect=OSError(1, "no")) as asked:
                self.assert_refused("claude")
            self.assertTrue(asked.called)
            with mock.patch.object(app, "_acl_lets_in", return_value=True):
                self.assert_refused("claude")
            with mock.patch.object(app.ctypes, "CDLL", return_value=object()):
                self.assert_refused("claude")
            self.assert_goes_through("claude")

    def test_a_list_that_is_not_a_regular_file_is_never_opened(self) -> None:
        path = self.allow_bots("claude")
        with self.acting("claude"):
            path.unlink()
            os.mkfifo(path, 0o600)
            with mock.patch.object(Path, "read_text", side_effect=AssertionError("opened")):
                self.assert_refused("claude")
            path.unlink()
            path.mkdir(mode=0o700)
            self.assert_refused("claude")
            path.rmdir()
            self.allow_bots("claude")
            self.assert_goes_through("claude")

    def test_a_directory_behind_a_symbolic_link_allows_nothing(self) -> None:
        real = self.tmp / "config"
        link = self.tmp / "link"
        os.symlink(real, link)
        with mock.patch.dict(os.environ, {"ASF_CONFIG_DIR": str(link), app.ACTING_ENV: "claude"}):
            self.assert_refused("claude")

    def test_one_allowed_bot_needs_no_choice_and_the_other_is_refused(self) -> None:
        self.allow_bots("claude")
        for name in (None, "claude", "codex"):
            with self.acting(name):
                self.assert_goes_through("claude")
                self.assert_refused("codex")

    def test_where_two_bots_are_allowed_each_run_names_the_one_it_acts_as(self) -> None:
        self.allow_bots("claude", "codex")
        for name in (None, "", "gemini", "claude,codex", "Claude", " claude"):
            with self.acting(name):
                self.assert_refused("claude")
                self.assert_refused("codex")
        with self.acting("claude"):
            self.assert_refused("codex")
            self.assert_goes_through("claude")
        with self.acting("codex"):
            self.assert_refused("claude")
            self.assert_goes_through("codex")

    def test_an_unknown_agent_is_refused_like_any_other(self) -> None:
        with self.acting("claude"):
            self.assert_refused("gemini")

    def test_the_command_line_stops_the_same_way(self) -> None:
        self.allow_bots("claude")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = app.main(["status", "codex"])
        self.assertEqual((code, out.getvalue()), (1, ""))
        self.assertEqual(err.getvalue().count("\n"), 1)
        self.assertIn("may not act as 'codex'", err.getvalue())


class CliTest(ConfigCase):
    def run_main(self, *argv: str) -> tuple[Optional[int], str, str]:
        out, err = io.StringIO(), io.StringIO()
        code: Optional[int]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = app.main(list(argv))
            except SystemExit as stop:
                code = stop.code if isinstance(stop.code, int) else 1
        return code, out.getvalue(), err.getvalue()

    def test_there_is_no_command_that_prints_a_token(self) -> None:
        code, out, err = self.run_main("token", "claude")
        self.assertEqual(code, 2)
        self.assertIn("invalid choice", err)
        self.assertEqual(sorted(app.build_parser()._subparsers._group_actions[0].choices), ["api", "register", "status"])  # type: ignore[union-attr]

    def test_unknown_agents_and_timeouts_out_of_range_are_refused(self) -> None:
        self.assertEqual(self.run_main("status", "gemini")[0], 2)
        for value in ("5", "3301", "abc"):
            self.assertEqual(self.run_main("register", "claude", "--timeout", value)[0], 2, value)

    def test_register_ends_with_status_2_when_the_installation_is_unseen_or_too_wide(self) -> None:
        base = {"agent": "claude", "id": 4242, "slug": "s", "name": "n", "html_url": "https://github.com/apps/s"}
        for extra, said in (
            ({"installed": False, "repository_selection": None}, "no installation was seen in time"),
            ({"installed": True, "repository_selection": "all"}, "installed on every repository"),
        ):
            with mock.patch.object(app, "register", return_value={**base, **extra}):
                code, out, err = self.run_main("register", "claude")
            self.assertEqual(code, 2)
            self.assertIn(said, err)
            self.assertEqual(json.loads(out)["installed"], extra["installed"])
        with mock.patch.object(app, "register", return_value={**base, "installed": True, "repository_selection": "selected"}):
            self.assertEqual(self.run_main("register", "claude")[0], 0)

    def test_app_errors_and_unexpected_failures_print_one_line(self) -> None:
        code, out, err = self.run_main("api", "claude", "GET", "/user")
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err.count("\n"), 1)
        with mock.patch.object(app, "status", side_effect=RuntimeError("https://api.github.com/secret detail")):
            code, out, err = self.run_main("status", "claude")
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, "error: unexpected failure (RuntimeError)\n")

    def test_api_command_prints_the_answer_only(self) -> None:
        github = FakeGitHub()
        github.on("GET", rf"/repos/{app.REPO}/issues/1", lambda m, b: (200, {"number": 1}))
        with mock.patch.object(app, "_open", github), mock.patch.object(app, "installation_token", return_value=TOKEN):
            code, out, err = self.run_main("api", "claude", "GET", f"/repos/{app.REPO}/issues/1")
        self.assertEqual((code, json.loads(out), err), (0, {"number": 1}, ""))
        self.assertNotIn(TOKEN, out + err)

    def test_api_command_does_not_print_a_token_from_an_error_answer(self) -> None:
        github = FakeGitHub()
        github.on("GET", rf"/repos/{app.REPO}/issues", lambda m, b: (422, {"message": f"echo {TOKEN}\nline two"}))
        with mock.patch.object(app, "_open", github), mock.patch.object(app, "installation_token", return_value=TOKEN):
            code, out, err = self.run_main("api", "claude", "GET", f"/repos/{app.REPO}/issues")
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, f"error: GitHub answered HTTP 422 for GET /repos/{app.REPO}/issues\n")

    def test_the_command_line_only_reads(self) -> None:
        github = FakeGitHub()
        body = self.tmp / "body.json"
        body.write_text("{}")
        with mock.patch.object(app, "_open", github), mock.patch.object(app, "installation_token", return_value=TOKEN):
            for method in ("POST", "PATCH", "PUT", "DELETE"):
                code, out, err = self.run_main("api", "claude", method, f"/repos/{app.REPO}/issues")
                self.assertEqual((code, out), (2, ""), method)
                self.assertIn("invalid choice", err)
            self.assertEqual(self.run_main("api", "claude", "GET", f"/repos/{app.REPO}/issues", "--input", str(body))[0], 2)
            self.assertEqual(self.run_main("push", "claude", "--branch", "feat/tool")[0], 2)
        self.assertEqual(github.requests, [])


if __name__ == "__main__":
    unittest.main()
