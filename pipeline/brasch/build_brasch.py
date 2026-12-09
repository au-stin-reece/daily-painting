#!/usr/bin/env python3
"""Render the Studio Brasch wallpapers and write the private site under build/brasch/site/.

    BRASCH_HOST=... BRASCH_PATH=... python3 pipeline/brasch/build_brasch.py
    python3 pipeline/brasch/build_brasch.py --only 3   # render one image, no manifest

Reads curation.json and the sources fetched by fetch_brasch.py, renders each with
render_fit into build/brasch/site/$BRASCH_PATH/<index>.jpg, and writes
manifest.json (an object: count, baseUrl, items), list.json (the items list),
robots.txt and vercel.json. Everything written stays under build/brasch/ (gitignored).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parent))
from brasch_config import (  # noqa: E402
    ARTIST, BUILD, MUSEUM, SERIES_FACT, SITE, Config, load_config, load_curation, source_path,
)
from render_fit import render_fit  # noqa: E402

JPEG_QUALITY = 84
ROBOTS = "User-agent: *\nDisallow: /\n"
VERCEL = {
    "headers": [
        {
            "source": "/(.*)",
            "headers": [{"key": "X-Robots-Tag", "value": "noindex, nofollow, noarchive"}],
        },
        {
            "source": "/(.*)\\.jpg",
            "headers": [{"key": "Cache-Control", "value": "public, max-age=3600"}],
        },
    ]
}


def manifest_item(index: int, item: dict) -> dict:
    title = f"Yohaku N°{item['yohaku']}"
    return {
        "index": index,
        "title": title,
        "artist": ARTIST,
        "year": item["date"],
        "museum": MUSEUM,
        "url": f"https://x.com/studio_brasch/status/{item['post']}",
        "facts": [
            f"{title}, by {ARTIST}, posted on X on {item['date']}.",
            SERIES_FACT,
        ],
    }


def build_manifest(items: list[dict], cfg: Config) -> dict:
    entries = [manifest_item(i, it) for i, it in enumerate(items)]
    return {"count": len(entries), "baseUrl": cfg.base_url, "items": entries}


def _dump(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def render_one(index: int, item: dict, out_dir: Path) -> dict:
    src = source_path(index, item)
    if not src.is_file():
        raise SystemExit(f"missing source {src} (run fetch_brasch.py first)")
    with Image.open(src) as im:
        img, info = render_fit(ImageOps.exif_transpose(im))
    img.save(out_dir / f"{index}.jpg", "JPEG", quality=JPEG_QUALITY, optimize=True)
    return info


def build(cfg: Config, only: int | None = None) -> Path:
    items = load_curation()
    out_dir = SITE / cfg.path
    out_dir.mkdir(parents=True, exist_ok=True)
    if only is not None:
        if not 0 <= only < len(items):
            raise SystemExit(f"--only {only} is out of range (0..{len(items) - 1})")
        info = render_one(only, items[only], out_dir)
        print(f"rendered {only}.jpg {json.dumps(info)}")
        print("--only: manifest, robots.txt and vercel.json not written")
        return out_dir

    for old in out_dir.glob("*.jpg"):
        old.unlink()
    report = []
    for i, item in enumerate(items):
        try:
            info = render_one(i, item, out_dir)
        except SystemExit:
            raise
        except Exception as e:  # hard-fail: never ship a partial set
            raise SystemExit(f"render failed for index {i} ({item['media']}): {e}") from e
        report.append({"index": i, "media": item["media"], **info})
        print(f"rendered {i}.jpg seam_mismatch={info['seam_mismatch']}")

    manifest = build_manifest(items, cfg)
    _dump(out_dir / "manifest.json", manifest)
    _dump(out_dir / "list.json", manifest["items"])
    (SITE / "robots.txt").write_text(ROBOTS, encoding="utf-8")
    _dump(SITE / "vercel.json", VERCEL)
    _dump(BUILD / "render-report.json", report)
    print(f"wrote {len(items)} images + manifest to {out_dir}")
    return out_dir


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", type=int, metavar="N", help="render only curation index N")
    args = ap.parse_args(argv)
    cfg = load_config()  # refuses to run without valid BRASCH_HOST / BRASCH_PATH
    build(cfg, args.only)


if __name__ == "__main__":
    main()
