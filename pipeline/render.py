#!/usr/bin/env python3
"""Render a painting as a full-screen iPhone lock-screen wallpaper.

The canvas is always filled. A phone-aspect window is chosen in the source
by edge density: the lower 70% should hold the strongest composition, the
top 30% (clock zone) should stay calm (sky, wall, or open ground), and the
slice should not cut through a subject at the left or right edge.

If the source is taller than the phone, the window uses the full width and
keeps the top, cropping only from the bottom. If the source is wider, the
window uses the full height and slides horizontally.

Canvas is 1206x2622, the official iPhone 17 Pro resolution.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

CANVAS = (1206, 2622)
CANVAS_ASPECT = CANVAS[0] / CANVAS[1]  # ~0.460
CLOCK_ZONE = 0.30
# Sources at or below this width/height are labeled tall-fit (near-full painting).
TALL_FIT_MAX_ASPECT = 0.60
SCORE_LONG_SIDE = 600


def _gray(im: Image.Image) -> np.ndarray:
    return np.asarray(im.convert("L"), dtype=np.float32)


def _sobel(gray: np.ndarray) -> np.ndarray:
    gx = np.zeros_like(gray)
    gy = np.zeros_like(gray)
    gx[:, 1:-1] = gray[:, 2:] - gray[:, :-2]
    gy[1:-1, :] = gray[2:, :] - gray[:-2, :]
    return np.hypot(gx, gy)


def _window_for_aspect(sw: int, sh: int, aspect: float) -> tuple[int, int, str]:
    """Largest phone-aspect window that fits. Axis is the one we can slide."""
    src_aspect = sw / sh
    if src_aspect >= aspect:
        win_h = sh
        win_w = int(round(sh * aspect))
        if win_w > sw:
            win_w = sw
            win_h = min(sh, int(round(sw / aspect)))
        return win_w, win_h, "x"
    win_w = sw
    win_h = int(round(sw / aspect))
    if win_h > sh:
        win_h = sh
        win_w = min(sw, int(round(sh * aspect)))
    return win_w, win_h, "y"


def _score(energy: np.ndarray, gray: np.ndarray, x: int, y: int, w: int, h: int) -> dict:
    clock_h = max(1, int(h * CLOCK_ZONE))
    top_e = energy[y : y + clock_h, x : x + w]
    body_e = energy[y + clock_h : y + h, x : x + w]
    top_g = gray[y : y + clock_h, x : x + w]
    border = max(2, w // 40)
    left = energy[y : y + h, x : x + border]
    right = energy[y : y + h, x + w - border : x + w]
    interest = float(body_e.mean()) if body_e.size else 0.0
    clock_busy = float(top_e.mean()) if top_e.size else 0.0
    clock_var = float(top_g.std()) if top_g.size else 0.0
    cut = float(left.mean() + right.mean()) if left.size and right.size else 0.0
    # Heavier penalty on a busy clock zone than on a slightly weaker subject.
    total = interest - 2.4 * clock_busy - 0.35 * clock_var - 1.1 * cut
    return {
        "score": total,
        "interest": interest,
        "clock_busy": clock_busy,
        "clock_var": clock_var,
        "cut": cut,
    }


def choose_crop(im: Image.Image, canvas: tuple[int, int] = CANVAS) -> dict:
    """Pick a canvas-aspect crop in source pixels. Also used for previews."""
    src = im.convert("RGB")
    sw, sh = src.size
    aspect = canvas[0] / canvas[1]
    win_w, win_h, axis = _window_for_aspect(sw, sh, aspect)
    # Score on a shrink of the source, then map back.
    scale = min(1.0, SCORE_LONG_SIDE / max(sw, sh))
    small = src.resize((max(1, int(sw * scale)), max(1, int(sh * scale))), Image.Resampling.BOX)
    gray = _gray(small)
    energy = _sobel(gray)
    ss_w, ss_h = small.size
    ww, wh = max(1, int(win_w * scale)), max(1, int(win_h * scale))
    if axis == "x":
        max_x = max(0, ss_w - ww)
        # About 40 candidate positions across the usable width.
        step = max(1, max_x // 40) if max_x else 1
        xs, ys = range(0, max_x + 1, step), [0]
    else:
        max_y = max(0, ss_h - wh)
        # Keep the top unless a small downward shift is clearly calmer.
        step = max(1, max_y // 20) if max_y else 1
        xs, ys = [0], range(0, max_y + 1, step)

    best = None
    for y0 in ys:
        for x0 in xs:
            m = _score(energy, gray, x0, y0, ww, wh)
            # For taller-than-phone sources, prefer keeping the original top.
            if axis == "y":
                m["score"] -= 0.015 * y0
            m["x0"], m["y0"] = x0, y0
            if best is None or m["score"] > best["score"]:
                best = m

    assert best is not None
    if scale < 1:
        x = int(round(best["x0"] / scale))
        y = int(round(best["y0"] / scale))
    else:
        x, y = best["x0"], best["y0"]
    x = min(max(0, x), sw - win_w)
    y = min(max(0, y), sh - win_h)
    src_aspect = sw / sh
    mode = "tall-fit" if src_aspect <= TALL_FIT_MAX_ASPECT else "tall-crop"
    return {
        "box": (x, y, x + win_w, y + win_h),  # PIL crop box
        "xywh": (x, y, win_w, win_h),
        "mode": mode,
        "axis": axis,
        "source_size": (sw, sh),
        "source_aspect": round(src_aspect, 4),
        "window_aspect": round(win_w / win_h, 4),
        "score": round(best["score"], 3),
        "interest": round(best["interest"], 3),
        "clock_busy": round(best["clock_busy"], 3),
        "clock_var": round(best["clock_var"], 3),
        "cut": round(best["cut"], 3),
    }


def render_wallpaper(src: Image.Image, canvas: tuple[int, int] = CANVAS) -> tuple[Image.Image, dict]:
    crop = choose_crop(src, canvas)
    x0, y0, x1, y1 = crop["box"]
    sliced = src.convert("RGB").crop((x0, y0, x1, y1))
    out = sliced.resize(canvas, Image.Resampling.LANCZOS)
    info = {
        "canvas": list(canvas),
        "mode": crop["mode"],
        "axis": crop["axis"],
        "crop_box": [x0, y0, x1, y1],
        "crop_xywh": list(crop["xywh"]),
        "source_size": list(crop["source_size"]),
        "source_aspect": crop["source_aspect"],
        "window_aspect": crop["window_aspect"],
        "score": crop["score"],
        "interest": crop["interest"],
        "clock_busy": crop["clock_busy"],
        "clock_var": crop["clock_var"],
        "cut": crop["cut"],
        "clock_zone_px": int(canvas[1] * CLOCK_ZONE),
        "filled": True,
    }
    return out, info


def crop_guide(src: Image.Image, info: dict, max_side: int = 1200) -> Image.Image:
    """Source painting with the chosen crop and the clock-zone line drawn on it."""
    im = src.convert("RGB")
    sw, sh = im.size
    scale = min(1.0, max_side / max(sw, sh))
    if scale < 1:
        im = im.resize((int(sw * scale), int(sh * scale)), Image.Resampling.LANCZOS)
    d = ImageDraw.Draw(im)
    x0, y0, x1, y1 = [int(v * scale) for v in info["crop_box"]]
    d.rectangle((x0, y0, x1 - 1, y1 - 1), outline=(255, 220, 0), width=6)
    clock_y = y0 + int((y1 - y0) * CLOCK_ZONE)
    d.line((x0, clock_y, x1, clock_y), fill=(255, 255, 255), width=3)
    return im


def save_jpeg(im: Image.Image, path: Path, quality: int = 92) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path, "JPEG", quality=quality, optimize=True, subsampling=0)


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for p in (
        "/usr/share/fonts/truetype/inter/InterTight-Light.ttf",
        "/usr/share/fonts/truetype/inter/Inter-Light.ttf",
        "/usr/share/fonts/truetype/inter/InterVariable.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if Path(p).exists():
            return ImageFont.truetype(p, size=size)
    return ImageFont.load_default()


def lock_preview(wallpaper: Image.Image, info: dict) -> Image.Image:
    """Overlay rough lock-screen chrome so we can check the clock zone."""
    im = wallpaper.copy()
    d = ImageDraw.Draw(im)
    cw, ch = im.size
    island = (cw // 2 - 189, 36, cw // 2 + 189, 144)
    d.rounded_rectangle(island, radius=54, fill=(0, 0, 0))
    date_font = _font(48)
    time_font = _font(276)
    white = (255, 255, 255)
    d.text((cw // 2, 186), "Wednesday, November 25", font=date_font, fill=white, anchor="mt")
    d.text((cw // 2, 230), "9:41", font=time_font, fill=white, anchor="mt")
    d.rounded_rectangle((cw // 2 - 180, ch - 36, cw // 2 + 180, ch - 18), radius=9, fill=(255, 255, 255))
    y = info.get("clock_zone_px", int(ch * CLOCK_ZONE))
    d.line((0, y, cw, y), fill=(255, 255, 255), width=2)
    return im
