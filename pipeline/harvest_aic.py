#!/usr/bin/env python3
"""Idempotent AIC harvest: metadata, then thumbs.

Reads work/aic-meta.json if present and only fills gaps. Safe to rerun.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"
META = WORK / "aic-meta.json"
THUMBS = WORK / "thumbs"
UA = {"User-Agent": "DailyPaintingBot/1.0 (personal wallpaper project)"}

FIELDS = (
    "id,title,artist_title,artist_display,date_display,date_start,date_end,"
    "is_public_domain,image_id,artwork_type_title,subject_titles,"
    "classification_titles,thumbnail,dimensions,medium_display,place_of_origin,"
    "style_title,department_title,credit_line,short_description"
)

PEOPLE_SUBJECTS = {
    "people", "figures", "figure", "men", "man", "women", "woman", "children",
    "child", "portraits", "portrait", "nudes", "nude", "crowds", "crowd",
    "boatman", "bathers", "bather", "self-portrait", "self-portraits",
    "couples", "soldiers", "soldier", "hunters", "hunter", "farmers",
    "shepherd", "shepherds", "dancers", "madonna", "angels", "saints",
    "christ", "virgin mary", "holy family", "nativity", "crucifixions",
    "biblical", "christian subjects",
}

# Title words that almost always mean a person is the subject.
PEOPLE_TITLE = (
    "portrait", "self-portrait", "nude", "bather", "bathers", "madonna",
    "virgin and", "virgin mary", "christ ", "christ on", "crucifix",
    "lamentation", "annunciation", "adoration", "deposition", "pietà",
    "pieta", "shepherdess", "shepherd", "baptist", "saint john", "saint ",
    "st. ", "st ", "man with", "woman with", "young man", "young woman",
    "boy with", "girl with", "the artist", "self portrait", "mother and",
    "father and", "couple", "lovers", "family of", "the child",
)

SKIP_IDS = {
    # Already visually rejected in v1/v2 work.
    14561, 103139, 146953, 64729, 262794, 57163, 151108, 20684, 27992,
    111442, 61128, 14572, 81540, 180711, 495, 121628, 62042,
}

ALLOWED_SHOULD = [
    "landscapes", "seascapes", "cityscapes", "architecture", "still life",
    "still lifes", "flowers", "animals", "coasts", "marines", "gardens",
    "water", "sky", "trees", "mountains",
]


def get(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def post(url: str, payload: dict, timeout: int = 30) -> dict:
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers={**UA, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def load_meta() -> dict[int, dict]:
    if META.exists():
        rows = json.loads(META.read_text())
        return {int(r["id"]): r for r in rows}
    return {}


def save_meta(meta: dict[int, dict]) -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    tmp = META.with_suffix(".json.tmp")
    rows = [meta[k] for k in sorted(meta)]
    tmp.write_text(json.dumps(rows, indent=2))
    tmp.replace(META)


def people_in_record(a: dict) -> bool:
    title = (a.get("title") or "").lower()
    if any(w in title for w in PEOPLE_TITLE):
        return True
    for s in a.get("subject_titles") or []:
        if s.lower() in PEOPLE_SUBJECTS:
            return True
    return False


def aspect_of(a: dict) -> float | None:
    th = a.get("thumbnail") or {}
    w, h = th.get("width"), th.get("height")
    if w and h:
        return w / h
    return None


def harvest() -> dict[int, dict]:
    meta = load_meta()
    print(f"starting with {len(meta)} cached records", flush=True)
    queries = [
        ("landscapes", [{"match": {"subject_titles": "landscapes"}}]),
        ("seascapes", [{"match": {"subject_titles": "seascapes"}}]),
        ("cityscapes", [{"match": {"subject_titles": "cityscapes"}}]),
        ("architecture", [{"match": {"subject_titles": "architecture"}}]),
        ("still life", [{"match": {"subject_titles": "still life"}}]),
        ("flowers", [{"match": {"subject_titles": "flowers"}}]),
        ("animals", [{"match": {"subject_titles": "animals"}}]),
        ("coasts", [{"match": {"subject_titles": "coasts"}}]),
    ]
    people_not = [{"match": {"subject_titles": t}} for t in sorted(PEOPLE_SUBJECTS)]
    for name, extra in queries:
        page = 1
        while True:
            url = f"https://api.artic.edu/api/v1/artworks/search?limit=100&page={page}&fields={FIELDS}"
            body = {
                "query": {
                    "bool": {
                        "must": [
                            {"term": {"is_public_domain": True}},
                            {"match": {"artwork_type_title": "Painting"}},
                            *extra,
                        ],
                        "must_not": people_not,
                    }
                }
            }
            try:
                data = post(url, body)
            except Exception as e:
                print(f"  {name} page {page} ERROR {e}", flush=True)
                time.sleep(1)
                data = post(url, body)
            recs = data.get("data") or []
            total = (data.get("pagination") or {}).get("total", 0)
            print(f"  {name} page {page}: {len(recs)} / {total}", flush=True)
            for a in recs:
                if not a.get("image_id") or not a.get("is_public_domain"):
                    continue
                if a["id"] in SKIP_IDS or people_in_record(a):
                    continue
                asp = aspect_of(a)
                a["_aspect"] = None if asp is None else round(asp, 4)
                a["_museum"] = "Art Institute of Chicago"
                a["_url"] = f"https://www.artic.edu/artworks/{a['id']}"
                meta[a["id"]] = a
            if page * 100 >= total or not recs:
                break
            page += 1
            time.sleep(0.05)
    # Always include the three approved samples.
    for oid in (75538, 145805, 62393):
        if oid in meta:
            continue
        try:
            rec = json.loads(get(f"https://api.artic.edu/api/v1/artworks/{oid}?fields={FIELDS}").decode())["data"]
            rec["_aspect"] = aspect_of(rec)
            rec["_museum"] = "Art Institute of Chicago"
            rec["_url"] = f"https://www.artic.edu/artworks/{oid}"
            meta[oid] = rec
            print("added approved", oid, rec.get("title"), flush=True)
        except Exception as e:
            print("approved fetch fail", oid, e, flush=True)
    save_meta(meta)
    print(f"wrote {META} n={len(meta)}", flush=True)
    return meta


def download_thumbs(meta: dict[int, dict]) -> None:
    THUMBS.mkdir(parents=True, exist_ok=True)
    todo = [a for a in meta.values() if a.get("image_id")]
    print(f"thumbs: {len(todo)} candidates", flush=True)
    ok = skip = fail = 0
    for a in todo:
        dest = THUMBS / f"{a['id']}.jpg"
        if dest.exists() and dest.stat().st_size > 8000:
            skip += 1
            continue
        image_id = a["image_id"]
        urls = [
            f"https://www.artic.edu/iiif/2/{image_id}/full/843,/0/default.jpg",
            f"https://www.artic.edu/iiif/2/{image_id}/full/!800,800/0/default.jpg",
        ]
        saved = False
        for url in urls:
            try:
                data = get(url, timeout=40)
                if len(data) < 2000:
                    continue
                tmp = dest.with_suffix(".jpg.tmp")
                tmp.write_bytes(data)
                tmp.replace(dest)
                ok += 1
                saved = True
                break
            except urllib.error.HTTPError as e:
                if e.code != 403:
                    print(f"  {a['id']} HTTP {e.code}", flush=True)
            except Exception as e:
                print(f"  {a['id']} {type(e).__name__} {e}", flush=True)
            time.sleep(0.15)
        if not saved:
            fail += 1
            print(f"  FAIL {a['id']} {a.get('title')}", flush=True)
        if (ok + skip) % 25 == 0:
            print(f"  progress ok={ok} skip={skip} fail={fail}", flush=True)
    print(f"thumbs done ok={ok} skip={skip} fail={fail}", flush=True)


if __name__ == "__main__":
    meta = harvest()
    download_thumbs(meta)
