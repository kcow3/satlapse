# satlapse

Make timelapse videos of any place on Earth from free satellite imagery.

Search for a place or drag a box on the map, pick a time span, and satlapse turns the
satellite passes over that area into a video you can watch, compare and share. It runs
as a small web app on your own computer, with no account or API key needed.

![Palm Jumeirah, Dubai, rising from the sea between 1999 and 2026](docs/images/palm-jumeirah.webp)

*Palm Jumeirah, Dubai, 1999 to 2026: one Landsat blend per year, made and exported with
satlapse. Landsat imagery courtesy of the U.S. Geological Survey.*

That is the **natural colour** view. The other four bring out things the eye would miss:

| Infrared: forest lost | Plant health: crops through the seasons |
|---|---|
| ![Rainforest in Rondônia, Brazil, giving way to farms between 1986 and 2026](docs/images/rondonia-infrared.webp) | ![Round irrigated fields in Kansas, USA, greening and fading month by month](docs/images/kansas-plant-health.webp) |
| **Rondônia, Brazil, 1986 to 2026.** Healthy plants glow red, so cleared rainforest shows up as pale farmland. *Landsat, yearly.* | **Kansas, USA, 2025 to 2026.** Round, irrigated fields darken as crops grow and fade after harvest. *Sentinel-2, monthly.* |
| **Water: a drought and a recovery** | **Built-up: a growing city** |
| ![Theewaterskloof Dam, South Africa, shrinking by 2018 and filling again](docs/images/theewaterskloof-water.webp) | ![Manaus, Brazil, spreading into the forest between 1988 and 2026](docs/images/manaus-built-up.webp) |
| **Theewaterskloof Dam, South Africa, 2014 to 2026.** Cape Town's largest reservoir shrinks to its lowest in 2018, then fills again. *Landsat, yearly.* | **Manaus, Brazil, 1988 to 2026.** The city spreads in red while a protected forest reserve stays blue. *Landsat, every second year.* |

*All made with satlapse, with a few hazy or striped frames left out by hand. Landsat imagery
courtesy of the U.S. Geological Survey. Kansas contains modified Copernicus Sentinel data
2025–2026.*

See the [changelog](CHANGELOG.md) for what is in each release.

## What it does

- **Two satellites:** Sentinel-2 (10 m pixels, 2017 to today) for detail, and Landsat
  (30 m pixels, 1984 to today) for decades of change
- **Cloud screening**, with every frame open for review: keep or drop any frame by hand
- **Monthly and yearly blends** that combine clear pixels into one cloud-free picture,
  plus a season filter
- **Views explained in plain language:** natural colour, infrared, plant health, water,
  built-up areas
- **Before/after compare:** swipe between any two frames
- **Share-ready export** as MP4, WebP or GIF, in 16:9, 1:1 or 9:16
- **English and Czech:** switch with **EN / CZ** at the top right. Words drawn on the frames
  themselves (month names, legends and credits) stay in English

| Frame a place | Review, compare and export |
|---|---|
| ![The Create page: a box on the map, with the settings and the preview](docs/images/create.jpg) | ![The Studio: a before/after swipe between 2001 and 2026](docs/images/studio.jpg) |

*Map pictures: Sentinel-2 cloudless 2016 by EOX IT Services GmbH (CC BY 4.0), OpenFreeMap,
© OpenMapTiles, data © OpenStreetMap contributors. Frames: U.S. Geological Survey.*

## Quick start

You need [uv](https://docs.astral.sh/uv/getting-started/installation/) and
[git](https://git-scm.com/). uv installs everything else.

```powershell
git clone https://github.com/kcow3/satlapse.git
cd satlapse
uv run satlapse
```

The first start downloads about 275 MB of Python packages, so give it a few minutes;
after that it starts in seconds. Your browser opens at <http://127.0.0.1:8000>. Stop the
app with `Ctrl+C`. To update it later, run `git pull` and start it again.

- If port 8000 is in use, try `uv run satlapse --port 8001`.
- Use `--no-browser` to keep the browser from opening by itself.
- satlapse is tested on Windows 11. macOS and Linux should work but are not tested yet.
- It needs Python 3.12 or newer. uv uses a Python you already have, or installs one.

> **Windows with Smart App Control:** Smart App Control blocks unsigned programs,
> including the Python builds that uv downloads. If you see "An Application Control
> policy has blocked this file", install Python from [python.org](https://www.python.org/downloads/)
> (it is signed), delete the `.venv` folder, and run `uv run satlapse` again.

## Using it

1. **Place:** search for a town, street or coordinates, or drag the box on the map.
   Drag a corner to resize it. If you move the map away from the box, **Move box here**
   brings it along. The box always has the shape of the video.
2. **Satellite:** Sentinel-2 for detail, Landsat for long history.
3. **Time span** and, if you like, a **season**. Picking only the dry months gives clearer
   skies and colours you can compare from year to year.
4. **Frames:** every clear pass, one per month or one per year. A monthly or yearly
   frame is a **blend**: for each pixel it takes the clearest view from that period's
   passes, so clouds on one day and shadows on another both disappear. Only the
   clearest few passes of each period are downloaded.
5. **View:** each one explains what you are looking at.

For change over decades, pick **Landsat**, **One per year** and the dry months: each
year then gives one comparable, cloud-free picture. Landsat's pixels are 30 m, so a
box of 10 km or more looks much sharper than a street-sized one.

Two things to expect with Landsat: from mid-2003 to 2012 some places were mostly seen by
Landsat 7, whose damaged scanner leaves faint stripes, and open water changes colour
around 2013, when Landsat 8 takes over. Both come from the source imagery.

Press the ☆ star to keep a place under **Places**. Give the place a name before you
make the video: exports are named after it.

The **Preview** at the bottom of the panel updates as you change settings. It shows how
many passes the satellite made, about how many clear frames to expect, and the download
size and time, with a chart of clear and cloudy passes. Passes you have already
downloaded are judged by the real cloud check, so the numbers become exact.

### Making and exporting a timelapse

Press **Make timelapse**. The **Studio** opens and shows the progress: finding passes,
downloading, then checking clouds and making frames, which appear in the strip as they
are made. **Cancel** stops it within a second. Imagery downloaded so far is kept, so
trying again is quicker.

When it is done:

- **Review the frames.** Press play to watch it at the speed it will export, and click the
  picture or press Space to pause. Each frame in the strip is ticked if it is in the video. Untick a frame with a cloud the check
  missed, or tick one back in. The X key does the same for the frame on screen.
  Leaving a frame out shows why, and **Details** sums up the reasons.
- **Show as** another view at the top of the Studio: infrared, plant health, water or
  built-up. The frames are redrawn from the imagery already downloaded, in seconds,
  and your frame choices stay. Views with a colour scale carry its legend on every
  frame, and **Details** explains what the colours mean. Exports use the view on
  screen.
- **Compare** puts two frames side by side under a divider you drag. Pick the before
  and after frames below the picture; it starts with the first and the last.
  **See it sharper** opens the same place in [Esri World Imagery
  Wayback](https://livingatlas.arcgis.com/wayback/), a free website where you can swipe between
  much sharper pictures, often good enough to see houses. It is only a link: Esri's terms do
  not let satlapse load those pictures or put them in your video.
- **Export** in the panel on the right:

  | Format | Good for | Made by |
  |---|---|---|
  | MP4 | Sharing anywhere | Your browser's own video encoder (current Edge or Chrome) |
  | WebP | Small looping animations in chats | satlapse |
  | GIF | Works everywhere, but large | satlapse |
  | ZIP | The frames as PNGs, with a note of the imagery credits | satlapse |

  Pick the size (Full HD, HD or the original pixels), the speed, a pause on the last
  frame and an optional title card. Every frame keeps its date and the imagery credit,
  as the data licences require.

  Two switches keep the video smooth, and both start on:
  - **Smooth transitions** fade each frame into the next. They make GIFs about three
    times larger, so turn them off for a small GIF.
  - **Steady light** evens out the brightness and colour that haze, sun height and
    different satellites change from frame to frame. Each frame gets one brightness and
    contrast change per colour, matched to the frames around it, so real changes on the
    ground stay. Turn it off to see the pictures as the satellite took them. Timelapses made
    before this was added start with it off; switching it on redraws them, without a new
    download.

  When the file is made, a **Download** button appears above the export button and stays
  there. Earlier exports are listed under **Your files**.
- If your browser cannot make MP4 and [FFmpeg](https://ffmpeg.org/) is installed,
  satlapse uses FFmpeg instead. FFmpeg is optional and never included with satlapse.
- Exports are kept with the run. **History** lists past runs to open again or
  delete. It keeps the last 20: older ones are deleted with their exports, so download
  the videos you want to keep.

### From the command line

`satlapse estimate` shows the preview, and `satlapse run` downloads the imagery and
makes the frames:

```powershell
uv run satlapse run --place "My street" --start 2025-01-01 --end 2025-12-31
```

- `--place` takes a place you saved with the star. Without it, use `--lat`, `--lon`
  and `--width` (km), or leave all three out for the default place.
- `--source landsat` goes back to 1984. `--frames monthly` or `--frames yearly` makes
  blends; Landsat makes yearly blends unless you say otherwise.
- `--months 6,7,8` keeps one season, and `--strict relaxed|balanced|strict` sets the
  cloud check.
- `--view infrared|plants|water|builtup` colours the frames in another view.
- Frames go to `data/runs/<date-time>/frames/` as PNGs. Each is stamped with its date
  and the imagery credit. `run.json` in the run folder says why any frame was left out.
  The run also shows in the app's History, ready to review and export.
- Downloads are kept in `data/cache`. Running again, or with other settings, takes
  seconds and downloads nothing twice.

`uv run satlapse run --help` lists every option.

## Your data and privacy

- The app listens only on `127.0.0.1`, so other computers cannot reach it. It also refuses
  requests from other websites open in your browser.
- Saved places, downloaded imagery (`data/cache`) and runs (`data/runs`) live in the
  `data` folder next to where you run it. git ignores that folder. Deleting
  `data/cache` is always safe; it only means downloading again.
- Only these services are contacted:
  - **OpenFreeMap:** street map tiles.
  - **EOX:** satellite map tiles.
  - **Nominatim / OpenStreetMap:** place search, only when you press Enter, at most
    once per second.
  - **Microsoft Planetary Computer**, or **Element84 Earth Search** if that fails
    (Sentinel-2 only): finding and downloading satellite imagery for your box and
    dates. Only the box is read from each image.
- **See it sharper** in Compare opens Esri's website in a new tab, with the location of your
  box in the address. satlapse itself never contacts Esri.

## Settings

All settings are optional environment variables.

| Variable | Default | What it does |
|---|---|---|
| `SATLAPSE_DATA_DIR` | `./data` | Where places, imagery and videos are stored |
| `SATLAPSE_PORT` | `8000` | Port for the local web app |
| `SATLAPSE_STREET_STYLE` | OpenFreeMap dark | MapLibre style URL for the street map |
| `SATLAPSE_SATELLITE_TILES` | EOX Sentinel-2 cloudless 2016 | Tile URL for the satellite map |
| `SATLAPSE_NOMINATIM_URL` | nominatim.openstreetmap.org | Place search endpoint, e.g. your own Nominatim server |
| `SATLAPSE_FFMPEG` | `ffmpeg` on PATH | FFmpeg program to use for MP4 when the browser cannot |

## Development

```powershell
uv run python -m pytest
```

- The tests make no network calls.
- `uv run pytest` works too, unless Windows Smart App Control blocks its unsigned
  launcher; `python -m pytest` avoids that.
- The front end is plain JavaScript modules with no build step, in
  `src/satlapse/web/static`.
- Translations are in `src/satlapse/web/static/lang`, keyed by the English text. A test lists
  any text that has no translation yet; `js/i18n.js` says how to add a language.
- The plan, design and architecture are in [`docs/`](docs/):
  - [PLAN.md](docs/PLAN.md)
  - [ARCHITECTURE.md](docs/ARCHITECTURE.md)
  - the [clickable design mockup](docs/design/)

## Roadmap

| | Milestone | Status |
|---|---|---|
| M1 | Design: clickable mockup, architecture, licence review | done |
| M2 | Skeleton: map, search, video-shaped box, saved places | done |
| M3 | Sentinel-2 engine: estimate, download, cloud screening, frames | done |
| M4 | Runs in the app: progress, frame review, player, export | done |
| M5 | Landsat, season filter, monthly and yearly blends | done |
| M6 | Views with explanations, before/after compare | done |
| M7 | Share polish and first release | done |

## Credits and attribution

- Contains modified Copernicus Sentinel data, processed by satlapse.
- Landsat imagery courtesy of the U.S. Geological Survey.
- Map data © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors.
  Map tiles by [OpenFreeMap](https://openfreemap.org/) and © [OpenMapTiles](https://openmaptiles.org/).
- Satellite map layer: [Sentinel-2 cloudless 2016](https://s2maps.eu) by EOX IT Services
  GmbH, licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- Place search by [Nominatim](https://nominatim.org/) / OpenStreetMap.
- Map rendering by [MapLibre GL JS](https://maplibre.org/) (BSD-3-Clause), included
  unmodified.
- MP4 files are put together by [mediabunny](https://github.com/Vanilagy/mediabunny)
  (MPL-2.0), included unmodified, around the video your browser encodes.

[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) lists all third-party software and its
licences.

## Licence

[Apache License 2.0](LICENSE)
