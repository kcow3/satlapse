# satlapse — architecture

Status: **implemented, version 0.1.0** · 2026-12-19 · goes with [PLAN.md](PLAN.md) and the [UI mockup](design/README.md)

## 1. Shape of the app

One Python process on your computer. It serves the web page and the API on `127.0.0.1` only, runs one imaging job at a time in a background thread, and keeps everything in a local data folder. The browser does the parts browsers are good at: the map, playback, the before/after swipe and MP4 encoding.

```mermaid
flowchart LR
  subgraph Browser
    UI[Page: map, studio, places, history]
    ENC[MP4 encoder<br/>WebCodecs + mediabunny]
  end
  subgraph "satlapse (Python, 127.0.0.1)"
    API[FastAPI routes + SSE progress]
    JOB[Job runner<br/>one job, cancellable]
    SRC[Imagery sources<br/>Sentinel-2, Landsat, later: more]
    PROC[Clouds, blends, views, render, compose]
    DATA[(data/<br/>cache, runs, places)]
  end
  STAC[(Planetary Computer /<br/>Earth Search STAC)]
  NOM[(Nominatim)]
  TILES[(OpenFreeMap, EOX tiles)]
  UI <--> API
  UI --> TILES
  API --> JOB --> SRC --> STAC
  JOB --> PROC --> DATA
  API --> NOM
  UI --> ENC
  ENC -->|finished MP4| API
```

Starting it is `uv run satlapse` (opens the browser at `http://127.0.0.1:8000`). `uv run satlapse --help` lists the CLI commands for scripting the same pipeline without the page.

## 2. Code layout

```
pyproject.toml            package "satlapse", Python pinned via .python-version, uv.lock committed
src/satlapse/
  __main__.py, cli.py     `satlapse` (serve, default), `satlapse run …`, `satlapse estimate …`
  settings.py             data dir, port, endpoints; env vars SATLAPSE_*; no secrets in code
  models.py               pydantic models shared by API, CLI and jobs (Area, RunConfig, Frame, ExportConfig…)
  area.py                 centre + width + aspect → bbox, UTM CRS, pixel grid
  sources/
    base.py               ImagerySource protocol, Pass, Scene, Quality classes
    registry.py           available sources by key
    sentinel2.py          Planetary Computer (Earth Search fallback), BOA offset
    landsat.py            Planetary Computer Collection 2 L2 (Landsat 4–9), QA_PIXEL → quality classes, Landsat 7 stripes
  catalog.py              finds passes through a source; search results reused for an hour; season applied after
  cache.py                per-pass scene cache (atomic writes), lookup by grid
  estimate.py             search-only preview: passes, expected clear frames, size, time, buckets, warnings
  pipeline.py             a run: find, download (4 workers, retries), check clouds, make frames; progress + cancel
  clouds.py               cloud screening, cloud cores, same-day duplicates
  blend.py                monthly / yearly blends (whole observation per pixel), gap fill
  views.py                band views and indices, colour ramps, legends, plain-language text
  render.py               frame images in each view (upscale, date + credit stamps, legend)
  compose.py              export sequence: output size, title card, crossfade blends, hold
  exporters.py            GIF and animated WebP (Pillow); MP4 via optional external FFmpeg
  jobs.py                 job runner: stages, progress events, cancellation, one at a time
  runs.py                 run folders, run.json, frame selection, history pruning
  places.py               saved places (places.json)
  geocode.py              Nominatim proxy (1 req/s, cache, identifying User-Agent)
  web/
    app.py                FastAPI app, routes, static files, no-cache headers
    static/               index.html, css/, js/ (ES modules, no build step), vendor/
tests/                    pytest; fakes for STAC, HTTP and imagery; never touches the network
docs/                     PLAN.md, ARCHITECTURE.md, design/
data/                     (git-ignored) default data folder, see §6
```

## 3. Imagery sources (pluggable)

Every source implements one small interface, so a sharper provider can be added later without touching the rest:

```python
class ImagerySource(Protocol):
    key: str                      # "sentinel-2", "landsat"
    name: str                     # shown in the UI
    resolution_m: float           # native pixel size
    first_date: date              # earliest data
    max_span_years: int           # safety limit per run
    bands: frozenset[str]         # e.g. {"blue","green","red","nir","swir16","swir22"}
    needs_key: str | None         # env var holding an API key, None for free sources

    def attribution(self, year: int, platform: str | None) -> str: ...
    def search(self, area: Area, start: date, end: date, months: set[int]) -> list[Pass]: ...
    def load(self, p: Pass, grid: Grid) -> Scene: ...
```

- **One internal convention** after loading: reflectance × 10 000 as `uint16` with **0 = no data**, plus a quality map using Sentinel-2-style classes (clear, vegetation, water, cloud medium/high, cirrus, shadow, snow, no data). Sentinel-2's BOA offset and Landsat's scale and offset are applied **at load**, so nothing downstream needs per-scene offsets.
- A source lists the bands it has. Views that need a missing band are disabled in the UI, for example a future RGB-only high-resolution source.
- A source that `needs_key` reads its key from an environment variable and is hidden until the key is set.
- Search results are cached for an hour, keyed by area, dates, months and source. That makes the **preview** and the run share one search, and repeated previews are instant.

## 4. A run, step by step

| Stage | What happens | Progress shown |
|---|---|---|
| 1. Find passes | Source search (cached from the preview), season filter, scene-cloud limit. Blends keep the 8 clearest passes per period (catalogue cloud cover) | passes found |
| 2. Download | Missing passes only, 4 parallel workers, retry with backoff; only the box is read (windowed COG reads via odc-stac / rasterio) | n / total |
| 3. Check clouds | Quality map → bad fraction and opaque-cloud **cores**; duplicates per date. A blend is checked the same way after blending | left out so far |
| 4. Make frames | Dates mode: one frame per pass. Blends: per pixel, the whole observation (all bands of one pass) whose blue is closest to the clear passes' median; where no pass was clear, the same pick among every pass that saw it, marked as cloud. Render each frame in the chosen view, plus a thumbnail | n / total |

- **Cancellation:** the job checks a cancel flag between items and stops within about a second. Downloaded passes stay in the cache.
- **Steady light** (`light.py`): haze, sun height and satellite differences change the whole picture from frame to frame. During the cloud check each frame leaves a small copy (160 px) of what its view shows: three colour bands, or the index itself in an index view, because changing the two bands of a ratio one by one bends it. Each copy is then fitted with a robust line (one gain, one offset per layer) to the per-pixel median of up to 3 clear frames on each side, at most 120 days away (any distance for yearly blends), in two rounds. The frames are drawn with those numbers. Only whole-picture changes are possible, so a local change such as a new building or a flood keeps its difference from the rest. A frame with too little in common with its neighbours stays as it is.
- **Memory:** frames are produced one at a time. Blends load one period at a time, at most 16 passes, and gather one band at a time, so memory depends on box size, not run length (the largest box, 25 km of Sentinel-2 with 16 passes: about 0.75 GB at the peak, 2 s per blend).
- **Re-render** (another view, or steady light on or off) is a new, short job over cached scenes: dates frames reload their pass, blends re-blend the passes listed in the frame. Nothing is downloaded and frame choices stay. New pictures go to a side folder and replace the old ones only when all are made, so a cancelled or failed re-render changes nothing. If the cache was cleared, it says so and asks to make the run again. Another frames mode or cloud setting is a new run.
- **Frame review** is just state: `run.json` holds each frame's automatic verdict and reason, plus your include/exclude choice. Changing it re-renders nothing.

## 5. Export

One composition step in Python (`compose.py`) builds the exact image sequence for the chosen output size, title card, crossfade and hold. Each image gets a duration, so held frames are not repeated. A crossfade runs from one frame to the next without a rest (600 ms at most), one step per video frame. So that two dates never show through each other, every frame is saved with a strip of its date corner: the corner without the date, and the date alone. The fade mixes the first and puts the nearer frame's date on top. The player in the Studio does the same. Then:

- **GIF / animated WebP:** Pillow writes the file on the server, into the run's `exports/` folder.
- **MP4:** the server writes the composed images as JPEGs to `exports/.mp4/`. The browser fetches them and encodes H.264 with **WebCodecs** (the browser's own encoder: no codec ships with satlapse) at a constant 30 frames per second, which every player and sharing app accepts. It muxes the MP4 with **mediabunny** (MPL-2.0, vendored unmodified) and uploads the result to `exports/`.
  - If the browser has no H.264 encoder and FFmpeg is installed, the server encodes instead (concat list with per-picture durations, `libx264`, 30 fps). FFmpeg is found on PATH or through `SATLAPSE_FFMPEG`, and is never bundled.
- **GIF and WebP** hold every picture in memory while Pillow writes them, so an export that would need more than about 1.2 GB is refused with a readable message (smaller size, no smooth transitions, or MP4).
- **ZIP:** the frames in the video, numbered in order, with a `CREDITS.txt`.
- Every composed image carries the date and the imagery credit. The title card carries the credit too. Its text uses a font installed on the computer (Segoe UI, Helvetica, DejaVu Sans…); nothing is bundled. Where none is found, the text falls back to plain letters, which Pillow's built-in font can draw.
- Export names follow the run: `union-buildings-pretoria-2025-2026.mp4`, then `-2`, `-3`… Unfinished files end in `.part` and are never listed.

## 6. Data on disk

Default folder: `./data` next to the project (git-ignored). Override it with `SATLAPSE_DATA_DIR`.

```
data/
  cache/<source>/<grid-id>/<pass-id>.npz     one scene: bands + quality + metadata, written atomically
  runs/<YYYYMMDD-HHMMSS>/run.json            config snapshot, passes, frames (verdict, reason, included), stats
  runs/<id>/frames/<label>.png               full-size frames for the current view
  runs/<id>/thumbs/<label>.webp              filmstrip thumbnails
  runs/<id>/stamps/<label>.png               the date corner of each frame, for fades
  runs/<id>/exports/…                        GIF, WebP, MP4, ZIP (and .mp4/, pictures waiting for the browser's encoder)
  places.json                                saved places
```

- `grid-id` is a hash of the bbox, CRS and resolution. History keeps the last 20 runs; only folders matching the run-id pattern are ever deleted. The cache is never deleted automatically. Deleting `data/cache` is always safe, because it only means downloading again.

## 7. API

All JSON, under `/api`, served on `127.0.0.1` only. There is no login, so requests must come from satlapse's own page: any other `Host` name is refused (DNS rebinding), and so is a command whose `Origin` is another website.

| Method and path | Purpose |
|---|---|
| `GET /api/config` | sources (with limits and bands), views (with explanations and legends), frames modes, FFmpeg found |
| `POST /api/estimate` | preview before download: passes, expected frames, size, time, chart buckets, warnings, errors |
| `POST /api/runs` | start a run (202). 409 if a job is running, 400 with readable messages if invalid |
| `GET /api/runs`, `GET /api/runs/{id}` | history and one run (frames, verdicts, stats, exports, credits) |
| `DELETE /api/runs/{id}` | delete a run and its exports (downloads stay cached) |
| `GET /api/jobs/current` | the current or last job, or `{"status": "idle"}` |
| `GET /api/jobs/current/events` | Server-Sent Events: a snapshot (stage, counts, percent, new frames) whenever the job changes, ending when it ends; 204 when there is no job |
| `POST /api/jobs/current/cancel` | cancel |
| `PATCH /api/runs/{id}/frames` | include/exclude frames |
| `POST /api/runs/{id}/render` | `{view}` or `{steady}`: draw a finished run's frames again in another view, or with steady light on or off (job) |
| `POST /api/runs/{id}/exports` | export job: write GIF/WebP/ZIP (or MP4 with FFmpeg), or prepare the pictures for browser MP4 encoding |
| `PUT /api/runs/{id}/exports/{name}` | upload a browser-encoded MP4 (checked to be an MP4) |
| `DELETE /api/runs/{id}/exports/{name}` | delete an export |
| `DELETE /api/runs/{id}/pictures` | remove the pictures made for a browser MP4 that was cancelled |
| `GET /api/places`, `PUT /api/places` | saved places |
| `GET /api/geocode?q=` | place search via Nominatim (on submit only) |
| `GET /files/runs/{id}/…` | frames, thumbnails and exports (paths checked against the run folder) |

## 8. Front end

- Plain ES modules, no build step: `app.js` (routing, shared state), `api.js`, `map.js` (MapLibre, box, handles), `create.js`, `estimate.js`, `studio.js` (player, filmstrip, frame review, export panel), `jobs.js` (follows the current job's events), `export.js` (WebCodecs encode, loaded only when exporting MP4), `places.js`, `history.js`, `ui.js` (helpers and icons).
- Visual tokens and components follow the mockup ([design/README.md](design/README.md)).
- Vendored under `static/vendor/` with their licence files: MapLibre GL JS (BSD-3-Clause, module and worker builds plus CSS) and mediabunny (MPL-2.0). Nothing loads from a CDN.
- Basemap and tile URLs come from `/api/config`, so they can be changed without code edits.
- Static files are sent with `Cache-Control: no-cache`, so upgrades are never served stale.

## 9. Dependencies and licences

Checked 2026-12-17 (PyPI / npm metadata, wheel contents). Exact versions are pinned in `uv.lock`, and a licence report of the resolved environment is part of the M2 checks.

| Package | Licence | Role |
|---|---|---|
| pystac-client | Apache-2.0 | STAC search |
| planetary-computer | MIT | URL signing (anonymous) |
| odc-stac, odc-geo, odc-loader | Apache-2.0 | load the box from COGs onto our grid |
| rasterio | BSD-3-Clause | GDAL bindings (see the native libraries note below) |
| pyproj | MIT | CRS/UTM maths |
| numpy | BSD-3-Clause (+ permissive bundled parts) | arrays |
| xarray | Apache-2.0 | odc-stac output |
| dask | BSD-3-Clause | pulled in by odc-stac |
| Pillow | MIT-CMU (HPND) | PNG, GIF, WebP, text stamps |
| FastAPI, pydantic | MIT | API, models |
| Uvicorn | BSD-3-Clause | server |
| httpx | BSD-3-Clause | Nominatim client, tests |
| pytest | MIT | tests (dev only) |
| MapLibre GL JS 6.x | BSD-3-Clause | map (vendored) |
| mediabunny | MPL-2.0 | MP4 muxing (vendored unmodified; licence file kept) |

**Native libraries inside the rasterio wheel.** The Windows wheel bundles GDAL (MIT) and its dependencies. Among them are **GEOS** and **libiconv** (LGPL-2.1) and **SpatiaLite / FreeXL** (MPL-1.1 / GPL / LGPL, our choice), all dynamically linked. satlapse does not contain or redistribute them: uv installs rasterio from PyPI on the user's machine. **Decision (2026-12-17): accepted and documented.**
- `THIRD_PARTY_NOTICES.md` lists them.
- A future packaged `.exe` that ships these DLLs must include their licence notices and keep them as separate, replaceable DLLs. That is standard LGPL compliance.

**Services:** see PLAN.md §5. Copernicus and USGS attribution goes on every frame. OpenFreeMap / OpenMapTiles / OSM attribution is on the map. EOX Sentinel-2 cloudless **2016 only** (CC BY 4.0). Nominatim usage policy applies (1 request/s, identifying User-Agent, no autocomplete, attribution).

## 10. Testing

- **Unit tests:** area/grid maths, source parsing with recorded STAC fixtures, scaling and quality mapping, clouds, blends, views, compose (frame counts and durations), exporters, run state, places, geocode (fake opener), API (TestClient with a fake job runner).
- **No network in tests.** A real-ffmpeg test is skipped when FFmpeg is absent.
- **CI:** GitHub Actions running `uv run pytest` on `windows-latest` and `ubuntu-latest`.
- **Each milestone also needs:** a real run on cached data, and a browser check at desktop and phone width with a clean console.

## 11. Decisions log

| Date | Decision |
|---|---|
| 2026-12-17 | Python + uv; FastAPI on 127.0.0.1; no-build front end with vendored MapLibre |
| 2026-12-17 | MP4 encoded in the browser (WebCodecs + mediabunny); FFmpeg optional, never bundled |
| 2026-12-17 | Imagery sources are plug-ins; reflectance normalised at load (no per-scene offsets downstream) |
| 2026-12-17 | One composition step in Python feeds every export format |
| 2026-12-17 | Data in `./data` by default, overridable with `SATLAPSE_DATA_DIR` |
| 2026-12-17 | rasterio/GDAL accepted with its bundled LGPL native libraries, documented in third-party notices |
| 2026-12-17 | EOX satellite basemap: 2016 layer only (CC BY 4.0) |
| 2026-12-18 | Blends download only the 8 clearest passes per period: a 40-year yearly Landsat blend reads about 250 passes, not 1 000 |
| 2026-12-18 | Landsat comes from Planetary Computer only; other copies are "requester pays" and need a paid cloud account. Landsat 7 after May 2003 loads with its stripes as no data |
| 2026-12-18 | Browser MP4s are a constant 30 fps (each picture repeated), for players and sharing apps that dislike variable frame rates |
| 2026-12-18 | Title card text uses a font already on the computer; nothing is bundled, and text falls back to plain letters |
| 2026-12-18 | Closing the app cancels a running job; runs left "running" in run.json show as cancelled |
| 2026-12-18 | A pass is one satellite on one day; tiles of the same pass are fused, so boxes on tile edges are complete |
| 2026-12-18 | When two satellites pass on the same day, only the clearer frame is kept |
| 2026-12-19 | Steady light changes whole pictures only (gain and offset). Evening out parts of a picture removed slightly more flicker, but could hide a real local change |
| 2026-12-19 | No image alignment: measured shifts between passes are mostly under 0.2 pixels |
| 2026-12-18 | Preview guesses clear passes from scene cloud cover (8% for balanced, calibrated on a real year) and uses the real cloud check for passes already downloaded |
| 2026-12-18 | Views: index views shade their colour ramp by the natural brightness, so streets and fields stay readable; the legend is stamped on every frame, so exports explain themselves |
| 2026-12-18 | Plant health and Built-up show water as neutral dark grey (NDWI > 0.05): their indices would call it "bare" or "plants" |
| 2026-12-19 | The API checks `Host` and `Origin`, so other websites open in the same browser cannot read from it or send it commands |
| 2026-12-19 | Files are swapped with a short retry: Windows refuses while a browser download or antivirus has the old file open |
| 2026-12-19 | Blends leave out striped Landsat 7 passes when the period has at least 3 clear passes without gaps: mixed in, the stripes show on water |
| 2026-12-19 | The satellite map layer sits above all streets, under the place names; the box shows as soon as the map style is in, not after every tile |
| 2026-12-18 | Before/after compare is a swipe between two frames in the browser; it needs no new files |
| 2026-12-17 | Python 3.14, and uv prefers an installed python.org Python: Windows Smart App Control blocks the unsigned `python.exe` from uv's own Python downloads |
