"""Offline tests for fetch_brasch: urlopen is monkeypatched, nothing touches the network."""
from __future__ import annotations

import http.client
import io
import urllib.error

import pytest
from PIL import Image

import fetch_brasch

URL = "https://pbs.twimg.com/media/TEST?format=jpg&name=orig"


def _jpeg() -> bytes:
    buf = io.BytesIO()
    Image.effect_noise((256, 256), 60).convert("RGB").save(buf, "JPEG", quality=90)
    return buf.getvalue()


JPEG = _jpeg()


class _Resp:
    def __init__(self, body, ctype="image/jpeg", status=200):
        self.status, self._body, self.headers = status, body, {"Content-Type": ctype}

    def read(self):
        if isinstance(self._body, BaseException):
            raise self._body
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _http_error(code):
    return urllib.error.HTTPError(URL, code, "err", {}, None)


@pytest.fixture
def script(monkeypatch):
    """Queue of responses/exceptions served by a fake urlopen; returns the call log."""
    queue, calls = [], []

    def fake_urlopen(req, timeout=None):
        calls.append(req.full_url)
        item = queue.pop(0)
        if isinstance(item, BaseException) and not isinstance(item, http.client.IncompleteRead):
            raise item
        return item if isinstance(item, _Resp) else _Resp(item)

    monkeypatch.setattr(fetch_brasch.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(fetch_brasch.time, "sleep", lambda s: None)
    return queue, calls


def test_retries_on_503_then_succeeds(script):
    queue, calls = script
    queue += [_http_error(503), _http_error(429), _Resp(JPEG)]
    assert fetch_brasch.download(URL) == JPEG
    assert len(calls) == 3


def test_retries_on_incomplete_read_then_succeeds(script):
    queue, calls = script
    queue += [_Resp(http.client.IncompleteRead(JPEG[:100], 500)), _Resp(JPEG)]
    assert fetch_brasch.download(URL) == JPEG
    assert len(calls) == 2


def test_retries_on_network_errors(script):
    import ssl
    queue, calls = script
    queue += [urllib.error.URLError("dns"), ssl.SSLError("tls"), TimeoutError(), _Resp(JPEG)]
    assert fetch_brasch.download(URL) == JPEG
    assert len(calls) == 4


def test_gives_up_after_attempts(script):
    queue, calls = script
    queue += [_http_error(502)] * fetch_brasch.ATTEMPTS
    with pytest.raises(RuntimeError, match="giving up"):
        fetch_brasch.download(URL)
    assert len(calls) == fetch_brasch.ATTEMPTS


def test_404_fails_fast(script):
    queue, calls = script
    queue += [_http_error(404), _Resp(JPEG)]
    with pytest.raises(RuntimeError, match="HTTP 404"):
        fetch_brasch.download(URL)
    assert len(calls) == 1


def test_non_image_body_rejected(script):
    queue, _ = script
    queue += [_Resp(b"<html>nope</html>", ctype="text/html")]
    with pytest.raises(RuntimeError, match="not an image"):
        fetch_brasch.download(URL)


def test_garbage_with_image_content_type_rejected(script):
    queue, _ = script
    queue += [_Resp(b"not really a jpeg")]
    with pytest.raises(RuntimeError, match="undecodable"):
        fetch_brasch.download(URL)


def test_truncated_jpeg_rejected(script):
    queue, _ = script
    queue += [_Resp(JPEG[: len(JPEG) // 2])]
    with pytest.raises(RuntimeError, match="undecodable"):
        fetch_brasch.download(URL)


def test_bad_cached_file_is_refetched_and_written_atomically(script, tmp_path):
    queue, calls = script
    first = fetch_brasch.load_curation()[0]["media"]
    bad = tmp_path / f"0_{first}"
    bad.write_bytes(JPEG[:500])  # truncated leftover
    queue += [_Resp(JPEG)]
    assert fetch_brasch.fetch([0], sources=tmp_path) == 1
    assert bad.read_bytes() == JPEG
    assert [p.name for p in tmp_path.iterdir()] == [bad.name]  # no .part left behind
    # a good cached file is skipped without a request
    assert fetch_brasch.fetch([0], sources=tmp_path) == 0
    assert len(calls) == 1


def test_failed_download_leaves_no_file(script, tmp_path):
    queue, _ = script
    queue += [_Resp(JPEG[: len(JPEG) // 2])]
    with pytest.raises(RuntimeError):
        fetch_brasch.fetch([0], sources=tmp_path)
    assert list(tmp_path.iterdir()) == []
