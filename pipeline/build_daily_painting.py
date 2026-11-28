#!/usr/bin/env python3
"""Build the unsigned Daily Painting shortcut.

Set Wallpaper Photo updates the photo of the current Photos wallpaper
(Get Current wallpaper → WFSelectedPoster). It does not create a new
poster. Show Preview, Crop to Subject, and Perspective Zoom are off.

WFWallpaperLegibilityBlur is left unset so the action does not force a
Home Screen blur/clear-icon change. The current wallpaper must already
be a Photos wallpaper, or iOS errors with “Photos cannot be set on the
selected wallpaper.”
"""
import os
import sys
from pathlib import Path

# shortcutkit lives outside this repo. Point SHORTCUTKIT_VENDOR at its directory.
vendor = os.environ.get("SHORTCUTKIT_VENDOR")
if not vendor:
    sys.exit(
        "Set SHORTCUTKIT_VENDOR to the directory that contains shortcutkit. "
        "That directory is outside this repo."
    )
sys.path.insert(0, vendor)
from shortcutkit import Shortcut, ref, text, current_date

A = "is.workflow.actions."
PROD = "https://daily-painting.vercel.app"
N = 90


def daily_painting():
    s = Shortcut("Daily Painting", color="DarkBlue")
    s.action(
        A + "comment",
        WFCommentActionText=(
            f"Daily Painting v1. Sets today’s painting (day-of-year mod {N}) "
            f"from {PROD} as Lock + Home wallpaper. Updates the photo of the "
            "current wallpaper only; does not create a new poster."
        ),
    )
    # Format Current Date with custom "D" (day of year, 1-based).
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
        WFScientificMathOperand=N,
        CustomOutputName="Index",
    )
    url = s.action(
        A + "url",
        WFURLActionURL=text(PROD, "/", ref(index, "Index"), ".jpg"),
        CustomOutputName="Painting URL",
    )
    img = s.action(
        A + "downloadurl",
        WFURL=ref(url, "Painting URL"),
        WFHTTPMethod="GET",
        CustomOutputName="Painting",
    )
    # Runtime current poster — travels with a signed shortcut, unlike a
    # baked-in WFPosterPicker value which is device-specific.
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


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parent.parent)
    s = daily_painting()
    p = s.write(f"{out}/{s.name} unsigned.shortcut")
    print("wrote", p, len(s.actions), "actions")
