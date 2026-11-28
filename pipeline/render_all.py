#!/usr/bin/env python3
"""Render every downloaded AIC keeper to work/renders and work/previews. Idempotent."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from render import render_wallpaper, save_jpeg, lock_preview

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"
SRC = ROOT / "sources" / "full"
RENDERS = WORK / "renders"
PREVIEWS = WORK / "lock-previews"
SHEETS = WORK / "lock-sheets"

KEEP = json.loads((WORK / "aic-keepers.json").read_text())
META = {a["id"]: a for a in json.loads((WORK / "aic-meta.json").read_text())}


def save_under_1mb(im: Image.Image, path: Path) -> int:
    """JPEG ~85, drop quality until under ~1MB."""
    path.parent.mkdir(parents=True, exist_ok=True)
    for q in (85, 82, 80, 78, 75, 72):
        tmp = path.with_suffix(".jpg.tmp")
        im.save(tmp, "JPEG", quality=q, optimize=True, subsampling=0)
        size = tmp.stat().st_size
        if size <= 1_000_000 or q == 72:
            tmp.replace(path)
            return size
        tmp.unlink(missing_ok=True)
    return path.stat().st_size


def main() -> None:
    RENDERS.mkdir(parents=True, exist_ok=True)
    PREVIEWS.mkdir(parents=True, exist_ok=True)
    infos = {}
    ok = fail = 0
    for i, oid in enumerate(KEEP, 1):
        src_p = SRC / f"aic-{oid}.jpg"
        rend_p = RENDERS / f"aic-{oid}.jpg"
        prev_p = PREVIEWS / f"aic-{oid}.jpg"
        try:
            src = Image.open(src_p)
            wp, info = render_wallpaper(src)
            size = save_under_1mb(wp, rend_p)
            prev = lock_preview(wp, info)
            # store a half-scale preview for sheets
            pw, ph = prev.size
            prev.resize((pw // 3, ph // 3), Image.Resampling.LANCZOS).save(
                prev_p, "JPEG", quality=82, optimize=True
            )
            info["jpeg_bytes"] = size
            info["source_path"] = str(src_p)
            infos[str(oid)] = info
            ok += 1
        except Exception as e:
            fail += 1
            print(f"FAIL {oid} {type(e).__name__}: {e}", flush=True)
        if i % 25 == 0 or i == len(KEEP):
            print(f"  rendered {i}/{len(KEEP)} ok={ok} fail={fail}", flush=True)
    (WORK / "render-info.json").write_text(json.dumps(infos, indent=2))
    # contact sheets of lock previews, 8 per row, 4 rows (32 per sheet)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 18)
    cell_w, cell_h = 402, 874  # 1206/3 x 2622/3
    label_h, pad, cols, per = 48, 10, 8, 32
    ids = list(KEEP)
    SHEETS.mkdir(parents=True, exist_ok=True)
    for si, chunk in enumerate([ids[i:i+per] for i in range(0, len(ids), per)], 1):
        rows = (len(chunk) + cols - 1) // cols
        W = cols * cell_w + (cols + 1) * pad
        H = rows * (cell_h + label_h) + (rows + 1) * pad
        canvas = Image.new("RGB", (W, H), (20, 20, 20))
        draw = ImageDraw.Draw(canvas)
        for n, oid in enumerate(chunk):
            x = pad + (n % cols) * (cell_w + pad)
            y = pad + (n // cols) * (cell_h + label_h + pad)
            p = PREVIEWS / f"aic-{oid}.jpg"
            if p.exists():
                im = Image.open(p).convert("RGB")
                im.thumbnail((cell_w, cell_h), Image.Resampling.LANCZOS)
                canvas.paste(im, (x + (cell_w - im.width)//2, y + (cell_h - im.height)//2))
            a = META.get(oid, {})
            title = (a.get("title") or "")[:28]
            draw.text((x, y + cell_h + 2), f"{oid} {title}", fill=(255, 255, 255), font=font)
        dest = SHEETS / f"lock-{si:02d}.jpg"
        canvas.save(dest, "JPEG", quality=85, optimize=True)
        print("sheet", dest, canvas.size)
    print("done")


if __name__ == "__main__":
    main()
