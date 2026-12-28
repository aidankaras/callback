"""Serving the receipts page, to this computer and to the one browser that was sent to it.

The page shows a resume and the facts behind it, so the server is built to be reached by
nobody else:

- **This machine only.** It listens on 127.0.0.1, on a port the system picks, and answers only
  a request whose `Host` is that address and port. A page elsewhere that points a name of its
  own at 127.0.0.1 is refused by that.
- **One link, used once.** The link printed holds a token. The first request that brings it
  gets a cookie and the token is spent; every other request needs the cookie. A changing
  request must also come from the page itself (`Origin`).
- **Nothing leaves.** The page holds its own style and script, loads its typeface from here,
  and a content policy forbids it any other address.
- **Text stays text.** `core.receipts.page` escapes every word of the resume and the facts,
  and the script sets text, never markup.
- **It ends.** With Ctrl-C, or by itself after `QUIET_SECONDS` without a request.

It reads the build once when it starts and writes nothing, ever.
"""

from __future__ import annotations

import contextlib
import json
import secrets
import threading
import time
import webbrowser
from collections.abc import Callable
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, cast
from urllib.parse import parse_qs, urlsplit

from core.receipts.page import FONTS, render
from core.receipts.view import MAX_WORDING, TOO_LONG, Built, check, load, page_data, stale

ADDRESS = "127.0.0.1"
# An hour without a request, and the page is no longer being read.
QUIET_SECONDS = 3600.0
COOKIE = "callback_receipts"
_MAX_BODY = 16_384
USED = (
    "This link has been used, or is not the one callback printed. Run `callback receipts` "
    "again for a new one.\n"
)


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    # Windows would otherwise let a second program listen on the same port.
    allow_reuse_address = False

    def __init__(self, built: Built, quiet: float) -> None:
        super().__init__((ADDRESS, 0), _Handler)
        self.built = built
        self.quiet = quiet
        self.token = secrets.token_urlsafe(32)
        self.session = secrets.token_urlsafe(32)
        self.spent = False
        self.lock = threading.Lock()
        self.last_used = time.monotonic()

    @property
    def cookie(self) -> str:
        """The cookie's name. A browser keeps cookies by host and not by port, so the port is
        in the name: a second page in the same browser leaves the first one's alone."""
        return f"{COOKIE}_{self.server_address[1]}"

    @property
    def origin(self) -> str:
        return f"http://{ADDRESS}:{self.server_address[1]}"

    def redeem(self, token: str) -> bool:
        """Whether `token` is the link's, on its first use. It is spent either way once right."""
        with self.lock:
            if self.spent or not secrets.compare_digest(token.encode(), self.token.encode()):
                return False
            self.spent = True
            return True

    def touch(self) -> None:
        self.last_used = time.monotonic()


class _Handler(BaseHTTPRequestHandler):
    server_version = "callback-receipts"
    sys_version = ""
    # A connection that sends nothing is dropped, so none can hold a thread for good.
    timeout = 15
    # Set once a request's body has been read.
    _heard = False

    @property
    def _served(self) -> _Server:
        return cast("_Server", self.server)

    def handle(self) -> None:
        # A client may hang up at any time: with its answer half written, or in hand while the
        # rest of its body is being read. There is nobody left to tell, so nothing is printed.
        with contextlib.suppress(ConnectionError):
            super().handle()

    def log_message(self, format: str, *args: Any) -> None:
        """Nothing is logged: a request line could hold the link."""

    def _send(
        self,
        status: HTTPStatus,
        body: bytes,
        content_type: str,
        headers: tuple[tuple[str, str], ...] = (),
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _refuse(self, status: HTTPStatus, said: str) -> None:
        self._send(status, said.encode("utf-8"), "text/plain; charset=utf-8")
        if self.command == "POST" and not self._heard:
            # Closed over a body nobody read, the connection is reset, and on Windows the
            # answer can be lost with it. So it is read, up to a point, and dropped.
            self.wfile.flush()
            length = self.headers.get("Content-Length", "")
            if length.isascii() and length.isdigit():
                # Python refuses to read a number of thousands of digits, and none is needed.
                self.rfile.read(min(int(length[:9]), 4 * _MAX_BODY))

    def _here(self) -> bool:
        """Whether the request names this server as its host; refused if not."""
        if self.headers.get("Host") == f"{ADDRESS}:{self._served.server_address[1]}":
            return True
        self._refuse(HTTPStatus.FORBIDDEN, f"This page answers only at {self._served.origin}.\n")
        return False

    def _known(self) -> bool:
        """Whether the request brings the cookie the link was traded for; refused if not."""
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
        except CookieError:
            cookie = SimpleCookie()
        name = self._served.cookie
        given = cookie[name].value if name in cookie else ""
        if secrets.compare_digest(given.encode(), self._served.session.encode()):
            self._served.touch()
            return True
        self._refuse(HTTPStatus.FORBIDDEN, USED)
        return False

    def do_GET(self) -> None:
        if not self._here():
            return
        url = urlsplit(self.path)
        token = parse_qs(url.query).get("t", [""])[0]
        if url.path == "/" and token:
            if not self._served.redeem(token):
                self._refuse(HTTPStatus.FORBIDDEN, USED)
                return
            self._served.touch()
            served = self._served
            cookie = f"{served.cookie}={served.session}; HttpOnly; SameSite=Strict; Path=/"
            self._send(
                HTTPStatus.SEE_OTHER,
                b"",
                "text/plain; charset=utf-8",
                (("Location", "/"), ("Set-Cookie", cookie)),
            )
        elif url.path == "/":
            if self._known():
                self._page()
        elif url.path.startswith("/font/") and url.path[6:] in FONTS:
            if self._known():
                self._font(url.path[6:])
        else:
            self._refuse(HTTPStatus.NOT_FOUND, "There is nothing here.\n")

    def _page(self) -> None:
        nonce = secrets.token_urlsafe(16)
        built = self._served.built
        body = render(built.doc, page_data(built), nonce).encode("utf-8")
        policy = (
            f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
            "font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; "
            "frame-ancestors 'none'"
        )
        self._send(
            HTTPStatus.OK,
            body,
            "text/html; charset=utf-8",
            (("Content-Security-Policy", policy),),
        )

    def _font(self, name: str) -> None:
        try:
            body = FONTS[name].read_bytes()
        except OSError:
            # Installed without the template's fonts: the page falls back to a system serif.
            self._refuse(HTTPStatus.NOT_FOUND, "That typeface is not installed here.\n")
            return
        self._send(HTTPStatus.OK, body, "font/otf")

    def do_POST(self) -> None:
        if not self._here():
            return
        if self.headers.get("Origin") != self._served.origin:
            self._refuse(HTTPStatus.FORBIDDEN, "Only the receipts page itself may ask this.\n")
            return
        if not self._known():
            return
        if urlsplit(self.path).path != "/check":
            self._refuse(HTTPStatus.NOT_FOUND, "There is nothing here.\n")
            return
        asked = self._asked()
        if asked is None:
            return
        line, wording = asked
        changed = stale(self._served.built)
        if changed:
            # Built again since, or the facts were changed: what this page holds is no
            # longer what a check would be about.
            body = json.dumps({"stale": changed}).encode("utf-8")
            self._send(HTTPStatus.CONFLICT, body, "application/json")
            return
        answer = json.dumps(check(self._served.built, line, wording))
        self._send(HTTPStatus.OK, answer.encode("utf-8"), "application/json")

    def _asked(self) -> tuple[int, str] | None:
        """The line and the wording a check asks about; refused, and `None`, if it holds neither."""
        kind = self.headers.get("Content-Type", "").split(";")[0].strip().lower()
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            length = -1
        if kind != "application/json" or not 0 < length <= _MAX_BODY:
            self._refuse(HTTPStatus.BAD_REQUEST, "A check is a short piece of JSON.\n")
            return None
        self._heard = True
        try:
            sent: object = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, RecursionError):
            # Not JSON, or nested deeper than anything a check is.
            sent = None
        body = cast("dict[str, object]", sent) if isinstance(sent, dict) else {}
        line, wording = body.get("line"), body.get("text")
        lines = len(self._served.built.doc.statements())
        if (
            not isinstance(line, int)
            or isinstance(line, bool)
            or not 0 <= line < lines
            or not isinstance(wording, str)
        ):
            self._refuse(HTTPStatus.BAD_REQUEST, "A check names a line of the resume.\n")
            return None
        if len(wording) > MAX_WORDING:
            # The page says this itself and doesn't ask; this is for whoever else does.
            self._refuse(HTTPStatus.BAD_REQUEST, f"{TOO_LONG}\n")
            return None
        return line, wording


class Receipts:
    """A receipts page that is being served: where it is, and how to end it."""

    def __init__(self, server: _Server) -> None:
        self._server = server
        self._stopped = threading.Event()
        self.quiet_for = server.quiet
        # Why it ended, once it has: "stopped" or "quiet".
        self.ended = ""
        threading.Thread(target=self._serve, daemon=True).start()
        threading.Thread(target=self._watch, daemon=True).start()

    @property
    def port(self) -> int:
        return int(self._server.server_address[1])

    @property
    def address(self) -> str:
        return str(self._server.server_address[0])

    @property
    def url(self) -> str:
        """The link to open, good for one use."""
        return f"{self._server.origin}/?t={self._server.token}"

    def _serve(self) -> None:
        try:
            self._server.serve_forever(poll_interval=0.1)
        finally:
            self._server.server_close()
            self._stopped.set()

    def _watch(self) -> None:
        """End the page once nobody has asked it anything for `quiet_for` seconds."""
        while not self._stopped.is_set():
            left = self._server.last_used + self.quiet_for - time.monotonic()
            if left <= 0:
                self._end("quiet")
                return
            self._stopped.wait(min(left, 1.0))

    def _end(self, why: str) -> None:
        if not self.ended:
            self.ended = why
            self._server.shutdown()

    def stop(self) -> None:
        """Stop serving, and wait until the port is closed."""
        self._end("stopped")
        self._stopped.wait()

    def wait(self) -> str:
        """Block until the page has ended; why it did, "stopped" or "quiet"."""
        # In short waits, so that Ctrl-C is heard on Windows too.
        while not self._stopped.wait(0.2):
            pass
        return self.ended


def start(job_id: str, *, quiet: float | None = None) -> Receipts:
    """Serve the receipts page of the job's last build; returns as soon as it is up."""
    built = load(job_id)
    return Receipts(_Server(built, QUIET_SECONDS if quiet is None else quiet))


def serve(
    job_id: str,
    *,
    opener: Callable[[str], object] | None = webbrowser.open,
    say: Callable[[str], None] = print,
) -> str:
    """Serve the page, open it, and stay until Ctrl-C or a quiet hour; why it ended.

    `opener` is given the link (`None` opens nothing); `say` is told what a person needs:
    the link, and how the page ends."""
    receipts = start(job_id)
    minutes = round(receipts.quiet_for / 60)
    say(f"receipts for {job_id}: {receipts.url}")
    say(
        "This computer only, and the link opens once. It changes nothing in your draft. "
        f"Stop it with Ctrl-C; it stops by itself after {minutes} minutes without use."
    )
    try:
        if opener is not None:
            opener(receipts.url)
        why = receipts.wait()
    except KeyboardInterrupt:
        receipts.stop()
        why = "stopped"
    say("stopped." if why == "stopped" else f"stopped after {minutes} minutes without use.")
    return why
