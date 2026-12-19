# satlapse — project plan

Status: **approved** 2026-12-17 · All milestones built; first release is 0.1.0. Design: [ARCHITECTURE.md](ARCHITECTURE.md), [UI mockup](design/README.md)

## 1. Vision

A local web app that turns free satellite imagery into clean timelapse videos of any place you search for or pick on a map. Typical uses:

- **Watching a place change:** a street over a year or two, a neighbourhood being built, a city growing since 1984.
- **Sharing:** good-looking, small videos in 16:9, 1:1 or 9:16, ready to post.
- **Exploring:** look at any place on Earth with sensible defaults and few settings.

Analysis (index charts, CSV export, change statistics) is **not** a v1 goal.

## 2. Who it is for

- **Developers first:** clone from GitHub, install one tool (`uv`), run one command.
- **Non-technical users later:** keep the door open for a packaged double-click `.exe`, but don't build it in v1.
- **Platforms:** Windows is tested and documented. Mac and Linux are best-effort: we avoid Windows-only code but don't claim support until someone tests it.

## 3. Principles

1. **Legally clean, fully open source.** The repo is Apache-2.0. Every dependency, data source, map tile service and font must be usable by anyone, including commercially, under its own terms. Licences are checked before anything is added, and anything doubtful is flagged first. No GPL/AGPL/LGPL dependencies, and FFmpeg is never bundled.
2. **Attribution everywhere it's due:** on every frame and video, on the map, and in the README.
3. **No secrets or personal details** in code, config, tests or docs. Optional credentials (future providers) come only from environment variables, and `.env` is git-ignored.
4. **Honest about the data.** The UI says what a pixel is (10 m or 30 m) and how many usable frames to expect, and why frames were dropped.
5. **Simple to understand.** Dark, modern, clean UI. Plain language over remote-sensing jargon: every view explains what you're looking at.
6. **Pluggable imagery sources,** so a higher-resolution provider can be added later without restructuring.

## 4. Scope

### v1 (must have)

| Area | Feature |
|---|---|
| **Find a place** | Place search (address, suburb, city) and coordinates; dark street map with a satellite toggle. |
| **Pick the area** | The box on the map **has the shape of the video** (16:9, 1:1 or 9:16). Drag to move, drag corners to resize. It's clearly visible and always shows its size in km, its pixel size and the resolution. |
| **Saved places** | Star a place with its box and settings, reopen it in one click, and re-render from cache without downloading again. |
| **Satellites** | **Sentinel-2:** 10 m, 2017 to today, about every 5 days. **Landsat:** 30 m, 1984 to today, about every 8–16 days, for long-term change. Season filter (for example only dry-season months). |
| **Preview before download** | Before committing: number of passes found, estimated clear frames, download size and estimated time. Adjust dates or area, then go. |
| **Frames** | One frame per clear pass, or cloud-free **monthly** / **yearly** blends (where they add value, mainly for long or cloudy runs). |
| **Cloud handling** | Automatic screening with the reasons shown, then **frame review**: a grid of all frames where you untick bad ones (a missed cloud, haze) or rescue rejected ones before the video is built. |
| **Views** | True colour by default. A few alternative views (for example vegetation, water, built-up), each with a one-line plain-language explanation and a legend. |
| **Runs** | Background job with live progress, **cancel button**, history of past runs. |
| **Player** | Play/pause, scrub, step through frames, keyboard shortcuts. |
| **Before/after compare** | A swipe slider between any two frames of a run. |
| **Share-ready export** | Aspect ratio (fixed by the box), optional title card, speed control, optional crossfade between frames. **MP4** (encoded in the browser), **animated WebP / GIF**, and a ZIP of the frames. Date and attribution stamped on every frame. |

### Later (designed for, not built in v1)

- **Higher-resolution sources:** for example Esri World Imagery Wayback (sub-metre, a few captures per year; its terms need checking first), or commercial providers with your own API key. This is the main reason for pluggable sources.
- Bring your own imagery (GeoTIFF or drone).
- Packaged Windows `.exe`.
- Analysis extras: index charts, CSV, change maps with % changed.
- Self-contained HTML page to share a run.

### Not planned

Accounts, a cloud-hosted service, multi-user use, mobile apps.

## 5. Data sources and licences

| Use | Source | Licence / terms | Notes |
|---|---|---|---|
| Sentinel-2 L2A imagery | Microsoft Planetary Computer STAC (anonymous, signed URLs); fallback Element84 Earth Search | Copernicus data: free, open, attribution **"Contains modified Copernicus Sentinel data YYYY"** | 10 m; BOA offset from processing baseline 04.00 (Jan 2022). |
| Landsat C2 L2 imagery | Microsoft Planetary Computer | USGS: public domain, credit requested: **"Landsat imagery courtesy of the U.S. Geological Survey"** | 30 m; 1984 onwards. |
| Street basemap | **OpenFreeMap** (vector tiles, no key, no limits stated) | Attribution: "OpenFreeMap © OpenMapTiles Data from OpenStreetMap" (added automatically by the map library) | Provided as-is with no uptime promise, so the tile URL is configurable. |
| Satellite basemap toggle | **EOX Sentinel-2 Cloudless 2016** | **CC BY 4.0**: "Sentinel-2 cloudless – s2maps.eu by EOX IT Services GmbH (Contains modified Copernicus Sentinel data 2016 & 2017)" | Only the 2016 layer is CC BY. 2018+ layers are **non-commercial** and must not be used. The imagery is older, but enough to find your street. |
| Place search | **Nominatim** (OpenStreetMap) | Usage policy: ≤ 1 request/s, identifying User-Agent, caching, no autocomplete, attribution | Proxied through the local server with a cache and rate limit. Endpoint is configurable. |

We don't use Google imagery or tiles (their terms forbid this kind of use), and we don't use anything that needs scraping.

## 6. Technology (confirmed in [ARCHITECTURE.md](ARCHITECTURE.md))

| Part | Choice | Licence | Why |
|---|---|---|---|
| Setup and running | **uv**: `uv run satlapse` | MIT/Apache | One tool installs the right Python and all dependencies on first run. No venv steps. |
| Language | Python (version pinned in `.python-version`, managed by uv) | PSF | All the satellite and geodata libraries are in Python. |
| Imagery | pystac-client, planetary-computer, odc-stac, rasterio (Windows wheels include GDAL), numpy | Apache / MIT / BSD | Proven in the POC. |
| Images | Pillow (frames, GIF, animated WebP) | MIT-CMU | |
| Server | FastAPI + Uvicorn, bound to 127.0.0.1 only; live progress via Server-Sent Events | MIT / BSD | Small and well known. |
| Front end | **No build step:** plain ES modules, small vendored libraries | | Nobody needs Node to run or edit the page. |
| Map | **MapLibre GL JS** | BSD-3 | Vector tiles look crisp in dark mode, and the drag/resize box is easy to build. |
| MP4 | **Browser WebCodecs** + mediabunny muxer, with FFmpeg as an optional server-side fallback if installed | MPL-2.0 | No bundled codec: the browser's own encoder does the work. |
| Storage | Files under `./data` (cache, runs, `places.json`), overridable with `SATLAPSE_DATA_DIR` | | No database needed. |
| Tests | pytest with fakes, no network; GitHub Actions on Windows (plus Linux, cheap) | MIT | |

## 7. Lessons carried over from the POC

1. The cloud mask (SCL) misses small clouds. Use a separate strict limit on opaque "cloud cores", and give the user frame review as the final say.
2. Blends must pick **whole observations per pixel** (closest to a long-term blue reference), never average bands across dates.
3. Landsat's mask flags the same city roofs on every pass. Clear flags that persist through a year, and treat QA 0 / zero reflectance as no data (stripes from Landsat 7's scan-line corrector failure).
4. Load with `dtype="uint16"` (0 = no data). Use a global warnings filter, not `catch_warnings`, in threads.
5. Small boxes at 30 m are tiny images: upscale before stamping text.
6. Memory grows as scenes × pixels: keep a guard, or process lazily.
7. Send `Cache-Control: no-cache` for the page and its static files.
8. Don't edit code or restart the server while a job runs.

## 8. Milestones

Each milestone ends with tests passing, a real run, a browser check (desktop and ~375 px width, clean console), a commit, and a **stop for your review**. The README and packaging are only updated when you ask.

| # | Milestone | You can… |
|---|---|---|
| M0 | **Plan** (this document) | agree on scope |
| M1 | **Design:** clickable dark UI mockup, architecture note, final licence check of chosen libraries | see and click through the app before it exists |
| M2 | **Skeleton:** uv project, licence files, server, page, map with search, aspect box and saved places | find your street and frame it |
| M3 | **Sentinel-2 engine:** preview estimate, download, cache, cloud screening, frames | get real frames for a box |
| M4 | **Runs in the UI:** progress, cancel, history, frame review, player, MP4/WebP/GIF/ZIP export | make and download your first timelapse |
| M5 | **Landsat, season filter, monthly/yearly blends** | watch your city since 1984 |
| M6 | **Views with explanations, before/after compare** | explore and compare |
| M7 | **Share polish and release:** title card, crossfade, speed; README, third-party notices; first GitHub push (signed in as kcow3) | share it |

## 9. Risks and open items

- **Resolution expectations:** at 10 m a 16:9 box 3 km wide is only 300 × 169 pixels. Upscaled to 1080p it will look soft. The UI should say this, and it's why pluggable high-res sources matter.
- **Missed clouds:** frame review is the safety net.
- **Free services can change** (OpenFreeMap, Nominatim, Planetary Computer). Endpoints are configurable, and Sentinel-2 has a fallback provider.
- **Browser MP4 encoding** needs WebCodecs (current Edge and Chrome on Windows). The fallbacks are WebP/GIF and optional external FFmpeg.
- **Long Landsat runs** (hundreds of scenes) take minutes. The preview estimate and the cache make this predictable.

## 10. Repository and process

- Repo `satlapse` under GitHub account **kcow3**. Licence **Apache-2.0**.
- Commits per milestone as `kcow3 <27766536+kcow3@users.noreply.github.com>` (repo-local config).
- Before any GitHub action (creating the repo, pushing), the user signs in to the GitHub CLI with the kcow3 account.
