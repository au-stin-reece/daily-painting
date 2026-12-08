"""Small offline tests for the Studio Brasch variant (numpy + Pillow + pytest, no network)."""
from __future__ import annotations

import datetime as dt
import json
import types

import numpy as np
import pytest
from PIL import Image, ImageDraw

import brasch_config
import build_brasch
import build_shortcut
from render_fit import CANVAS, render_fit

BACKDROP = (231, 224, 210)
BLOB = (40, 62, 128)
FAKE_HOST = "https://unit-test.invalid"
FAKE_PATH = "b-" + "0123456789abcdef" * 2


def _synthetic(blob_box):
    img = Image.new("RGB", (1418, 1773), BACKDROP)
    ImageDraw.Draw(img).ellipse(blob_box, fill=BLOB)
    return img


# (a) renderer -----------------------------------------------------------------

def test_render_fit_bottom_aligned_with_backdrop_extension():
    out, info = render_fit(_synthetic((450, 500, 1000, 1500)))
    assert out.size == CANVAS == (1206, 2622)
    x0, top, x1, bottom = info["art_box"]
    assert (x0, x1, bottom) == (0, 1206, 2622)
    assert top == 2622 - round(1773 * 1206 / 1418)
    assert info["cropped"] is False
    assert info["seam_mismatch"] < 3
    ext = np.asarray(out)[: top - 80].astype(float)
    assert np.abs(ext.mean(axis=(0, 1)) - BACKDROP).max() < 3
    assert np.abs(ext - BACKDROP).max() < 15  # grain only, no smears


def test_render_fit_is_deterministic():
    src = _synthetic((450, 500, 1000, 1500))
    a, _ = render_fit(src)
    b, _ = render_fit(src)
    assert np.array_equal(np.asarray(a), np.asarray(b))


def test_blob_touching_top_raises_seam_mismatch():
    _, info = render_fit(_synthetic((300, -900, 1100, 900)))
    assert info["seam_mismatch"] > 10  # clean art scores ~0


def _line_render(width):
    src = Image.new("RGB", (1418, 1773), BACKDROP)
    draw = ImageDraw.Draw(src)
    draw.rectangle((700, 0, 700 + width - 1, 900), fill=(30, 30, 30))  # twig touching the top edge
    draw.ellipse((300, 800, 1100, 1700), fill=BLOB)
    out, info = render_fit(src)
    top = info["art_box"][1]
    scale = 1206 / 1418
    return src, np.asarray(out).astype(float), top, int(700 * scale), int((700 + width) * scale)


def test_line_touching_top_does_not_streak():
    src, o, top, x0, x1 = _line_render(24)
    above = o[top - 60 : top - 5]
    # the line's interior columns stay at the backdrop colour above the seam (no dark streak)
    col_dev = np.abs(above[:, x0 + 4 : x1 - 4] - BACKDROP).mean(axis=(0, 2))
    assert col_dev.max() < 3, col_dev
    # art rows are the resized artwork, untouched
    expected = np.asarray(src.resize((1206, 2622 - top), Image.Resampling.LANCZOS)).astype(float)
    assert np.array_equal(o[top:], expected)
    assert o[top : top + 50, x0 + 3 : x1 - 3].max() < 60  # the twig is still there in the art


def test_thin_line_streak_is_mostly_suppressed():
    # A ~5px twig is all border columns, where the keep mask is softened (sigma 2.5),
    # so a faint residual remains; it must be a small fraction of the edge's contrast.
    _, o, top, x0, x1 = _line_render(6)
    edge_dev = np.abs(o[top : top + 8, x0:x1].mean(axis=0) - BACKDROP).mean(axis=1).max()
    above_dev = np.abs(o[top - 60 : top - 5, x0 - 2 : x1 + 2] - BACKDROP).mean(axis=(0, 2)).max()
    assert edge_dev > 150
    assert above_dev < 0.15 * edge_dev, (above_dev, edge_dev)


def test_too_tall_art_is_rejected():
    with pytest.raises(ValueError):
        render_fit(Image.new("RGB", (1000, 2000), BACKDROP))


# (b) index rule ---------------------------------------------------------------

@pytest.mark.parametrize(
    "day, count, expected",
    [
        (dt.date(2027, 1, 1), 101, 1),
        (dt.date(2026, 4, 10), 100, 0),     # day 100
        (dt.date(2026, 4, 11), 100, 1),     # day 101
        (dt.date(2026, 12, 8), 100, 42),    # day 342
        (dt.date(2028, 12, 31), 100, 66),   # leap year, day 366
        (dt.date(2026, 4, 11), 101, 0),     # day 101
        (dt.date(2026, 12, 31), 101, 365 % 101),
        (dt.date(2028, 12, 31), 101, 366 % 101),  # leap year, day 366 -> 63
        (dt.date(2028, 12, 31), 90, 6),
    ],
)
def test_daily_index(day, count, expected):
    assert brasch_config.daily_index(day, count) == expected


def test_day_366_is_in_range():
    assert dt.date(2028, 12, 31).timetuple().tm_yday == 366
    assert brasch_config.daily_index(dt.date(2028, 12, 31), 101) == 63
    count = len(brasch_config.load_curation())
    for day in (dt.date(2028, 1, 1), dt.date(2028, 12, 31)):
        assert 0 <= brasch_config.daily_index(day, count) < count


# (c) manifest -----------------------------------------------------------------

def test_manifest_shape_matches_live_manifest():
    cfg = brasch_config.Config(host=FAKE_HOST, path=FAKE_PATH)
    items = brasch_config.load_curation()
    m = build_brasch.build_manifest(items, cfg)
    expected = len(json.loads(brasch_config.CURATION.read_text(encoding="utf-8"))["items"])
    assert m["count"] == len(items) == expected == len(m["items"])
    assert m["baseUrl"] == f"{FAKE_HOST}/{FAKE_PATH}"
    live = json.loads((brasch_config.REPO / "site" / "manifest.json").read_text(encoding="utf-8"))
    live_keys = set(live[0]) - {"aic_id"}
    for i, entry in enumerate(m["items"]):
        assert set(entry) == live_keys
        assert entry["index"] == i
    first = m["items"][0]
    assert first["title"] == "Yohaku N°61"
    assert first["year"] == "2026-10-17"
    assert first["museum"] == "X @studio_brasch"
    assert first["url"] == "https://x.com/studio_brasch/status/2111343003487060461"
    assert first["facts"][0] == (
        "Yohaku N°61, by Studio Brasch (Anders Brasch-Willumsen), posted on X on 2026-10-17."
    )
    assert "N°61" in json.dumps(m, ensure_ascii=False)


# (d) refuses to run without private config -------------------------------------

@pytest.fixture
def no_env_file(monkeypatch, tmp_path):
    for k in ("BRASCH_HOST", "BRASCH_PATH"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("BRASCH_ENV_FILE", str(tmp_path / "missing.env"))


@pytest.mark.parametrize("env", [{}, {"BRASCH_HOST": FAKE_HOST}, {"BRASCH_PATH": FAKE_PATH}])
def test_build_refuses_without_config(no_env_file, monkeypatch, env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    with pytest.raises(SystemExit):
        build_brasch.main([])
    with pytest.raises(SystemExit):
        build_shortcut.main([])


@pytest.mark.parametrize(
    "path", ["b-abc123", "0123456789abcdef0123456789abcdef", "b-REPLACE_WITH_RANDOM_HEX", "b-" + "g" * 32]
)
def test_build_refuses_bad_path(no_env_file, monkeypatch, path):
    monkeypatch.setenv("BRASCH_HOST", FAKE_HOST)
    monkeypatch.setenv("BRASCH_PATH", path)
    with pytest.raises(SystemExit):
        build_brasch.main([])


def test_placeholder_host_rejected_exactly(no_env_file):
    with pytest.raises(SystemExit):
        brasch_config.load_config({"BRASCH_HOST": "https://example.vercel.app", "BRASCH_PATH": FAKE_PATH,
                                   "BRASCH_ENV_FILE": "/nonexistent"})
    cfg = brasch_config.load_config({"BRASCH_HOST": "https://my-example-host.vercel.app",
                                     "BRASCH_PATH": FAKE_PATH, "BRASCH_ENV_FILE": "/nonexistent"})
    assert cfg.host == "https://my-example-host.vercel.app"


def test_env_file_is_read(monkeypatch, tmp_path):
    f = tmp_path / ".env"
    f.write_text(f"# private\nBRASCH_HOST={FAKE_HOST}/\nexport BRASCH_PATH='{FAKE_PATH}'\n")
    cfg = brasch_config.load_config({"BRASCH_ENV_FILE": str(f)})
    assert cfg.manifest_url == f"{FAKE_HOST}/{FAKE_PATH}/manifest.json"


# shortcut action graph, with a shortcutkit stub ---------------------------------

def _stub_shortcutkit():
    class Shortcut:
        def __init__(self, name, color=None):
            self.name, self.actions = name, []

        def action(self, ident, **params):
            a = {"WFWorkflowActionIdentifier": ident, "WFWorkflowActionParameters": params}
            self.actions.append(a)
            return a

    return types.SimpleNamespace(
        Shortcut=Shortcut,
        ref=lambda action, name: ("ref", id(action), name),
        text=lambda *parts: ("text",) + parts,
        current_date=lambda: ("current_date",),
    )


def test_shortcut_action_graph():
    sk = _stub_shortcutkit()
    murl = f"{FAKE_HOST}/{FAKE_PATH}/manifest.json"
    s = build_shortcut.brasch_shortcut(sk, murl)
    ids = [a["WFWorkflowActionIdentifier"].removeprefix("is.workflow.actions.") for a in s.actions]
    assert ids == [
        "comment", "url", "downloadurl", "detect.dictionary", "getvalueforkey", "getvalueforkey",
        "format.date", "math", "url", "downloadurl", "posters.get", "wallpaper.set",
    ]
    P = [a["WFWorkflowActionParameters"] for a in s.actions]
    by_name = {p.get("CustomOutputName"): (a, p) for a, p in zip(s.actions, P)}

    def r(name):
        return ("ref", id(by_name[name][0]), name)

    assert FAKE_HOST not in P[0]["WFCommentActionText"]
    assert P[1]["WFURLActionURL"] == ("text", murl)
    assert P[2]["WFURL"] == r("Manifest URL") and P[2]["WFHTTPMethod"] == "GET"
    assert P[3]["WFInput"] == r("Manifest")
    assert (P[4]["WFDictionaryKey"], P[4]["CustomOutputName"], P[4]["WFInput"]) == ("count", "Count", r("Dictionary"))
    assert (P[5]["WFDictionaryKey"], P[5]["CustomOutputName"], P[5]["WFInput"]) == ("baseUrl", "Base URL", r("Dictionary"))
    assert P[6]["WFDateFormat"] == "D" and P[6]["WFDateFormatStyle"] == "Custom"
    assert P[7]["WFScientificMathOperation"] == "Modulus"
    assert P[7]["WFScientificMathOperand"] == r("Count")  # not a hard-coded number
    assert P[7]["WFInput"] == r("Day of Year")
    assert P[8]["WFURLActionURL"] == ("text", r("Base URL"), "/", r("Index"), ".jpg")
    assert P[9]["WFURL"] == r("Painting URL") and P[9]["CustomOutputName"] == "Painting"
    assert P[10]["WFPosterType"] == "Current"
    wp = P[11]
    assert wp["WFInput"] == r("Painting")
    assert wp["WFSelectedPoster"] == r("Current Wallpaper")
    assert wp["WFWallpaperLocation"] == ["Lock Screen", "Home Screen"]
    assert wp["WFWallpaperShowPreview"] is False
    assert wp["WFWallpaperSmartCrop"] is False
    assert wp["WFWallpaperPerspectiveZoom"] is False
