#!/usr/bin/env python3
"""Build the unsigned Painting Wallpaper Test shortcut (shortcutkit).

Verified choices:
- Image: Met open-access JPEG of Sargent's Madame X (object 12127), portrait
  2336x4000, content-type image/jpeg, 1,574,173 bytes (curl, 2026-11-25).
- Set Wallpaper Photo is is.workflow.actions.wallpaper.set.
  WFWallpaperLocation default is both Lock Screen and Home Screen.
  WFWallpaperShowPreview=False so it can run without a confirmation sheet.
  WFWallpaperSmartCrop=False so iOS does not auto-crop the portrait.
- WFSelectedPoster is left unset: the picker value is device-specific and
  does not travel in a signed shortcut. The action marks it Optional and
  HandlesDefaultPoster=true, so it should use the current Photos wallpaper.
  If iOS errors with "Photos cannot be set on the selected wallpaper",
  pick a Photos wallpaper in the action once.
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
from shortcutkit import Shortcut, ref

A = "is.workflow.actions."
# Public-domain portrait, Met open access. Verified JPEG 2336x4000.
IMAGE_URL = "https://images.metmuseum.org/CRDImages/ad/original/DP-29006-001.jpg"


def painting_wallpaper_test():
    s = Shortcut("Painting Wallpaper Test", color="DarkBlue")
    s.action(
        A + "comment",
        WFCommentActionText=(
            "Painting Wallpaper Test v1. Downloads a sample painting and sets it "
            "as Lock Screen + Home Screen wallpaper. Throwaway test."
        ),
    )
    img = s.action(
        A + "downloadurl",
        WFURL=IMAGE_URL,
        WFHTTPMethod="GET",
        CustomOutputName="Painting",
    )
    # shortcutkit types WFWallpaperLocation as a string, but the action catalog
    # allows multiple values and the default is a list of both screens. Set the
    # list after validation so the plist matches the real parameter type.
    set_wp = s.action(
        A + "wallpaper.set",
        WFInput=ref(img, "Painting"),
        WFWallpaperShowPreview=False,
        WFWallpaperSmartCrop=False,
    )
    set_wp["WFWorkflowActionParameters"]["WFWallpaperLocation"] = ["Lock Screen", "Home Screen"]
    s.action(
        A + "notification",
        WFNotificationActionBody="Wallpaper set",
        WFNotificationActionSound=False,
    )
    return s


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parent.parent)
    s = painting_wallpaper_test()
    p = s.write(f"{out}/{s.name} unsigned.shortcut")
    print("wrote", p, len(s.actions), "actions")
