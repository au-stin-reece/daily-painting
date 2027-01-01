# Daily Painting

Daily Painting sets an iPhone wallpaper to one public-domain painting a day. A Shortcut downloads that day's JPEG from the site. The Python scripts in `pipeline/` build the 90 images and the unsigned shortcut.

The live images are `https://daily-painting.vercel.app/0.jpg` through `https://daily-painting.vercel.app/89.jpg`. The manifest is `https://daily-painting.vercel.app/manifest.json`.

## Daily index

`index` = (1-based day of year in America/Los_Angeles) mod 90.

The file for that index is `{index}.jpg`. January 1 is day 1, so the file is `1.jpg`. When the day of year is a multiple of 90, the file is `0.jpg`.

The shortcut formats the iPhone's current date with the `D` pattern (day of year). Set the iPhone time zone to America/Los_Angeles so that day number matches this rule.

## Current batch: 2027 Q1

The 2027 Q1 batch contains 11 paintings from the Art Institute of Chicago, 74 CC0 paintings from the Cleveland Museum of Art, and 5 CC0 paintings from The Metropolitan Museum of Art. The ordered selection and catalog records are in `curation/2027-q1.json`. Rebuild these wallpapers with the same renderer:

```
python3 pipeline/build_batch.py curation/2027-q1.json
```

This downloads the curated sources into `sources/full/`, renders them, and replaces the files in `site/`. Add `--offline` to use only cached sources. In the manifest, Cleveland and Met paintings have `aic_id: null`; their museum record is identified by `url`.


## Pipeline

Run these commands from the repo root. `work/` and `sources/` are local output and are not in git.

1. Run `python3 pipeline/harvest_aic.py`. It writes `work/aic-meta.json` and thumbnails.
2. Copy `curation/aic-keepers.json` to `work/aic-keepers.json`.
3. Run `python3 pipeline/build_sources.py`. It downloads full images into `sources/full/`.
4. Run `python3 pipeline/render_all.py`. It writes wallpapers under `work/renders/`.
5. Copy `curation/final-ids.json` to `work/final-ids.json`.
6. Copy `curation/aic-descriptions.json` to `work/aic-descriptions.json`.
7. `pipeline/assemble_site.py` deletes every file already in `site/`. Run `python3 pipeline/assemble_site.py` only after steps 5 and 6. It writes `site/0.jpg` through `site/89.jpg`, `site/manifest.json`, and `site/README.txt`.
8. Set `SHORTCUTKIT_VENDOR` to the directory that contains the `shortcutkit` Python package. Keep that directory outside this repo.
9. Run `python3 pipeline/build_daily_painting.py`. It writes `Daily Painting unsigned.shortcut` in the repo root. Pass another directory as the first argument to write elsewhere.

`pipeline/build.py` writes a one-image test shortcut and uses the same `SHORTCUTKIT_VENDOR` variable.

The shortcut already built for install is `pipeline/daily-painting-unsigned.shortcut`.

## Install the shortcut

On a Mac, sign the unsigned shortcut. Signing with `people-who-know-me` lets your own devices import it.

```
shortcuts sign --mode people-who-know-me --input pipeline/daily-painting-unsigned.shortcut --output "Daily Painting.shortcut"
```

AirDrop `Daily Painting.shortcut` to the iPhone and open it. Add the shortcut.

Create a Personal Automation so the shortcut runs every day.

1. Open Shortcuts and tap Automation.
2. Create a Time of Day automation and set it to repeat every day.
3. Add the action Run Shortcut and choose Daily Painting.
4. Turn off Ask Before Running, or choose Run Immediately, so the shortcut runs without a prompt.

## Images

The paintings are open-access public-domain works from the Art Institute of Chicago and CC0 works from the Cleveland Museum of Art and The Metropolitan Museum of Art.

## Studio Brasch variant

A second, private variant of the shortcut uses only images from Studio Brasch's Yohaku series (Anders Brasch-Willumsen, X [@studio_brasch](https://x.com/studio_brasch)). The images are (c) Studio Brasch. They are fetched at build time and are not in this repo. The hosting location (`BRASCH_HOST`) and the unlisted path (`BRASCH_PATH`) are private config. They live in environment variables or the gitignored `pipeline/brasch/.env`; `pipeline/brasch/.env.example` shows the shape with placeholders.

What is committed: `pipeline/brasch/curation.json` (100 public X post ids and media ids, in wallpaper order; the count is read from this file, never hard-coded) and the scripts. Everything the scripts write goes under `build/brasch/`, which is gitignored.

```
cp pipeline/brasch/.env.example pipeline/brasch/.env   # then fill in the real values
python3 pipeline/brasch/fetch_brasch.py                 # originals -> build/brasch/sources/
python3 pipeline/brasch/build_brasch.py                 # renders + manifest -> build/brasch/site/
SHORTCUTKIT_VENDOR=/path/outside/repo python3 pipeline/brasch/build_shortcut.py [OUT_DIR]
```

Environment variables set on the command line win over `.env`. `fetch_brasch.py` fully decodes every download before an atomic write, re-checks cached files, retries transient errors (network, TLS, 429, 5xx) and fails fast on other 4xx. Both `fetch_brasch.py` and `build_brasch.py` accept `--only N` for a one-image run (`build_brasch.py --only` skips the manifest).

- `render_fit.py` scales the whole artwork to the 1206x2622 canvas width, bottom-aligns it, and continues the artwork's own backdrop upward behind the clock. Nothing is cropped or altered. Where a subject touches the art's top edge, the extension uses the backdrop estimate instead of carrying that edge upward, so the subject ends at the art's border.
- `build_brasch.py` writes `build/brasch/site/$BRASCH_PATH/<index>.jpg`, `manifest.json` (`{"count", "baseUrl", "items"}`), `list.json` (the items list alone), plus `build/brasch/site/robots.txt` and `vercel.json` (noindex headers). It refuses to run unless `BRASCH_HOST` is set and `BRASCH_PATH` is `b-` plus at least 32 hex characters.
- `build_shortcut.py` writes `<OUT_DIR>/Daily Painting Brasch unsigned.shortcut`; `OUT_DIR` defaults to `build/brasch/`. The shortcut downloads the manifest, reads `count` and `baseUrl`, and picks `(day of year) mod count`, so the image count is never hard-coded. It ends with the same Set Wallpaper Photo actions as the main shortcut.
- The Brasch shortcut has been built with shortcutkit and signed, but it has not yet been tested on a phone. Run it on a device before relying on it or adding the daily automation.
- Tests: `python3 -m pytest pipeline/brasch/tests` (numpy, Pillow, pytest; no network).
