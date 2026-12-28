"""Every network request discovery makes goes through `HttpFetcher`.

The rules are enforced here rather than left to callers:

- **Only documented public posting APIs**, over HTTPS: the hosts in
  `ALLOWED_HOSTS` -- three employer-published applicant-tracking APIs, and
  Algolia's public API for Hacker News, whose monthly "Who is hiring?"
  thread is companies posting their own openings. A request to any other host is refused before a
  connection is attempted.
- **Never a platform that forbids automated access.** `DENIED_DOMAINS`
  names them. They cannot be added to the allowlist by accident, because a
  URL under one is refused by name first.
- **Politely.** An honest User-Agent naming the project; at least
  `MIN_INTERVAL` seconds between requests to one host (Lever's robots.txt
  asks for a crawl delay of 1); a timeout; and a cap on response size.
"""

from __future__ import annotations

import http.client
import json
import time
import unicodedata
import urllib.error
import urllib.request
from typing import IO, Protocol
from urllib.parse import urlsplit

from core import __version__

ALLOWED_HOSTS = frozenset(
    {"boards-api.greenhouse.io", "api.lever.co", "api.ashbyhq.com", "hn.algolia.com"}
)
DENIED_DOMAINS = frozenset(
    {"linkedin.com", "indeed.com", "joinhandshake.com", "myworkdayjobs.com", "glassdoor.com"}
)
USER_AGENT = (
    f"callback/{__version__} (personal job search; +https://github.com/aidankaras/callback)"
)
MIN_INTERVAL = 1.0
TIMEOUT = 20.0
MAX_BYTES = 20 * 1024 * 1024


class DiscoveryError(RuntimeError):
    """A posting source that could not be read, or may not be."""


# Other spellings of the same platforms. A platform's name as any label of
# the host catches its country domains (`glassdoor.co.uk`, `indeed.co.uk`);
# a link shortener is listed by its whole domain.
_DENIED_LABELS = {d.split(".")[0]: d for d in DENIED_DOMAINS} | {
    "myworkdaysite": "myworkdayjobs.com"  # Workday's other careers-site domain
}
_DENIED_SHORTENERS = {"lnkd.in": "linkedin.com"}
# IDNA reads the ideographic full stop (U+3002) as a label separator, and NFKC
# leaves it alone; NFKC already folds the full-width and half-width forms.
_DOTS = str.maketrans({chr(0x3002): "."})


def denied_domain(host: str) -> str | None:
    """The forbidden domain `host` belongs to, if any.

    The host is NFKC-folded first: `linkedin.com` spelled in full-width
    letters (U+FF4C for `l`, and so on) is the name the resolver looks up as
    `linkedin.com`, so it is refused as one.
    Matching a label rather than a suffix also refuses an unrelated host
    that uses a platform's name as a label (`indeed.example.org`); such a
    posting can still be pasted in by hand.
    """
    host = unicodedata.normalize("NFKC", host).translate(_DOTS).casefold().rstrip(".")
    for short, domain in _DENIED_SHORTENERS.items():
        if host == short or host.endswith("." + short):
            return domain
    return next((_DENIED_LABELS[x] for x in host.split(".") if x in _DENIED_LABELS), None)


def check_url(url: str, allowed: frozenset[str] = ALLOWED_HOSTS) -> None:
    """Refuse `url` unless it is HTTPS to a host in `allowed`; name a denied platform."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    forbidden = denied_domain(host)
    if forbidden:
        raise DiscoveryError(f"{forbidden} does not allow automated access")
    if parts.scheme != "https" or host not in allowed:
        raise DiscoveryError(f"{url!r} is not a documented public posting API")


class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    """Follow a redirect only to a URL the fetcher would request directly.

    urllib follows redirects by default, so without this an allowed host
    answering with a redirect would take a request anywhere, including a
    platform that forbids automated access.
    """

    def __init__(self, allowed: frozenset[str] = ALLOWED_HOSTS) -> None:
        self.allowed = allowed

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: http.client.HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        check_url(newurl, self.allowed)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Fetcher(Protocol):
    def get_json(self, url: str) -> object: ...


class HttpFetcher:
    """Fetches JSON from the sanctioned hosts, one polite request at a time.

    `allowed` defaults to the posting APIs; another caller names its own
    hosts, so adding one for it never widens what discovery can reach.
    """

    def __init__(self, allowed: frozenset[str] = ALLOWED_HOSTS) -> None:
        self._allowed = allowed
        self._last: dict[str, float] = {}
        self._opener = urllib.request.build_opener(_CheckedRedirects(allowed))

    def get_json(self, url: str) -> object:
        check_url(url, self._allowed)
        host = (urlsplit(url).hostname or "").lower()
        wait = MIN_INTERVAL - (time.monotonic() - self._last.get(host, float("-inf")))
        if wait > 0:
            time.sleep(wait)
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with self._opener.open(request, timeout=TIMEOUT) as response:
                body = response.read(MAX_BYTES + 1)
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ValueError) as exc:
            raise DiscoveryError(f"could not fetch {url}: {exc}") from exc
        finally:
            self._last[host] = time.monotonic()
        if len(body) > MAX_BYTES:
            raise DiscoveryError(f"{url} returned more than {MAX_BYTES} bytes")
        try:
            return json.loads(body)
        except json.JSONDecodeError as exc:
            raise DiscoveryError(f"{url} did not return JSON: {exc}") from exc
