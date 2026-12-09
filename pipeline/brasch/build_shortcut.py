#!/usr/bin/env python3
"""Build the unsigned "Daily Painting Brasch" shortcut.

    SHORTCUTKIT_VENDOR=/path/outside/repo BRASCH_HOST=... BRASCH_PATH=... \\
        python3 pipeline/brasch/build_shortcut.py [OUT_DIR]

OUT_DIR defaults to build/brasch/ (gitignored). Output file:
    <OUT_DIR>/Daily Painting Brasch unsigned.shortcut

Same approach and final actions as pipeline/build_daily_painting.py, but the image
count and base URL come from the private manifest at run time:

    Manifest URL -> Get Contents -> Get Dictionary -> count, baseUrl
    Format Date "D" -> mod Count -> Index
    baseUrl/Index.jpg -> Get Contents -> Painting
    Get Current wallpaper -> Set Wallpaper Photo (Lock + Home, no preview/crop/zoom)

The manifest URL is baked into the built file from BRASCH_HOST/BRASCH_PATH. It
never appears in this source file.
"""
from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from brasch_config import BUILD, load_config  # noqa: E402

A = "is.workflow.actions."
NAME = "Daily Painting Brasch"


def load_shortcutkit():
    vendor = os.environ.get("SHORTCUTKIT_VENDOR")
    if not vendor:
        sys.exit(
            "Set SHORTCUTKIT_VENDOR to the directory that contains shortcutkit. "
            "That directory is outside this repo."
        )
    sys.path.insert(0, vendor)
    return importlib.import_module("shortcutkit")


def brasch_shortcut(sk, manifest_url: str):
    """Build the action graph. `sk` is the shortcutkit module (injectable for tests)."""
    Shortcut, ref, text, current_date = sk.Shortcut, sk.ref, sk.text, sk.current_date
    s = Shortcut(NAME, color="DarkBlue")
    s.action(
        A + "comment",
        WFCommentActionText=(
            "Daily Painting Brasch v1. Sets today’s Yohaku image by Studio Brasch "
            "(day-of-year mod the manifest count) as Lock + Home wallpaper. Images (c) "
            "Studio Brasch. Updates the photo of the current wallpaper only; does not "
            "create a new poster."
        ),
    )
    murl = s.action(
        A + "url",
        WFURLActionURL=text(manifest_url),
        CustomOutputName="Manifest URL",
    )
    manifest = s.action(
        A + "downloadurl",
        WFURL=ref(murl, "Manifest URL"),
        WFHTTPMethod="GET",
        CustomOutputName="Manifest",
    )
    dictionary = s.action(
        A + "detect.dictionary",
        WFInput=ref(manifest, "Manifest"),
        CustomOutputName="Dictionary",
    )
    count = s.action(
        A + "getvalueforkey",
        WFInput=ref(dictionary, "Dictionary"),
        WFGetDictionaryValueType="Value",
        WFDictionaryKey="count",
        CustomOutputName="Count",
    )
    base = s.action(
        A + "getvalueforkey",
        WFInput=ref(dictionary, "Dictionary"),
        WFGetDictionaryValueType="Value",
        WFDictionaryKey="baseUrl",
        CustomOutputName="Base URL",
    )
    # Format Current Date with custom "D" (day of year, 1-based, device time zone).
    day = s.action(
        A + "format.date",
        WFDate=text(current_date()),
        WFDateFormatStyle="Custom",
        WFDateFormat="D",
        CustomOutputName="Day of Year",
    )
    index = s.action(
        A + "math",
        WFInput=ref(day, "Day of Year"),
        WFMathOperation="…",
        WFScientificMathOperation="Modulus",
        WFScientificMathOperand=ref(count, "Count"),
        CustomOutputName="Index",
    )
    url = s.action(
        A + "url",
        WFURLActionURL=text(ref(base, "Base URL"), "/", ref(index, "Index"), ".jpg"),
        CustomOutputName="Painting URL",
    )
    img = s.action(
        A + "downloadurl",
        WFURL=ref(url, "Painting URL"),
        WFHTTPMethod="GET",
        CustomOutputName="Painting",
    )
    poster = s.action(
        A + "posters.get",
        WFPosterType="Current",
        CustomOutputName="Current Wallpaper",
    )
    set_wp = s.action(
        A + "wallpaper.set",
        WFInput=ref(img, "Painting"),
        WFSelectedPoster=ref(poster, "Current Wallpaper"),
        WFWallpaperShowPreview=False,
        WFWallpaperSmartCrop=False,
        WFWallpaperPerspectiveZoom=False,
    )
    set_wp["WFWorkflowActionParameters"]["WFWallpaperLocation"] = [
        "Lock Screen",
        "Home Screen",
    ]
    return s


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    cfg = load_config()  # refuses to run without valid BRASCH_HOST / BRASCH_PATH
    sk = load_shortcutkit()
    out = Path(argv[0]) if argv else BUILD
    out.mkdir(parents=True, exist_ok=True)
    s = brasch_shortcut(sk, cfg.manifest_url)
    p = s.write(f"{out}/{s.name} unsigned.shortcut")
    print("wrote", p, len(s.actions), "actions")


if __name__ == "__main__":
    main()
