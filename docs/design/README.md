# satlapse design

## Clickable mockup

`mockup/` is the clickable prototype the app was built from, kept as it was. The app has moved on since, so details differ. The map, place search (Nominatim) and area box are live. Satellite frames are generated stand-ins (a made-up town, lake and building site) rendered at the real pixel size of each satellite, so the layout, the flow and the effect of 10 m vs 30 m pixels can be judged before any real code exists.

Open it from the repo root. ES modules need a web server, not `file://`:

```powershell
python -m http.server 5173 --bind 127.0.0.1 --directory docs/design/mockup
```

Then browse to <http://127.0.0.1:5173>. The mockup loads MapLibre from unpkg and map tiles from OpenFreeMap and EOX, so it needs internet. The real app bundles its libraries.

## Screens

| Screen | What to look at |
|---|---|
| **Create** | Map with search, the video-shaped box (drag to move, drag a corner to resize), 16:9 / 1:1 / 9:16, Streets / Satellite. Sidebar steps: place (star to save), satellite, time span and season, frames, view (live previews of your area plus a plain-language explanation), advanced. A sticky **preview** estimates passes, clear frames, download size and time, with a month-by-month clear/cloudy chart and warnings. |
| **Studio** | Simulated run with stages and Cancel, then the player (Space, ←, →), a filmstrip for frame review (tick/untick, filter in/out, X key), **Compare** (before/after swipe), "Show as" to re-render in another view, and an **Export** panel (format, size, speed, smooth transitions, title card) with **Details** (why frames were left out). |
| **Places** | Saved places with thumbnails; open or remove (with undo). |
| **History** | Past runs with status; open one in the studio. |

## Visual language

- Dark only, `color-scheme: dark`. Background `#0a0c10`, panels `#101318`, raised `#161a21` / `#1c212a`, fields `#0c0f14`, hairlines at 7/12/22% white.
- Text `#e8eaef`, muted `#9aa2b1`, faint `#7d8594` (all ≥ 4.5:1 on panels).
- One accent, `#8ab4ff` (dark ink on accent buttons). Status: ok `#5fd4a0`, warn `#f2c14e`, error `#ff7b72`.
- System fonts (Segoe UI Variable on Windows), so no font files or font licences are needed.
- Radii 14 / 10 / 7 px. Stroke icons drawn inline.
- Index colour scales: magnitude uses one hue (plant health: greens), sign uses two hues with grey at zero (water: browns ↔ blues; built-up: blues ↔ reds). Never rainbow.
