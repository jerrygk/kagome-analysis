"""A polite downloader: one cache, one speed limit per host, and retries.

Why each part is needed.

* Cache. A search is repeated many times while the code is being developed.
  Saving every answer on disk means a service is asked once, and the same
  bytes are reused afterwards, which also makes a run reproducible.
* Speed limit. arXiv asks for at most one request every three seconds, and
  Semantic Scholar shares one small allowance between all anonymous users.
* Retries with back-off. When a service answers 429 ("too many requests") or
  a 5xx error, the right response is to wait and try again, doubling the wait
  each time, and to obey a ``Retry-After`` header if one is sent.

The network call and the clock are passed in as arguments, so the tests can
replace them and run with no network and no waiting.
"""

from __future__ import annotations

import gzip
import hashlib
import http.client
import os
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

from . import USER_AGENT

# Seconds between two requests to the same host.
MIN_INTERVAL = {
    "export.arxiv.org": 3.0,
    "arxiv.org": 3.0,
    "oaipmh.arxiv.org": 3.0,
    "api.semanticscholar.org": 3.0,
    "api.crossref.org": 1.0,
    "api.openalex.org": 1.0,
}
DEFAULT_INTERVAL = 1.0
RETRY_STATUS = {429, 500, 502, 503, 504}


class FetchError(RuntimeError):
    """A URL could not be fetched after every retry."""


MAX_RESUMES = 5


def _open_once(url: str, timeout: float, start: int) -> tuple[int, str | None, bytes]:
    """One request. Returns (status, content encoding, body).

    `start` > 0 asks for the bytes from that position onwards (an HTTP Range
    request), which is how an interrupted download is continued.
    """
    headers = {"User-Agent": USER_AGENT}
    if start:
        headers["Range"] = f"bytes={start}-"
    else:
        # A compressed answer makes the transfer several times smaller.
        headers["Accept-Encoding"] = "gzip"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        encoding = response.headers.get("Content-Encoding")
        try:
            return response.status, encoding, response.read()
        except http.client.IncompleteRead as error:
            if encoding == "gzip":
                raise  # half of a compressed stream cannot be continued
            raise PartialBody(error.partial) from error


class PartialBody(Exception):
    """The connection closed early; `partial` holds the bytes that arrived."""

    def __init__(self, partial: bytes) -> None:
        super().__init__(f"connection closed after {len(partial)} bytes")
        self.partial = partial


def _urlopen(url: str, timeout: float, open_once=_open_once) -> bytes:
    """Download `url`, continuing from the break if the connection drops.

    Large files (a PDF of several megabytes) sometimes arrive cut short. The
    bytes that did arrive are kept, and the rest is requested with a Range
    header, so nothing is downloaded twice.
    """
    body = b""
    for _ in range(MAX_RESUMES + 1):
        try:
            status, encoding, chunk = open_once(url, timeout, len(body))
        except PartialBody as error:
            body += error.partial
            continue
        if body and status != 206:
            body = b""  # the server sent the whole file again, not the rest
        body += chunk
        return gzip.decompress(body) if encoding == "gzip" else body
    raise http.client.IncompleteRead(body)


def curl_opener(url: str, timeout: float) -> bytes:
    """Download `url` with the ``curl`` program in place of Python's client.

    Some networks route traffic through a proxy that cuts Python's HTTP/1.1
    transfers short. curl speaks HTTP/2 and is not affected. Set the
    environment variable ``KGR_HTTP=curl`` to use it. Errors are raised in
    the same form as Python's client raises them, so retries work unchanged.
    """
    with tempfile.TemporaryDirectory() as folder:
        body, head = Path(folder) / "body", Path(folder) / "head"
        command = [
            "curl", "-sS", "-L", "--compressed", "-A", USER_AGENT,
            "--max-time", str(int(max(timeout, 1) * 4)),
            "-D", str(head), "-o", str(body), "-w", "%{http_code}", url,
        ]
        done = subprocess.run(command, capture_output=True, text=True)
        if done.returncode != 0:
            raise urllib.error.URLError(done.stderr.strip() or f"curl exit {done.returncode}")
        status = int(done.stdout.strip() or 0)
        if status >= 400:
            headers = Message()
            for line in head.read_text(errors="replace").splitlines():
                if line.lower().startswith("retry-after:"):
                    headers["Retry-After"] = line.split(":", 1)[1].strip()
            raise urllib.error.HTTPError(url, status, "error", headers, None)
        return body.read_bytes()


def default_opener() -> Callable[[str, float], bytes]:
    return curl_opener if os.environ.get("KGR_HTTP") == "curl" else _urlopen


class Fetcher:
    def __init__(
        self,
        cache_dir: Path | None,
        opener: Callable[[str, float], bytes] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        max_retries: int = 4,
        timeout: float = 30.0,
    ) -> None:
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self._opener = opener or default_opener()
        self._sleep = sleep
        self._clock = clock
        self.max_retries = max_retries
        self.timeout = timeout
        self._last_request: dict[str, float] = {}
        self.n_network = 0  # requests that really went out
        self.n_cached = 0  # answers served from disk

    def _cache_path(self, url: str, suffix: str) -> Path | None:
        if self.cache_dir is None:
            return None
        return self.cache_dir / (hashlib.sha256(url.encode()).hexdigest()[:32] + suffix)

    def _wait_for_turn(self, host: str) -> None:
        interval = MIN_INTERVAL.get(host, DEFAULT_INTERVAL)
        last = self._last_request.get(host)
        if last is not None:
            remaining = interval - (self._clock() - last)
            if remaining > 0:
                self._sleep(remaining)
        self._last_request[host] = self._clock()

    def get(self, url: str, suffix: str = ".bin") -> bytes:
        """Return the body of `url`, from the cache when it is there."""
        path = self._cache_path(url, suffix)
        if path is not None and path.exists():
            self.n_cached += 1
            return path.read_bytes()

        host = urlsplit(url).netloc
        wait = 5.0
        for attempt in range(self.max_retries + 1):
            self._wait_for_turn(host)
            try:
                body = self._opener(url, self.timeout)
            except urllib.error.HTTPError as error:
                if error.code not in RETRY_STATUS or attempt == self.max_retries:
                    raise FetchError(f"HTTP {error.code} for {url}") from error
                retry_after = error.headers.get("Retry-After") if error.headers else None
                pause = float(retry_after) if retry_after and retry_after.isdigit() else wait
                self._sleep(pause)
                wait *= 2
                continue
            except (urllib.error.URLError, TimeoutError, ConnectionError,
                    http.client.HTTPException) as error:
                if attempt == self.max_retries:
                    raise FetchError(f"{error} for {url}") from error
                self._sleep(wait)
                wait *= 2
                continue
            self.n_network += 1
            if path is not None:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(body)
            return body
        raise FetchError(f"gave up on {url}")  # pragma: no cover
