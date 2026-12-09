#!/usr/bin/env python3
"""Download the curated Studio Brasch originals into build/brasch/sources/ (gitignored).

    python3 pipeline/brasch/fetch_brasch.py            # all curation items
    python3 pipeline/brasch/fetch_brasch.py --only 3   # just index 3 (repeatable)

Each item is fetched from pbs.twimg.com at name=orig into
build/brasch/sources/<index>_<media>. Every download is fully decoded before it is
written (temp file + atomic rename), so a partial or corrupt file is never left in
place. Cached files are re-decoded when skipped and refetched if bad. Transient
failures (network/TLS/protocol errors, timeouts, 429, 5xx) are retried with backoff;
any other 4xx, non-image content or undecodable image stops the run.
No X API key is needed. The images are (c) Studio Brasch and must never be committed.
"""
from __future__ import annotations

import argparse
import http.client
import io
import os
import ssl
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image, ImageFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from brasch_config import SOURCES, load_curation  # noqa: E402

ImageFile.LOAD_TRUNCATED_IMAGES = False

USER_AGENT = "daily-painting-fetch/1.0"
ATTEMPTS = 4
DELAY = 0.6  # seconds between downloads, and base for retry backoff
TRANSIENT = (http.client.HTTPException, ssl.SSLError, urllib.error.URLError, TimeoutError, OSError)


def media_url(media: str) -> str:
    stem, _, ext = media.rpartition(".")
    if not stem or not ext:
        raise ValueError(f"media id needs an extension: {media!r}")
    return f"https://pbs.twimg.com/media/{stem}?format={ext}&name=orig"


def validate_image(data: bytes, label: str) -> None:
    """Fully decode the image; raise RuntimeError if it is truncated or not an image."""
    try:
        with Image.open(io.BytesIO(data)) as im:
            im.load()
    except Exception as e:
        raise RuntimeError(f"undecodable image from {label}: {e}") from e


def _get(url: str) -> tuple[bytes, str]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as r:
        if r.status != 200:
            raise RuntimeError(f"HTTP {r.status} for {url}")
        return r.read(), r.headers.get("Content-Type", "")


def download(url: str) -> bytes:
    last: BaseException | None = None
    for attempt in range(1, ATTEMPTS + 1):
        try:
            data, ctype = _get(url)
            break
        except urllib.error.HTTPError as e:  # before URLError/OSError: it subclasses both
            if e.code != 429 and e.code < 500:
                raise RuntimeError(f"HTTP {e.code} for {url}") from e
            last = e
        except TRANSIENT as e:
            last = e
        if attempt < ATTEMPTS:
            time.sleep(DELAY * 2**attempt)
    else:
        raise RuntimeError(f"giving up on {url} after {ATTEMPTS} attempts: {last!r}")
    if not ctype.startswith("image/"):
        raise RuntimeError(f"not an image ({ctype or 'no content-type'}) from {url}")
    validate_image(data, url)
    return data


def _atomic_write(dest: Path, data: bytes) -> None:
    fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=f".{dest.name}.", suffix=".part")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, dest)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _cached_ok(dest: Path) -> bool:
    if not dest.is_file():
        return False
    try:
        validate_image(dest.read_bytes(), str(dest))
        return True
    except RuntimeError as e:
        print(f"bad   {dest.name}: {e}; refetching")
        dest.unlink()
        return False


def fetch(indices: list[int] | None = None, sources: Path = SOURCES) -> int:
    items = load_curation()
    wanted = range(len(items)) if indices is None else indices
    sources.mkdir(parents=True, exist_ok=True)
    fetched = 0
    for i in wanted:
        if not 0 <= i < len(items):
            raise SystemExit(f"--only {i} is out of range (0..{len(items) - 1})")
        dest = sources / f"{i}_{items[i]['media']}"
        if _cached_ok(dest):
            print(f"skip  {dest.name}")
            continue
        data = download(media_url(items[i]["media"]))
        _atomic_write(dest, data)
        fetched += 1
        print(f"got   {dest.name} ({len(data) // 1024} KB)")
        time.sleep(DELAY)
    return fetched


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", type=int, action="append", metavar="N",
                    help="fetch only curation index N (repeatable)")
    args = ap.parse_args(argv)
    n = fetch(args.only)
    print(f"fetched {n} new file(s) into {SOURCES}")


if __name__ == "__main__":
    main()
