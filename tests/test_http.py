"""The downloader, tested with a fake network and a fake clock."""

import urllib.error
from email.message import Message

import pytest

from kgr import http as kgr_http
from kgr.http import Fetcher, FetchError, PartialBody, _urlopen, curl_opener


class FakeNetwork:
    """Answers from a script: each item is bytes to return or an error to raise."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def __call__(self, url, timeout):
        self.calls.append(url)
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class FakeClock:
    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def http_error(code, retry_after=None):
    headers = Message()
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    return urllib.error.HTTPError("u", code, "error", headers, None)


def make(tmp_path, script, **kwargs):
    network, clock = FakeNetwork(script), FakeClock()
    fetcher = Fetcher(tmp_path, opener=network, sleep=clock.sleep, clock=clock.time, **kwargs)
    return fetcher, network, clock


def test_second_request_comes_from_the_cache(tmp_path):
    fetcher, network, _ = make(tmp_path, [b"answer"])
    assert fetcher.get("https://api.crossref.org/a") == b"answer"
    assert fetcher.get("https://api.crossref.org/a") == b"answer"
    assert len(network.calls) == 1
    assert (fetcher.n_network, fetcher.n_cached) == (1, 1)


def test_requests_to_one_host_are_spaced(tmp_path):
    fetcher, _, clock = make(tmp_path, [b"1", b"2"])
    fetcher.get("https://export.arxiv.org/a")
    fetcher.get("https://export.arxiv.org/b")
    assert clock.sleeps == [3.0]  # arXiv asks for three seconds


def test_different_hosts_do_not_wait_for_each_other(tmp_path):
    fetcher, _, clock = make(tmp_path, [b"1", b"2"])
    fetcher.get("https://export.arxiv.org/a")
    fetcher.get("https://api.crossref.org/b")
    assert clock.sleeps == []


def test_429_is_retried_with_growing_waits(tmp_path):
    fetcher, network, clock = make(tmp_path, [http_error(429), http_error(429), b"ok"])
    assert fetcher.get("https://api.semanticscholar.org/a") == b"ok"
    assert len(network.calls) == 3
    assert 5.0 in clock.sleeps and 10.0 in clock.sleeps  # the wait doubles


def test_retry_after_header_is_obeyed(tmp_path):
    fetcher, _, clock = make(tmp_path, [http_error(429, retry_after=42), b"ok"])
    fetcher.get("https://api.semanticscholar.org/a")
    assert 42.0 in clock.sleeps


def test_gives_up_after_max_retries(tmp_path):
    fetcher, network, _ = make(tmp_path, [http_error(503)] * 3, max_retries=2)
    with pytest.raises(FetchError):
        fetcher.get("https://api.crossref.org/a")
    assert len(network.calls) == 3


def test_404_is_not_retried(tmp_path):
    fetcher, network, _ = make(tmp_path, [http_error(404), b"never used"])
    with pytest.raises(FetchError):
        fetcher.get("https://api.crossref.org/a")
    assert len(network.calls) == 1


def test_broken_connection_is_retried(tmp_path):
    fetcher, network, _ = make(tmp_path, [ConnectionResetError("reset"), b"ok"])
    assert fetcher.get("https://api.crossref.org/a") == b"ok"
    assert len(network.calls) == 2


def test_failed_request_is_not_cached(tmp_path):
    fetcher, _, _ = make(tmp_path, [http_error(404)])
    with pytest.raises(FetchError):
        fetcher.get("https://api.crossref.org/a")
    assert list(tmp_path.iterdir()) == []


def test_works_without_a_cache():
    network = FakeNetwork([b"1", b"2"])
    fetcher = Fetcher(None, opener=network, sleep=lambda s: None)
    assert fetcher.get("https://x.org/a") == b"1"
    assert fetcher.get("https://x.org/a") == b"2"


def test_interrupted_download_is_resumed_from_the_break():
    """Three pieces arrive over three connections and are joined in order."""
    whole = b"0123456789" * 3
    starts = []

    def open_once(url, timeout, start):
        starts.append(start)
        if start == 0:
            raise PartialBody(whole[:10])
        if start == 10:
            raise PartialBody(whole[10:25])
        return 206, None, whole[start:]

    assert _urlopen("https://x.org/big.pdf", 5, open_once=open_once) == whole
    assert starts == [0, 10, 25]


def test_resume_restarts_if_the_server_ignores_the_range():
    whole = b"abcdefghij"

    def open_once(url, timeout, start):
        if start == 0:
            raise PartialBody(whole[:4])
        return 200, None, whole  # the full file again, not bytes 4 onwards

    assert _urlopen("https://x.org/f", 5, open_once=open_once) == whole


def test_compressed_answers_are_unpacked():
    import gzip

    def open_once(url, timeout, start):
        return 200, "gzip", gzip.compress(b"<feed/>")

    assert _urlopen("https://x.org/f", 5, open_once=open_once) == b"<feed/>"


def test_download_that_never_completes_raises():
    import http.client

    def open_once(url, timeout, start):
        raise PartialBody(b"x")

    with pytest.raises(http.client.IncompleteRead):
        _urlopen("https://x.org/f", 5, open_once=open_once)


class FakeCurl:
    """Stand in for the curl program: writes a body and headers, prints a status."""

    def __init__(self, status="200", body=b"answer", head="", returncode=0, stderr=""):
        self.status, self.body, self.head = status, body, head
        self.returncode, self.stderr, self.command = returncode, stderr, None

    def __call__(self, command, capture_output, text):
        from pathlib import Path
        from types import SimpleNamespace

        self.command = command
        Path(command[command.index("-o") + 1]).write_bytes(self.body)
        Path(command[command.index("-D") + 1]).write_text(self.head)
        return SimpleNamespace(returncode=self.returncode, stdout=self.status, stderr=self.stderr)


def test_curl_transport_returns_the_body_and_names_only_the_script(monkeypatch):
    fake = FakeCurl()
    monkeypatch.setattr(kgr_http.subprocess, "run", fake)
    assert curl_opener("https://x.org/a", 30) == b"answer"
    assert fake.command[fake.command.index("-A") + 1] == kgr_http.USER_AGENT
    assert fake.command[-1] == "https://x.org/a"


def test_curl_transport_raises_http_errors_like_the_python_client(monkeypatch):
    monkeypatch.setattr(kgr_http.subprocess, "run", FakeCurl(status="429", head="HTTP/2 429\nretry-after: 7\n"))
    with pytest.raises(urllib.error.HTTPError) as caught:
        curl_opener("https://x.org/a", 30)
    assert caught.value.code == 429 and caught.value.headers["Retry-After"] == "7"


def test_curl_transport_failure_is_retried_by_the_fetcher(monkeypatch, tmp_path):
    answers = [FakeCurl(returncode=56, stderr="curl: (56) connection reset"), FakeCurl(body=b"ok")]
    monkeypatch.setattr(kgr_http.subprocess, "run", lambda *a, **k: answers.pop(0)(*a, **k))
    fetcher = Fetcher(tmp_path, opener=curl_opener, sleep=lambda s: None)
    assert fetcher.get("https://api.crossref.org/a") == b"ok"


def test_transport_is_chosen_by_environment(monkeypatch):
    monkeypatch.delenv("KGR_HTTP", raising=False)
    assert kgr_http.default_opener() is _urlopen
    monkeypatch.setenv("KGR_HTTP", "curl")
    assert kgr_http.default_opener() is curl_opener
