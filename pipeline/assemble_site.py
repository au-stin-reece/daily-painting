#!/usr/bin/env python3
"""Copy final wallpapers into site/0.jpg..N-1.jpg and write manifest.json.

Facts are taken only from AIC catalog fields and the museum's description text.
"""
from __future__ import annotations

import html
import json
import re
import shutil
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"
SITE = ROOT / "site"
RENDERS = WORK / "renders"
UA = {"User-Agent": "DailyPaintingBot/1.0 (personal wallpaper project)"}
FIELDS = "id,title,artist_title,artist_display,date_display,date_start,date_end,medium_display,place_of_origin,style_title,credit_line,short_description,description,dimensions,department_title,artwork_type_title,is_public_domain,image_id"

TAG = re.compile(r"<[^>]+>")
SPACE = re.compile(r"\s+")


def get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode())


def plain(text: str | None) -> str:
    if not text:
        return ""
    t = html.unescape(TAG.sub(" ", text))
    return SPACE.sub(" ", t).strip()


def sentences(text: str) -> list[str]:
    text = plain(text)
    if not text:
        return []
    parts = re.split(r"(?<=[.!?])\s+", text)
    out = []
    for p in parts:
        p = p.strip()
        if len(p) < 30:
            continue
        # drop leftover citations like (1964.10)
        if p.endswith("."):
            out.append(p)
        else:
            out.append(p + ".")
    return out


def facts_for(a: dict) -> list[str]:
    """2–4 short true facts from the museum record only."""
    facts: list[str] = []
    artist = a.get("artist_title") or ""
    # Prefer the first line of artist_display when the title is missing (e.g. "Chinese")
    if not artist:
        ad = (a.get("artist_display") or "").split("\n")[0].strip()
        artist = ad
    year = (a.get("date_display") or "").strip()
    medium = (a.get("medium_display") or "").strip()
    place = (a.get("place_of_origin") or "").strip()
    credit = (a.get("credit_line") or "").strip()
    style = (a.get("style_title") or "").strip()
    dims = (a.get("dimensions") or "").strip()

    if artist and year:
        facts.append(f"Painted by {artist}, {year}." if not year.lower().startswith("c") else f"Painted by {artist}, {year}.")
    elif artist:
        facts.append(f"Painted by {artist}.")
    elif year:
        facts.append(f"Dated {year}.")

    extra = []
    if medium:
        extra.append(medium.rstrip(".") + ".")
    if place:
        extra.append(f"Place of origin: {place}.")
    if style and style.lower() not in (place.lower() if place else ""):
        extra.append(f"Style: {style}.")
    # Use at most one catalog extra besides medium
    if medium:
        facts.append(medium.rstrip(".") + ".")
    elif extra:
        facts.append(extra[0])

    desc = sentences(a.get("description") or "") + sentences(a.get("short_description") or "")
    # Prefer description sentences that state facts (not "this painting is amazing")
    for s in desc:
        sl = s.lower()
        if any(x in sl for x in ("click ", "must be", "please ", "©", "copyright")):
            continue
        if s in facts:
            continue
        # keep reasonably short
        if len(s) > 280:
            # first clause
            cut = s[:277].rsplit(" ", 1)[0] + "."
            s = cut
        facts.append(s)
        if len(facts) >= 4:
            break

    if len(facts) < 3 and credit:
        facts.append(f"Art Institute of Chicago, {credit.rstrip('.')}.")
    elif len(facts) < 4:
        facts.append("In the collection of the Art Institute of Chicago.")

    # unique, max 4, min 2
    seen = set()
    out = []
    for f in facts:
        k = f.lower()
        if k in seen:
            continue
        seen.add(k)
        out.append(f)
        if len(out) == 4:
            break
    return out


def main() -> None:
    ids = json.loads((WORK / "final-ids.json").read_text())
    meta = {a["id"]: a for a in json.loads((WORK / "aic-meta.json").read_text())}
    desc_cache_p = WORK / "aic-descriptions.json"
    cache = json.loads(desc_cache_p.read_text()) if desc_cache_p.exists() else {}

    print(f"fetching descriptions for {len(ids)} works", flush=True)
    for n, oid in enumerate(ids, 1):
        if str(oid) in cache and (cache[str(oid)].get("description") or cache[str(oid)].get("short_description") or cache[str(oid)].get("_fetched")):
            rec = cache[str(oid)]
        else:
            try:
                rec = get_json(f"https://api.artic.edu/api/v1/artworks/{oid}?fields={FIELDS}")["data"]
                rec["_fetched"] = True
                cache[str(oid)] = rec
                time.sleep(0.05)
            except Exception as e:
                print(f"  desc fail {oid} {e}", flush=True)
                rec = meta[oid]
        # merge into meta
        for k, v in rec.items():
            if v and not meta[oid].get(k):
                meta[oid][k] = v
            if k in ("description", "short_description") and v:
                meta[oid][k] = v
        if n % 20 == 0 or n == len(ids):
            print(f"  {n}/{len(ids)}", flush=True)
    desc_cache_p.write_text(json.dumps(cache, indent=2))

    # Fresh site folder
    if SITE.exists():
        for p in SITE.iterdir():
            if p.is_file():
                p.unlink()
    SITE.mkdir(parents=True, exist_ok=True)

    manifest = []
    n = len(ids)
    for index, oid in enumerate(ids):
        a = meta[oid]
        src = RENDERS / f"aic-{oid}.jpg"
        dest = SITE / f"{index}.jpg"
        shutil.copy2(src, dest)
        size = dest.stat().st_size
        if size > 1_000_000:
            print("WARN over 1MB", index, oid, size)
        facts = facts_for(a)
        if len(facts) < 2:
            print("WARN few facts", oid, facts)
        artist = a.get("artist_title") or (a.get("artist_display") or "").split("\n")[0].strip() or "Unknown"
        manifest.append({
            "index": index,
            "title": a.get("title"),
            "artist": artist,
            "year": a.get("date_display"),
            "museum": "Art Institute of Chicago",
            "url": a.get("_url") or f"https://www.artic.edu/artworks/{oid}",
            "facts": facts,
            "aic_id": oid,
        })
    # document the index rule in the manifest file as a sibling? Brief says array of objects.
    # I'll write the array as manifest.json and a small index-rule.txt or include a README.
    # Keep manifest.json as the array. Write a short README with the rule.
    (SITE / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
    (SITE / "README.txt").write_text(
        "Daily Painting wallpapers, 1206x2622 JPEG.\n"
        f"N={n}. Index = (day-of-year in America/Los_Angeles, 1-based) mod N.\n"
        "January 1 is index 1; a day whose day-of-year is a multiple of N uses 0.jpg.\n"
    )
    print("wrote", SITE, "N=", n, "manifest", len(manifest))
    # today's
    idx = 329 % n
    print("TODAY", idx, manifest[idx]["title"], manifest[idx]["facts"])


if __name__ == "__main__":
    main()
