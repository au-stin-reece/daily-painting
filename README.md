# Daily Painting

Daily Painting sets an iPhone wallpaper to one public-domain painting a day. A Shortcut downloads that day's JPEG from the site. The Python scripts in `pipeline/` build the 90 images and the unsigned shortcut.

The live images are `https://daily-painting.vercel.app/0.jpg` through `https://daily-painting.vercel.app/89.jpg`. The manifest is `https://daily-painting.vercel.app/manifest.json`.

## Daily index

`index` = (1-based day of year in America/Los_Angeles) mod 90.

The file for that index is `{index}.jpg`. January 1 is day 1, so the file is `1.jpg`. When the day of year is a multiple of 90, the file is `0.jpg`.

The shortcut formats the iPhone's current date with the `D` pattern (day of year). Set the iPhone time zone to America/Los_Angeles so that day number matches this rule.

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

The paintings are open-access works from the Art Institute of Chicago. They are public domain.
