#!/usr/bin/env python3
"""Download full-resolution sources for AIC keepers. Idempotent."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"
SRC = ROOT / "sources" / "full"
UA = {"User-Agent": "DailyPaintingBot/1.0 (personal wallpaper project)"}

# Already-downloaded sample sources, mapped by AIC id.
ALIASES = {
    145805: ROOT / "sources" / "kensett-rocky-coast.jpg",
    62393: ROOT / "sources" / "lafarge-snow-field.jpg",
    75538: ROOT / "sources" / "wang-yuanqi-landscape.jpg",
    111436: ROOT / "sources" / "cezanne-basket-of-apples.jpg",
}


def get(url: str, timeout: int = 90) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def dest_for(oid: int) -> Path:
    return SRC / f"aic-{oid}.jpg"


def fetch_one(a: dict) -> tuple[int, str, int]:
    oid = a["id"]
    dest = dest_for(oid)
    if dest.exists() and dest.stat().st_size > 40000:
        return oid, "skip", dest.stat().st_size
    alias = ALIASES.get(oid)
    if alias and alias.exists() and alias.stat().st_size > 40000:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(alias.read_bytes())
        return oid, "alias", dest.stat().st_size
    image_id = a.get("image_id")
    if not image_id:
        return oid, "no-image", 0
    urls = [
        f"https://www.artic.edu/iiif/2/{image_id}/full/!4000,4000/0/default.jpg",
        f"https://www.artic.edu/iiif/2/{image_id}/full/!3000,3000/0/default.jpg",
        f"https://www.artic.edu/iiif/2/{image_id}/full/843,/0/default.jpg",
    ]
    last_err = ""
    for url in urls:
        try:
            data = get(url)
            if len(data) < 8000:
                last_err = f"tiny {len(data)}"
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_suffix(".jpg.tmp")
            tmp.write_bytes(data)
            tmp.replace(dest)
            return oid, "ok", len(data)
        except Exception as e:
            last_err = f"{type(e).__name__}: {e}"
            time.sleep(0.4)
    return oid, f"FAIL {last_err}", 0


def main() -> None:
    keepers = json.loads((WORK / "aic-keepers.json").read_text())
    meta = {a["id"]: a for a in json.loads((WORK / "aic-meta.json").read_text())}
    rows = [meta[i] for i in keepers if i in meta]
    print(f"downloading {len(rows)} sources -> {SRC}", flush=True)
    ok = skip = fail = 0
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(fetch_one, a) for a in rows]
        for n, fut in enumerate(as_completed(futs), 1):
            oid, status, size = fut.result()
            if status in ("ok", "alias"):
                ok += 1
            elif status == "skip":
                skip += 1
            else:
                fail += 1
                print(f"  {oid} {status}", flush=True)
            if n % 20 == 0 or n == len(rows):
                print(f"  progress {n}/{len(rows)} ok={ok} skip={skip} fail={fail}", flush=True)
    print(f"done ok={ok} skip={skip} fail={fail}", flush=True)


if __name__ == "__main__":
    main()
