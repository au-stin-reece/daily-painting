#!/usr/bin/env python3
"""Download the curated Studio Brasch originals into build/brasch/sources/ (gitignored).

    python3 pipeline/brasch/fetch_brasch.py            # all curation items
    python3 pipeline/brasch/fetch_brasch.py --only 3   # just index 3 (repeatable)

Each item is fetched from pbs.twimg.com at name=orig into
build/brasch/sources/<index>_<media>. Files already present are skipped.
Transient failures (network errors, 429, 5xx) are retried with a delay; any other
non-200 response or non-image content stops the run. No X API key is needed.
The images are (c) Studio Brasch and must never be committed.
"""
from __future__ import annotations

import argparse
import io
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from brasch_config import SOURCES, load_curation, source_path  # noqa: E402

USER_AGENT = "daily-painting-fetch/1.0"
ATTEMPTS = 4
DELAY = 0.6  # seconds between downloads, and base for retry backoff


def media_url(media: str) -> str:
    stem, _, ext = media.rpartition(".")
    if not stem or not ext:
        raise ValueError(f"media id needs an extension: {media!r}")
    return f"https://pbs.twimg.com/media/{stem}?format={ext}&name=orig"


def _get(url: str) -> tuple[bytes, str]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as r:
        if r.status != 200:
            raise RuntimeError(f"HTTP {r.status} for {url}")
        return r.read(), r.headers.get("Content-Type", "")


def download(url: str) -> bytes:
    last: Exception | None = None
    for attempt in range(1, ATTEMPTS + 1):
        try:
            data, ctype = _get(url)
            break
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500:
                raise RuntimeError(f"HTTP {e.code} for {url}") from e
            last = e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
        if attempt < ATTEMPTS:
            time.sleep(DELAY * 2**attempt)
    else:
        raise RuntimeError(f"giving up on {url} after {ATTEMPTS} attempts: {last}")
    if not ctype.startswith("image/"):
        raise RuntimeError(f"not an image ({ctype or 'no content-type'}) from {url}")
    try:
        Image.open(io.BytesIO(data)).verify()
    except Exception as e:
        raise RuntimeError(f"undecodable image from {url}: {e}") from e
    return data


def fetch(indices: list[int] | None = None) -> int:
    items = load_curation()
    wanted = range(len(items)) if indices is None else indices
    SOURCES.mkdir(parents=True, exist_ok=True)
    fetched = 0
    for i in wanted:
        if not 0 <= i < len(items):
            raise SystemExit(f"--only {i} is out of range (0..{len(items) - 1})")
        dest = source_path(i, items[i])
        if dest.is_file() and dest.stat().st_size > 0:
            print(f"skip  {dest.name}")
            continue
        url = media_url(items[i]["media"])
        data = download(url)
        tmp = dest.with_suffix(dest.suffix + ".part")
        tmp.write_bytes(data)
        tmp.replace(dest)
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
