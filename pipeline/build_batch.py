#!/usr/bin/env python3
"""Build a curated mixed-museum batch using the existing wallpaper renderer.

Usage: python3 pipeline/build_batch.py curation/2027-q1.json [--offline]
Deletes existing files in site/ only after every image has rendered successfully.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tempfile
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from assemble_site import facts_for, sentences
from build_sources import fetch_one
from render import render_wallpaper
from render_all import save_under_1mb

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "sources" / "full"


def manifest_entry(index: int, w: dict) -> dict:
    a = dict(w["catalog"])
    # Use complete catalog sentences rather than truncating long descriptions.
    for key in ("description", "short_description"):
        a[key] = " ".join(s for s in sentences(a.get(key)) if 30 <= len(s) <= 280)
    is_aic = w["source"] == "aic"
    museum = {"aic": "Art Institute of Chicago", "cma": "Cleveland Museum of Art", "met": "The Metropolitan Museum of Art"}[w["source"]]
    artist = a.get("artist_title") or (a.get("artist_display") or "").split("\n")[0].strip() or "Unknown"
    facts = [
        f.replace("In the collection of the Art Institute of Chicago.", f"In the collection of the {museum}.")
        if f == "In the collection of the Art Institute of Chicago." else f
        for f in facts_for(a)
    ]
    if not is_aic:
        credit = (a.get("credit_line") or "").strip()
        original = f"Art Institute of Chicago, {credit.rstrip('.')}."
        facts = [f"{museum}, {credit.rstrip('.')}." if f == original else f for f in facts]
    year = a.get("date_display")
    if year and year.lower() == "date unknown":
        facts = [f"Painted by {artist}." if f == f"Painted by {artist}, {year}." else f for f in facts]
    return {
        "index": index,
        "title": a["title"],
        "artist": artist,
        "year": a.get("date_display"),
        "museum": museum,
        "url": w["url"],
        "facts": facts,
        # Other museums have different catalogs; their records are identified by url.
        "aic_id": a["id"] if is_aic else None,
    }


def source_path(w: dict) -> Path:
    return SRC / f"{w['source']}-{w['catalog']['id']}.jpg"


def digest(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def download(w: dict, offline: bool) -> Path:
    p = source_path(w)
    if p.exists():
        if digest(p) != w["sha256"]:
            raise RuntimeError(f"Cached file differs from curated source: {p}")
        return p
    if offline:
        raise FileNotFoundError(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    if w["source"] == "aic":
        status = fetch_one(w["catalog"])
        if not p.exists():
            raise RuntimeError(f"{p.name}: {status}")
    else:
        req = urllib.request.Request(w["image_url"], headers={"User-Agent": "DailyPaintingBot/1.0 (personal wallpaper project)"})
        with urllib.request.urlopen(req, timeout=90) as r:
            data = r.read()
        if hashlib.sha256(data).hexdigest() != w["sha256"]:
            raise RuntimeError(f"Downloaded image differs from curated source: {w['url']}")
        tmp = p.with_suffix(".jpg.tmp")
        tmp.write_bytes(data)
        tmp.replace(p)
    return p


def render_one(args):
    index, w, outdir = args
    from PIL import Image
    with Image.open(source_path(w)) as im:
        if "crop_box" in w:
            from render import CANVAS, CLOCK_ZONE
            x0, y0, x1, y1 = w["crop_box"]
            if not (0 <= x0 < x1 <= im.width and 0 <= y0 < y1 <= im.height):
                raise ValueError(f"Invalid crop for {index}: {w['crop_box']}")
            wp = im.convert("RGB").crop((x0, y0, x1, y1)).resize(CANVAS, Image.Resampling.LANCZOS)
            info = {"canvas": list(CANVAS), "mode": "curated-crop", "crop_box": [x0, y0, x1, y1],
                    "source_size": list(im.size), "clock_zone_px": int(CANVAS[1] * CLOCK_ZONE), "filled": True}
        else:
            wp, info = render_wallpaper(im)
    dest = Path(outdir) / f"{index}.jpg"
    size = save_under_1mb(wp, dest)
    for quality in range(70, 39, -3):
        if size <= 1_000_000:
            break
        wp.save(dest, "JPEG", quality=quality, optimize=True, subsampling=0)
        size = dest.stat().st_size
    if size > 1_000_000:
        raise RuntimeError(f"Wallpaper over 1 MB: {index}")
    return index, info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("curation", type=Path)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    works = json.loads(args.curation.read_text())["works"]
    if len(works) != 90:
        raise SystemExit(f"Expected 90 works, got {len(works)}")
    keys = [(w["source"], w["catalog"]["id"]) for w in works]
    if len(set(keys)) != 90:
        raise SystemExit("Duplicate works")
    for w in works:
        if w["source"] not in ("aic", "cma", "met") or w["license"] not in ("public domain", "CC0"):
            raise SystemExit(f"Unsupported source or license: {w.get('url')}")
        download(w, args.offline)
    manifest = [manifest_entry(i, w) for i, w in enumerate(works)]
    (ROOT / "work").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "work") as tmp:
        with ProcessPoolExecutor(max_workers=6) as ex:
            infos = dict(ex.map(render_one, [(i, w, tmp) for i, w in enumerate(works)]))
        site = ROOT / "site"
        site.mkdir(exist_ok=True)
        for p in site.iterdir():
            if p.is_file():
                p.unlink()
        for i in range(len(works)):
            shutil.copy2(Path(tmp) / f"{i}.jpg", site / f"{i}.jpg")
        (site / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
        n = len(works)
        (site / "README.txt").write_text(
            "Daily Painting wallpapers, 1206x2622 JPEG.\n"
            f"N={n}. Index = (day-of-year in America/Los_Angeles, 1-based) mod N.\n"
            "January 1 is index 1; a day whose day-of-year is a multiple of N uses 0.jpg.\n"
        )
        (ROOT / "work" / "batch-render-info.json").write_text(json.dumps(infos, indent=2))
    print(f"Wrote {len(works)} wallpapers to {ROOT / 'site'}")


if __name__ == "__main__":
    main()
