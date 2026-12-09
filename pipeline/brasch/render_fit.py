#!/usr/bin/env python3
"""Fit a whole portrait artwork on a phone canvas with an extended backdrop.

Nothing of the artwork is cropped or altered. The art is scaled to the canvas
width and bottom-aligned, so all spare height sits above it, behind the clock.

The area above the art continues the artwork's own backdrop:
  1. Estimate the backdrop colour per column from the top rows of the art,
     ignoring subject pixels (strokes, flowers) that differ from the local
     backdrop. Columns with no backdrop pixels are filled from their neighbours.
  2. Near the seam, blend from the art's real top rows into that backdrop so
     the join is invisible. Higher up, relax toward a calmer, wider-smoothed
     version of the same colour so the clock zone stays quiet.
  3. Add faint grain so the flat area matches the photographic texture.

`seam_mismatch` in the returned info is how far the art's top edge is from the
estimated backdrop (0 = pure backdrop). High values mean a subject touches the
top edge and the extension can smear or streak, so curation drops those.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

CANVAS = (1206, 2622)  # iPhone 17 Pro
CLOCK_ZONE = 0.30
SEAM_BAND = 70
GRAIN_SIGMA = 1.4
EDGE_TOL = 10.0   # colour distance below which the art's top edge counts as backdrop
EDGE_SOFT = 14.0  # width of the fade from 'backdrop' to 'subject'


def _gauss_kernel(sigma: float) -> np.ndarray:
    r = int(sigma * 3)
    x = np.arange(-r, r + 1, dtype=np.float32)
    k = np.exp(-(x**2) / (2 * sigma**2))
    return k / k.sum()


def _smooth_cols(vals: np.ndarray, weights: np.ndarray, sigma: float) -> np.ndarray:
    """Weighted horizontal smoothing (normalised convolution). vals (w,3), weights (w,)."""
    k = _gauss_kernel(sigma)
    pad = len(k) // 2
    wv = np.pad(vals * weights[:, None], ((pad, pad), (0, 0)), mode="edge")
    ww = np.pad(weights, (pad, pad), mode="edge")
    num = np.stack([np.convolve(wv[:, c], k, mode="valid") for c in range(3)], axis=1)
    den = np.convolve(ww, k, mode="valid")[:, None]
    return num / np.maximum(den, 1e-6)


def backdrop_profile(art: np.ndarray, region_frac: float = 0.10) -> tuple[np.ndarray, float]:
    """Backdrop colour per column (w,3) and seam_mismatch (mean colour distance, art edge vs backdrop)."""
    h, w, _ = art.shape
    reg = art[: max(24, int(h * region_frac))]
    rh = reg.shape[0]
    # local backdrop guess: heavy box blur of the region, via downscale/upscale
    small = Image.fromarray(reg.clip(0, 255).astype(np.uint8)).resize((12, 3), Image.Resampling.BOX)
    guess = np.asarray(small.resize((w, rh), Image.Resampling.BICUBIC)).astype(np.float32)
    dist = np.sqrt(((reg - guess) ** 2).sum(axis=2))
    mask = dist <= max(18.0, float(np.percentile(dist, 60)))
    prof = None
    for _ in range(3):  # refine: re-mask against the current backdrop estimate
        frac = mask.mean(axis=0)  # per-column share of backdrop-like pixels
        sums = (reg * mask[..., None]).sum(axis=0)
        cols = sums / np.maximum(mask.sum(axis=0), 1)[:, None]
        weights = np.where(frac > 0.5, frac, 0.0).astype(np.float32)
        if weights.sum() < 1:
            weights = np.ones(w, dtype=np.float32)
            cols = reg.mean(axis=0)
        prof = _smooth_cols(cols.astype(np.float32), weights, sigma=w / 14)
        d2 = np.sqrt(((reg - prof[None]) ** 2).sum(axis=2))
        mask = d2 <= max(14.0, float(np.percentile(d2, 55)))
    edge = art[:8].mean(axis=0)
    mismatch = float(np.sqrt(((edge - prof) ** 2).sum(axis=1)).mean())
    return prof, mismatch


def render_fit(src: Image.Image, canvas: tuple[int, int] = CANVAS, seed: int = 7) -> tuple[Image.Image, dict]:
    cw, ch = canvas
    src = src.convert("RGB")
    sw, sh = src.size
    scale = cw / sw
    ah = int(round(sh * scale))
    art = src.resize((cw, ah), Image.Resampling.LANCZOS)
    art_top = ch - ah
    if art_top < int(ch * CLOCK_ZONE):
        raise ValueError(f"artwork too tall for the clock zone ({sw}x{sh})")
    a = np.asarray(art).astype(np.float32)
    prof, mismatch = backdrop_profile(a)
    calm = _smooth_cols(prof, np.ones(cw, dtype=np.float32), sigma=cw / 4)
    edge = a[:8].mean(axis=0)
    # Only carry the art's real top edge upward where it IS backdrop. Where a subject
    # touches the top edge (twig, petal) the edge colour would smear upward as a streak,
    # so those columns take the backdrop estimate instead (the subject ends cleanly at
    # the art's own border).
    dev = np.sqrt(((edge - prof) ** 2).sum(axis=1))
    keep = np.clip(1.0 - (dev - EDGE_TOL) / EDGE_SOFT, 0.0, 1.0)
    keep = _smooth_cols(np.repeat(keep[:, None], 3, axis=1).astype(np.float32), np.ones(cw, dtype=np.float32), sigma=2.5)[:, 0]
    edge = prof + (edge - prof) * keep[:, None]
    rng = np.random.default_rng(seed)

    out = np.zeros((ch, cw, 3), dtype=np.float32)
    out[art_top:] = a
    y = np.arange(art_top, dtype=np.float32)
    d = (art_top - 1 - y)  # 0 at the seam, grows upward
    t_seam = np.clip(d / SEAM_BAND, 0, 1)
    t_seam = (t_seam * t_seam * (3 - 2 * t_seam))[:, None, None]
    t_calm = np.clip(d / min(700.0, max(1.0, art_top - 1)), 0, 1)
    t_calm = (t_calm * t_calm * (3 - 2 * t_calm))[:, None, None]
    backdrop = prof[None] * (1 - t_calm) + calm[None] * t_calm
    ext = edge[None] * (1 - t_seam) + backdrop * t_seam
    # grain fades in away from the seam so the join stays exact
    grain = rng.normal(0, GRAIN_SIGMA, size=ext.shape).astype(np.float32) * t_seam
    out[:art_top] = ext + grain
    img = Image.fromarray(out.clip(0, 255).astype(np.uint8))
    info = {
        "canvas": [cw, ch],
        "source_size": [sw, sh],
        "scale": round(scale, 4),
        "art_box": [0, art_top, cw, art_top + ah],
        "clock_zone_px": int(ch * CLOCK_ZONE),
        "art_in_clock_zone_px": max(0, int(ch * CLOCK_ZONE) - art_top),
        "seam_mismatch": round(mismatch, 2),
        "cropped": False,
    }
    return img, info
