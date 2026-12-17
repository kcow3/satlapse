// satlapse design mockup. Live map, search and box; everything else is simulated.
import * as maplibregl from 'https://unpkg.com/maplibre-gl@6.22.0/dist/maplibre-gl.mjs';
import { VIEWS, makeScene, renderFrame, drawStamped, drawTitleCard, placeSeed } from './frames.js';

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];

// ---------------------------------------------------------------- icons

const ICONS = {
  map: '<path d="M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2Z"/><path d="M9 4v14M15 6v14"/>',
  film: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 5v14M17 5v14M3 9.5h4M3 14.5h4M17 9.5h4M17 14.5h4"/>',
  star: '<path d="m12 3.5 2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.3-4.1 5.9-.9Z"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 8h.01"/>',
  search: '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4-4"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  target: '<rect x="4" y="6" width="16" height="12" rx="1.5"/><path d="M12 3v3M12 18v3M1.5 12h2.5M20 12h2.5"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  back: '<path d="M19 12H5M11 6l-6 6 6 6"/>',
  play: '<path d="M7.5 5.3v13.4a1 1 0 0 0 1.5.86l11-6.7a1 1 0 0 0 0-1.72l-11-6.7a1 1 0 0 0-1.5.86Z"/>',
  pause: '<rect x="6.5" y="5" width="4" height="14" rx="1"/><rect x="13.5" y="5" width="4" height="14" rx="1"/>',
  prev: '<path d="M18 6.5 9.5 12l8.5 5.5ZM6 6v12"/>',
  next: '<path d="M6 6.5 14.5 12 6 17.5ZM18 6v12"/>',
  compare: '<rect x="3.5" y="5" width="17" height="14" rx="2"/><path d="M12 3v18"/>',
  eyeoff: '<path d="m3 3 18 18M10.6 6.1Q11.3 6 12 6c5 0 9 6 9 6a16 16 0 0 1-2.6 3.1M6.6 6.6C4.3 8.1 3 12 3 12s4 6 9 6a8.6 8.6 0 0 0 4.3-1.2"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',
  swap: '<path d="M4 8h15l-4-4M20 16H5l4 4"/>',
  download: '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
  archive: '<rect x="3" y="4" width="18" height="5" rx="1"/><path d="M5 9v10a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V9M10 13h4"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  chevron: '<path d="m6 9 6 6 6-6"/>',
  sparkle: '<path d="M12 3.5c.6 4.4 2.1 5.9 6.5 6.5-4.4.6-5.9 2.1-6.5 6.5-.6-4.4-2.1-5.9-6.5-6.5 4.4-.6 5.9-2.1 6.5-6.5ZM18.5 15.5c.3 1.9.9 2.6 2.5 3-1.6.3-2.2 1-2.5 3-.3-2-.9-2.7-2.5-3 1.6-.4 2.2-1.1 2.5-3Z"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7"/>',
  warn: '<path d="M12 4 2.8 19.5h18.4Z"/><path d="M12 10v4M12 16.8h.01"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
  open: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
};
const icon = (name, cls = '') => `<svg class="i ${cls}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ''}</svg>`;
function hydrateIcons(root = document) {
  $$('i[data-icon]', root).forEach((el) => { el.outerHTML = icon(el.dataset.icon, el.className); });
}

// ---------------------------------------------------------------- helpers

const TODAY = new Date(new Date().toISOString().slice(0, 10));
const iso = (d) => d.toISOString().slice(0, 10);
const addDays = (d, n) => new Date(d.getTime() + n * 864e5);
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const fmtDate = (d) => `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()].slice(0, 3)} ${d.getUTCFullYear()}`;
const fmtMonth = (d) => `${MONTHS[d.getUTCMonth()].slice(0, 3)} ${d.getUTCFullYear()}`;
const fmtKm = (v) => (v < 10 ? v.toFixed(1) : Math.round(v).toString());
const fmtInt = (n) => n.toLocaleString('en-US');
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
function strHash(s) { let h = 2166136261; for (const c of s) { h ^= c.charCodeAt(0); h = Math.imul(h, 16777619); } return h >>> 0; }
function mulberry32(a) { return () => { a |= 0; a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
function debounce(fn, ms) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; }
function slug(s) { return s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40) || 'timelapse'; }

let toastTimer;
function toast(msg, ico = 'check') {
  const t = $('#toast');
  t.innerHTML = `${icon(ico)}<span>${msg}</span>`;
  t.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove('show'), 3200);
}

function setFill(r) { r.style.setProperty('--fill', `${((r.value - r.min) / (r.max - r.min)) * 100}%`); }

// ---------------------------------------------------------------- state

const AR = { '16:9': 16 / 9, '1:1': 1, '9:16': 9 / 16 };
const SENSORS = {
  s2: { name: 'Sentinel-2', res: 10, min: '2017-01-01', maxYears: 3 },
  landsat: { name: 'Landsat', res: 30, min: '1984-01-01', maxYears: 43 },
};
const MODES = { dates: 'Every clear pass', monthly: 'One per month', yearly: 'One per year' };
const KEY = 'satlapse.mockup.v1';

const DEFAULTS = {
  place: { name: 'Union Buildings, Pretoria', lat: -25.74, lon: 28.2119 },
  namedAt: { lat: -25.74, lon: 28.2119 },
  widthKm: 3,
  aspect: '16:9',
  sensor: 's2',
  start: iso(addDays(TODAY, -365)),
  end: iso(TODAY),
  months: [],
  mode: 'dates',
  view: 'natural',
  strict: 'balanced',
  basemap: 'streets',
  places: [
    { name: 'Union Buildings, Pretoria', lat: -25.74, lon: 28.2119, widthKm: 3, aspect: '16:9', sensor: 's2', mode: 'dates' },
    { name: 'Hartbeespoort Dam', lat: -25.745, lon: 27.875, widthKm: 9, aspect: '16:9', sensor: 'landsat', mode: 'yearly' },
    { name: 'Lake Mead, Nevada', lat: 36.13, lon: -114.43, widthKm: 18, aspect: '1:1', sensor: 'landsat', mode: 'yearly' },
  ],
};

let state = (() => {
  try { return { ...structuredClone(DEFAULTS), ...JSON.parse(localStorage.getItem(KEY) || '{}') }; } catch { return structuredClone(DEFAULTS); }
})();
const save = debounce(() => localStorage.setItem(KEY, JSON.stringify(state)), 200);

const res = () => SENSORS[state.sensor].res;
function geom(s = state) {
  const ar = AR[s.aspect];
  const w = s.widthKm, h = w / ar;
  const { lat, lon } = s.place;
  const dLat = h / 2 / 111.32, dLon = w / 2 / (111.32 * Math.cos((lat * Math.PI) / 180));
  const r = SENSORS[s.sensor].res;
  return { w, h, west: lon - dLon, east: lon + dLon, south: lat - dLat, north: lat + dLat, pxW: Math.round((w * 1000) / r), pxH: Math.round((h * 1000) / r) };
}
function setWidth(w) {
  const ar = AR[state.aspect];
  const maxW = ar >= 1 ? 25 : 25 * ar;
  const minW = ar >= 1 ? 0.4 * ar : 0.4;
  state.widthKm = clamp(w, minW, maxW);
}

// ---------------------------------------------------------------- run planning (shared by estimate and runs)

const CLOUD_BY_MONTH = [0.55, 0.5, 0.45, 0.3, 0.15, 0.1, 0.08, 0.1, 0.15, 0.3, 0.5, 0.55];

function planRun(cfg) {
  const start = new Date(cfg.start), end = new Date(cfg.end);
  const rnd = mulberry32(strHash(`${cfg.place.lat},${cfg.place.lon},${cfg.sensor},${cfg.start}`));
  const north = cfg.place.lat > 0;
  const passes = [];
  let t = new Date(start);
  while (t <= end) {
    const y = t.getUTCFullYear(), m = t.getUTCMonth();
    const step = cfg.sensor === 's2' ? (y < 2018 ? 10 : 5) : (y < 1999 || y === 2012 ? 16 : 8);
    const inSeason = !cfg.months.length || cfg.months.includes(m + 1);
    const cp = CLOUD_BY_MONTH[north ? (m + 6) % 12 : m];
    if (inSeason && rnd() > cp * 0.45) {
      const r = rnd();
      let status = 'ok', reason = '';
      const strictBias = cfg.strict === 'strict' ? 0.1 : cfg.strict === 'relaxed' ? -0.08 : 0;
      if (r < cp * 0.55 + strictBias) { status = 'cloudy'; reason = `Cloud over ${Math.round(2 + rnd() * 30)}% of the area`; }
      else if (r < cp * 0.55 + strictBias + 0.07 && cfg.strict !== 'relaxed') { status = 'hazy'; reason = 'Haze or cloud shadow'; }
      passes.push({ date: new Date(t), status, reason });
      if (cfg.sensor === 's2' && rnd() < 0.035) passes.push({ date: new Date(t), status: 'dup', reason: 'Same day as another pass' });
    }
    t = addDays(t, step);
  }
  let frames;
  if (cfg.mode === 'dates') {
    frames = passes.map((p) => ({ date: p.date, kind: 'date', status: p.status, reason: p.reason }));
  } else {
    const keyOf = cfg.mode === 'monthly' ? (d) => iso(d).slice(0, 7) : (d) => iso(d).slice(0, 4);
    const groups = new Map();
    for (const p of passes) { const k = keyOf(p.date); if (!groups.has(k)) groups.set(k, []); groups.get(k).push(p); }
    // Also list periods with no passes so they show as dropped
    const periods = [];
    if (cfg.mode === 'monthly') {
      for (let d = new Date(Date.UTC(start.getUTCFullYear(), start.getUTCMonth(), 1)); d <= end; d = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 1))) {
        if (!cfg.months.length || cfg.months.includes(d.getUTCMonth() + 1)) periods.push(iso(d).slice(0, 7));
      }
    } else {
      for (let y = start.getUTCFullYear(); y <= end.getUTCFullYear(); y++) periods.push(String(y));
    }
    frames = periods.map((k) => {
      const g = groups.get(k) || [];
      const clear = g.filter((p) => p.status === 'ok').length;
      const date = cfg.mode === 'monthly' ? new Date(`${k}-15`) : new Date(`${k}-07-01`);
      let status = 'ok', reason = '';
      if (!g.length) { status = 'dropped'; reason = cfg.mode === 'monthly' ? 'No passes this month' : 'No passes this year'; }
      else if (clear === 0 && g.length < 3) { status = 'dropped'; reason = `Only ${40 + Math.round(rnd() * 45)}% of the area seen clear in ${g.length} pass${g.length > 1 ? 'es' : ''}`; }
      return { date, kind: cfg.mode, status, reason, passes: g.length };
    });
  }
  frames.forEach((f, i) => { f.i = i; f.included = f.status === 'ok'; f.auto = f.status; });
  return { passes, frames };
}

function cfgSnapshot() {
  return structuredClone({
    place: state.place, widthKm: state.widthKm, aspect: state.aspect, sensor: state.sensor,
    start: state.start, end: state.end, months: state.months, mode: state.mode, view: state.view, strict: state.strict,
  });
}

function seasonLabel(months) {
  if (!months.length || months.length === 12) return 'All year';
  const sorted = [...months].sort((a, b) => a - b);
  // find a contiguous (wrapping) run
  for (let s = 0; s < sorted.length; s++) {
    const run = [];
    for (let k = 0; k < sorted.length; k++) run.push(((sorted[s] - 1 + k) % 12) + 1);
    if (run.every((m) => sorted.includes(m))) return `${MONTHS[run[0] - 1].slice(0, 3)}–${MONTHS[run[run.length - 1] - 1].slice(0, 3)}`;
  }
  return sorted.map((m) => MONTHS[m - 1].slice(0, 3)).join(', ');
}

// ---------------------------------------------------------------- map

let map, cornerMarkers = [], centerMarker, labelMarker, mapReady = false;

function boxGeo() {
  const g = geom();
  return { type: 'Feature', geometry: { type: 'Polygon', coordinates: [[[g.west, g.south], [g.east, g.south], [g.east, g.north], [g.west, g.north], [g.west, g.south]]] } };
}
function maskGeo() {
  const g = geom();
  return {
    type: 'Feature',
    geometry: { type: 'Polygon', coordinates: [[[-180, -85], [180, -85], [180, 85], [-180, 85], [-180, -85]], [[g.west, g.south], [g.west, g.north], [g.east, g.north], [g.east, g.south], [g.west, g.south]]] },
  };
}

function fitBox(animate = true) {
  if (!map) return;
  const g = geom();
  const small = window.innerWidth < 900;
  map.fitBounds([[g.west, g.south], [g.east, g.north]], {
    padding: small ? { top: 120, bottom: 50, left: 30, right: 30 } : { top: 110, bottom: 90, left: 90, right: 90 },
    duration: animate ? 900 : 0,
  });
}

function initMap() {
  map = new maplibregl.Map({
    container: 'map',
    style: 'https://tiles.openfreemap.org/styles/dark',
    center: [state.place.lon, state.place.lat],
    zoom: 12.5,
    attributionControl: { compact: true },
    dragRotate: false,
    pitchWithRotate: false,
    maxPitch: 0,
  });
  map.touchZoomRotate.disableRotation();
  map.keyboard.disableRotation();

  map.on('load', () => {
    map.addSource('eox', {
      type: 'raster',
      tiles: ['https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless_3857/default/GoogleMapsCompatible/{z}/{y}/{x}.jpg'],
      tileSize: 256,
      maxzoom: 14,
      attribution: '<a href="https://s2maps.eu" target="_blank" rel="noopener">Sentinel-2 cloudless 2016</a> by EOX (CC BY 4.0)',
    });
    const firstSymbol = map.getStyle().layers.find((l) => l.type === 'symbol')?.id;
    map.addLayer({ id: 'eox', type: 'raster', source: 'eox', layout: { visibility: 'none' }, paint: { 'raster-brightness-max': 0.9 } }, firstSymbol);
    map.addSource('mask', { type: 'geojson', data: maskGeo() });
    map.addSource('box', { type: 'geojson', data: boxGeo() });
    map.addLayer({ id: 'mask', type: 'fill', source: 'mask', paint: { 'fill-color': '#04060a', 'fill-opacity': 0.5 } });
    map.addLayer({ id: 'box-fill', type: 'fill', source: 'box', paint: { 'fill-color': '#8ab4ff', 'fill-opacity': 0.05 } });
    map.addLayer({ id: 'box-glow', type: 'line', source: 'box', paint: { 'line-color': '#8ab4ff', 'line-width': 9, 'line-blur': 7, 'line-opacity': 0.5 } });
    map.addLayer({ id: 'box-line', type: 'line', source: 'box', paint: { 'line-color': '#a9c7ff', 'line-width': 2 } });
    mapReady = true;
    applyBasemap();
    makeHandles();
    updateBox();
    fitBox(false);
  });

  // Drag the box itself
  let drag = null;
  const startDrag = (e) => {
    e.preventDefault();
    drag = { start: e.lngLat, lat: state.place.lat, lon: state.place.lon };
    map.getCanvas().style.cursor = 'grabbing';
  };
  const moveDrag = (e) => {
    if (!drag) return;
    state.place.lat = clamp(drag.lat + (e.lngLat.lat - drag.start.lat), -80, 84);
    state.place.lon = drag.lon + (e.lngLat.lng - drag.start.lng);
    updateBox();
  };
  const endDrag = () => { if (!drag) return; drag = null; map.getCanvas().style.cursor = ''; afterBoxChange(); };
  map.on('mousedown', 'box-fill', (e) => { if (e.originalEvent.button === 0) startDrag(e); });
  map.on('touchstart', 'box-fill', (e) => { if (e.points.length === 1) startDrag(e); });
  map.on('mousemove', moveDrag);
  map.on('touchmove', moveDrag);
  map.on('mouseup', endDrag);
  map.on('touchend', endDrag);
  map.on('mouseenter', 'box-fill', () => { if (!drag) map.getCanvas().style.cursor = 'move'; });
  map.on('mouseleave', 'box-fill', () => { if (!drag) map.getCanvas().style.cursor = ''; });

  $('#zin').onclick = () => map.zoomIn();
  $('#zout').onclick = () => map.zoomOut();
  $('#fit').onclick = () => fitBox();
}

function makeHandles() {
  const kinds = ['nw', 'ne', 'se', 'sw'];
  cornerMarkers = kinds.map((c) => {
    const el = document.createElement('div');
    el.className = `handle ${c === 'nw' || c === 'se' ? 'nwse' : 'nesw'}`;
    el.title = 'Drag to resize';
    const m = new maplibregl.Marker({ element: el, draggable: true }).setLngLat([0, 0]).addTo(map);
    m.on('drag', () => {
      const p = m.getLngLat();
      const { lat, lon } = state.place;
      const hw = Math.abs(p.lng - lon) * 111.32 * Math.cos((lat * Math.PI) / 180);
      const hh = Math.abs(p.lat - lat) * 111.32;
      setWidth(Math.max(hw * 2, hh * 2 * AR[state.aspect]));
      updateBox(c);
    });
    m.on('dragend', () => { updateBox(); afterBoxChange(); });
    return { c, m };
  });
  const cel = document.createElement('div');
  cel.className = 'center-dot';
  cel.title = 'Drag to move';
  centerMarker = new maplibregl.Marker({ element: cel, draggable: true }).setLngLat([state.place.lon, state.place.lat]).addTo(map);
  centerMarker.on('drag', () => {
    const p = centerMarker.getLngLat();
    state.place.lat = clamp(p.lat, -80, 84);
    state.place.lon = p.lng;
    updateBox('center');
  });
  centerMarker.on('dragend', afterBoxChange);
  const lel = document.createElement('div');
  lel.className = 'box-label';
  labelMarker = new maplibregl.Marker({ element: lel, anchor: 'bottom', offset: [0, -12] }).setLngLat([0, 0]).addTo(map);
}

function updateBox(skip) {
  if (!mapReady) return;
  const g = geom();
  map.getSource('box').setData(boxGeo());
  map.getSource('mask').setData(maskGeo());
  const pos = { nw: [g.west, g.north], ne: [g.east, g.north], se: [g.east, g.south], sw: [g.west, g.south] };
  cornerMarkers.forEach(({ c, m }) => { if (c !== skip) m.setLngLat(pos[c]); });
  if (skip !== 'center') centerMarker.setLngLat([state.place.lon, state.place.lat]);
  labelMarker.setLngLat([state.place.lon, g.north]);
  const soft = Math.min(g.pxW, g.pxH) < 150;
  const el = labelMarker.getElement();
  el.classList.toggle('warn', soft);
  el.innerHTML = `${fmtKm(g.w)} × ${fmtKm(g.h)} km<span class="sep">|</span>${fmtInt(g.pxW)} × ${fmtInt(g.pxH)} px at ${res()} m${soft ? '<span class="sep">|</span>soft' : ''}`;
}

const afterBoxChange = () => {
  save();
  updatePlaceHint();
  scheduleEstimate();
  scheduleViewPreviews();
  updateStar();
};

function applyBasemap() {
  $$('#basemap button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.v === state.basemap));
  if (!mapReady) return;
  map.setLayoutProperty('eox', 'visibility', state.basemap === 'satellite' ? 'visible' : 'none');
}

// ---------------------------------------------------------------- search (Nominatim, on submit only)

const searchCache = new Map();
let lastSearch = 0;

async function runSearch(q) {
  const list = $('#results');
  q = q.trim();
  if (!q) { list.hidden = true; return; }
  const m = q.match(/^\s*(-?\d{1,2}(?:\.\d+)?)\s*[,\s]\s*(-?\d{1,3}(?:\.\d+)?)\s*$/);
  if (m) {
    const lat = +m[1], lon = +m[2];
    if (Math.abs(lat) <= 84 && Math.abs(lon) <= 180) {
      showResults([{ name: `${lat.toFixed(4)}, ${lon.toFixed(4)}`, detail: 'Coordinates', lat, lon }]);
      return;
    }
  }
  list.hidden = false;
  list.innerHTML = '<li class="r-empty">Searching…</li>';
  try {
    let data = searchCache.get(q);
    if (!data) {
      const wait = 1000 - (Date.now() - lastSearch);
      if (wait > 0) await new Promise((r) => setTimeout(r, wait));
      lastSearch = Date.now();
      const url = `https://nominatim.openstreetmap.org/search?format=jsonv2&limit=6&q=${encodeURIComponent(q)}`;
      const r = await fetch(url, { headers: { 'Accept-Language': 'en' } });
      if (!r.ok) throw new Error(r.status);
      data = await r.json();
      searchCache.set(q, data);
    }
    showResults(data.map((d) => {
      const parts = d.display_name.split(',').map((s) => s.trim());
      const name = d.name || parts[0];
      const rest = parts.filter((p) => p !== name && !/^\d{3,}$/.test(p));
      const detail = [...rest.slice(0, 2), rest.length > 2 ? rest[rest.length - 1] : null].filter(Boolean).join(', ');
      const bb = d.boundingbox?.map(Number);
      return { name, detail, lat: +d.lat, lon: +d.lon, bbox: bb };
    }));
  } catch {
    list.innerHTML = '<li class="r-empty">Place search is not reachable right now. Try coordinates like -25.74, 28.21.</li>';
  }
}

function showResults(items) {
  const list = $('#results');
  list.hidden = false;
  if (!items.length) { list.innerHTML = '<li class="r-empty">No places found. Try a town, suburb or street name.</li>'; return; }
  list.innerHTML = items.map((it, i) => `<li><button type="button" data-i="${i}"><span class="r-name">${esc(it.name)}</span><span class="r-detail">${esc(it.detail || '')}</span></button></li>`).join('')
    + '<li class="r-credit">Search by Nominatim · © OpenStreetMap contributors</li>';
  $$('button', list).forEach((b) => { b.onclick = () => pickPlace(items[+b.dataset.i]); });
}
const esc = (s) => s.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);

function pickPlace(it) {
  state.place = { name: it.name, lat: it.lat, lon: it.lon };
  state.namedAt = { lat: it.lat, lon: it.lon };
  if (it.bbox) {
    const [s, n, w, e] = it.bbox;
    const bw = (e - w) * 111.32 * Math.cos((it.lat * Math.PI) / 180), bh = (n - s) * 111.32;
    setWidth(Math.max(1.5, Math.max(bw, bh * AR[state.aspect]) * 1.15));
  }
  $('#results').hidden = true;
  $('#q').value = '';
  $('#place-name').value = state.place.name;
  updateBox();
  fitBox();
  afterBoxChange();
}

// ---------------------------------------------------------------- create sidebar

function updatePlaceHint() {
  const { lat, lon } = state.place;
  const moved = Math.hypot((lat - state.namedAt.lat) * 111.32, (lon - state.namedAt.lon) * 111.32 * Math.cos((lat * Math.PI) / 180));
  $('#place-hint').innerHTML = moved > Math.max(1, state.widthKm * 0.6)
    ? `${lat.toFixed(4)}, ${lon.toFixed(4)} · <span style="color:var(--warn)">You moved the box. Rename it?</span>`
    : `${lat.toFixed(4)}, ${lon.toFixed(4)} · drag the box to move it, a corner to resize`;
}

function placeKey(p) { return `${p.name}|${p.lat.toFixed(3)}|${p.lon.toFixed(3)}`; }
function updateStar() {
  const on = state.places.some((p) => placeKey(p) === placeKey(state.place));
  const b = $('#star');
  b.setAttribute('aria-pressed', on);
  b.setAttribute('aria-label', on ? 'Remove from saved places' : 'Save to places');
  b.title = on ? 'Saved. Click to remove' : 'Save to places';
}

function renderAspect() {
  const glyph = { '16:9': [16, 9], '1:1': [11, 11], '9:16': [8, 14] };
  $('#aspect').innerHTML = Object.keys(AR).map((k) => `<button type="button" data-v="${k}" aria-pressed="${state.aspect === k}" title="${k === '16:9' ? 'Landscape (YouTube, screens)' : k === '1:1' ? 'Square (feeds)' : 'Portrait (stories, reels)'}"><span class="ar-glyph" style="width:${glyph[k][0]}px;height:${glyph[k][1]}px"></span>${k}</button>`).join('');
  $$('#aspect button').forEach((b) => {
    b.onclick = () => {
      const area = state.widthKm * (state.widthKm / AR[state.aspect]);
      state.aspect = b.dataset.v;
      setWidth(Math.sqrt(area * AR[state.aspect]));
      renderAspect();
      updateBox();
      afterBoxChange();
    };
  });
}

function presetsFor(sensor) {
  return sensor === 's2'
    ? [['6 months', 182], ['1 year', 365], ['2 years', 730], ['3 years', 1095]]
    : [['10 years', 3652], ['20 years', 7305], ['Since 1984', 'all']];
}
function renderPresets() {
  const items = presetsFor(state.sensor);
  $('#presets').innerHTML = items.map(([label, d]) => {
    const start = d === 'all' ? SENSORS[state.sensor].min : iso(addDays(TODAY, -d));
    const on = state.start === start && state.end === iso(TODAY);
    return `<button type="button" class="chip" data-start="${start}" aria-pressed="${on}">${label}</button>`;
  }).join('');
  $$('#presets .chip').forEach((b) => {
    b.onclick = () => { state.start = b.dataset.start; state.end = iso(TODAY); syncDates(); onSettings(); };
  });
}
function syncDates() {
  const s = $('#start'), e = $('#end');
  s.min = e.min = SENSORS[state.sensor].min;
  s.max = e.max = iso(TODAY);
  s.value = state.start;
  e.value = state.end;
}

function renderMonths() {
  $('#months').innerHTML = MONTHS.map((m, i) => `<button type="button" data-m="${i + 1}" aria-pressed="${state.months.includes(i + 1)}" aria-label="${m}">${m[0]}</button>`).join('');
  $$('#months button').forEach((b) => {
    b.onclick = () => {
      const m = +b.dataset.m;
      state.months = state.months.includes(m) ? state.months.filter((x) => x !== m) : [...state.months, m];
      if (state.months.length === 12) state.months = [];
      renderMonths();
      onSettings();
    };
  });
  $('#season-label').textContent = seasonLabel(state.months);
}

function renderViews() {
  $('#views').innerHTML = Object.entries(VIEWS).map(([k, v]) => `<button type="button" class="view-card" data-v="${k}" aria-pressed="${state.view === k}"><canvas width="96" height="60" aria-hidden="true"></canvas><span>${v.name}</span></button>`).join('');
  $$('#views .view-card').forEach((b) => { b.onclick = () => { state.view = b.dataset.v; renderViewChoice(); onSettings(); }; });
  renderViewChoice();
  scheduleViewPreviews();
}
function renderViewChoice() {
  $$('#views .view-card').forEach((b) => b.setAttribute('aria-pressed', b.dataset.v === state.view));
  const v = VIEWS[state.view];
  $('#view-text').innerHTML = v.explain;
  $('#view-legend').hidden = !v.legend;
  if (v.legend) {
    $('#legend-bar').style.background = v.legend.css;
    $('#legend-l').textContent = v.legend.left;
    $('#legend-r').textContent = v.legend.right;
  }
}
const scheduleViewPreviews = debounce(() => {
  const g = geom();
  const sc = makeScene({ widthKm: g.w, heightKm: g.h, resM: res(), seed: placeSeed(state.place.lat, state.place.lon), maxPx: 110 });
  const date = new Date(state.end);
  $$('#views .view-card').forEach((b) => {
    const c = $('canvas', b);
    const src = renderFrame(sc, date, b.dataset.v);
    const ctx = c.getContext('2d');
    // cover-fit into the 96x60 card
    const s = Math.max(c.width / src.width, c.height / src.height);
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(src, (c.width - src.width * s) / 2, (c.height - src.height * s) / 2, src.width * s, src.height * s);
  });
}, 250);

function syncSidebar() {
  $('#place-name').value = state.place.name;
  $$('input[name=sensor]').forEach((r) => { r.checked = r.value === state.sensor; });
  $$('input[name=mode]').forEach((r) => { r.checked = r.value === state.mode; });
  $$('#strict button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.v === state.strict));
  syncDates();
  renderPresets();
  renderMonths();
  renderViews();
  renderAspect();
  updatePlaceHint();
  updateStar();
}

function onSettings() {
  renderPresets();
  save();
  scheduleEstimate();
}

// ---------------------------------------------------------------- estimate (preview before download)

let estimatePlan = null;
const scheduleEstimate = (() => {
  const run = debounce(() => { estimatePlan = planRun(cfgSnapshot()); renderEstimate(); }, 550);
  return () => {
    const st = $('#est-status');
    st.textContent = 'Checking passes…';
    st.classList.add('loading');
    run();
  };
})();

function renderEstimate() {
  const st = $('#est-status');
  st.classList.remove('loading');
  const cfg = cfgSnapshot();
  const p = estimatePlan;
  const g = geom();
  const errors = [], warns = [];
  const start = new Date(cfg.start), end = new Date(cfg.end);
  const spanYears = (end - start) / (365.25 * 864e5);
  const sensor = SENSORS[cfg.sensor];
  if (start > end) errors.push('The start date is after the end date.');
  if (cfg.start < sensor.min) errors.push(`${sensor.name} data starts in ${sensor.min.slice(0, 4)}. Pick a later start${cfg.sensor === 's2' ? ', or switch to Landsat for older imagery' : ''}.`);
  if (spanYears > sensor.maxYears + 0.01) errors.push(`${sensor.name} runs are limited to ${sensor.maxYears} years. Shorten the time span${cfg.sensor === 's2' ? ' or switch to Landsat' : ''}.`);
  const minPx = Math.min(g.pxW, g.pxH);
  if (minPx < 150) warns.push(`Small area for ${sensor.res} m pixels: ${g.pxW} × ${g.pxH} px will look soft when enlarged. A bigger box looks sharper.`);
  const nPasses = p.passes.filter((x) => x.status !== 'dup').length;
  const nOk = p.frames.filter((f) => f.status === 'ok').length;
  if (cfg.mode === 'dates' && p.frames.length > 300) warns.push(`That's a lot of frames (${fmtInt(p.frames.length)}). "One per year" gives a smoother long-term video.`);
  if (cfg.mode === 'monthly' && spanYears > 6) warns.push('Many months over a long span. "One per year" may read better.');
  if (!errors.length && nOk < 3) warns.push('Very few clear frames expected. Try a longer time span or all months.');
  if (g.pxW * g.pxH * nPasses * 13 > 4e9) errors.push('Too much imagery to process at once. Use a smaller box, a shorter span or a season.');

  $('#est-passes').textContent = fmtInt(nPasses);
  $('#est-frames').textContent = `~${fmtInt(nOk)}`;
  $('#est-frames-l').textContent = cfg.mode === 'dates' ? 'clear frames' : cfg.mode === 'monthly' ? 'months' : 'years';
  const mb = (nPasses * g.pxW * g.pxH * 14 * 0.45) / 1e6;
  $('#est-size').textContent = mb < 1 ? '<1 MB' : mb < 1000 ? `${Math.round(mb)} MB` : `${(mb / 1000).toFixed(1)} GB`;
  const sec = nPasses * 1.7;
  $('#est-time').textContent = sec < 60 ? '<1 min' : sec < 3600 ? `${Math.round(sec / 60)} min` : `${(sec / 3600).toFixed(1)} h`;
  st.textContent = errors.length ? 'Needs a change' : 'Estimate';

  // Chart: passes per month (short spans) or per year (long spans), clear vs cloudy
  const byYear = spanYears > 3.2;
  const keyOf = (d) => (byYear ? iso(d).slice(0, 4) : iso(d).slice(0, 7));
  const buckets = new Map();
  for (let d = new Date(Date.UTC(start.getUTCFullYear(), byYear ? 0 : start.getUTCMonth(), 1)); d <= end; d = byYear ? new Date(Date.UTC(d.getUTCFullYear() + 1, 0, 1)) : new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 1))) buckets.set(keyOf(d), [0, 0]);
  for (const x of p.passes) {
    if (x.status === 'dup') continue;
    const b = buckets.get(keyOf(x.date));
    if (b) b[x.status === 'ok' ? 0 : 1]++;
  }
  const vals = [...buckets.values()];
  const max = Math.max(1, ...vals.map(([a, b]) => a + b));
  $('#est-chart').innerHTML = vals.map(([a, b]) => `<i><b style="height:${(a / max) * 100}%"></b><em style="height:${(b / max) * 100}%"></em></i>`).join('');
  const keys = [...buckets.keys()];
  const lab = (k) => (k ? (byYear ? k : fmtMonth(new Date(`${k}-01`))) : '');
  $('#ax-a').textContent = lab(keys[0]);
  $('#ax-b').textContent = lab(keys[keys.length - 1]);

  $('#est-warn').innerHTML = [
    ...errors.map((t) => `<li class="err">${icon('warn', 'sm')}<span>${t}</span></li>`),
    ...warns.map((t) => `<li>${icon('warn', 'sm')}<span>${t}</span></li>`),
  ].join('');
  $('#make').disabled = errors.length > 0;
}

// ---------------------------------------------------------------- runs

const runs = [];          // history, newest first
let run = null;           // the run shown in the studio
let job = null;           // the simulated background job

function makeRun(cfg, { status = 'done', created = new Date() } = {}) {
  const plan = planRun(cfg);
  const g = geom(cfg);
  const scene = makeScene({ widthKm: g.w, heightKm: g.h, resM: SENSORS[cfg.sensor].res, seed: placeSeed(cfg.place.lat, cfg.place.lon), maxPx: 420 });
  return {
    id: `${iso(created).replaceAll('-', '')}-${String(created.getHours()).padStart(2, '0')}${String(created.getMinutes()).padStart(2, '0')}`,
    cfg, plan, scene, view: cfg.view, status, created, frames: plan.frames, cache: new Map(), exports: [],
  };
}

function runTitle(r) { return r.cfg.place.name; }
function runSub(r) {
  const c = r.cfg;
  const span = c.mode === 'yearly' ? `${c.start.slice(0, 4)}–${c.end.slice(0, 4)}` : `${fmtMonth(new Date(c.start))} – ${fmtMonth(new Date(c.end))}`;
  const season = c.months.length ? ` · ${seasonLabel(c.months)}` : '';
  return `${SENSORS[c.sensor].name} · ${span}${season} · ${MODES[c.mode].toLowerCase()}`;
}
function frameLabel(f, r = run) {
  if (f.kind === 'monthly') return `${MONTHS[f.date.getUTCMonth()]} ${f.date.getUTCFullYear()}`;
  if (f.kind === 'yearly') return `${f.date.getUTCFullYear()}${r.cfg.months.length ? ` · ${seasonLabel(r.cfg.months)}` : ''}`;
  return fmtDate(f.date);
}
function shortLabel(f) {
  if (f.kind === 'monthly') return fmtMonth(f.date);
  if (f.kind === 'yearly') return String(f.date.getUTCFullYear());
  return iso(f.date);
}
function credit(f, r = run) {
  return r.cfg.sensor === 's2'
    ? `Contains modified Copernicus Sentinel data ${f.date.getUTCFullYear()}`
    : 'Landsat imagery courtesy of the U.S. Geological Survey';
}
function frameCond(f) {
  if (f.auto === 'cloudy' || f.auto === 'dropped') return { clouds: 0.35 + ((f.i * 37) % 40) / 100, cloudSeed: f.i };
  if (f.auto === 'hazy') return { haze: 0.7, clouds: 0.12, cloudSeed: f.i };
  return {};
}
function frameSrc(f, r = run) {
  const key = `${f.i}|${r.view}`;
  if (!r.cache.has(key)) r.cache.set(key, renderFrame(r.scene, f.date, r.view, frameCond(f)));
  return r.cache.get(key);
}

const STAGES = ['Finding satellite passes', 'Downloading imagery', 'Checking for clouds', 'Making frames'];

function startJob() {
  const cfg = cfgSnapshot();
  const r = makeRun(cfg, { status: 'running' });
  r.frames.forEach((f) => { f.ready = false; f.checked = false; });
  run = r;
  runs.unshift(r);
  const nPasses = r.plan.passes.length;
  const isDates = cfg.mode === 'dates';
  const total = 4200;
  const t0 = performance.now();
  job = { run: r, raf: 0 };
  location.hash = '#studio';
  openRun(r, { fresh: true });

  const stageEl = $('#stages');
  const step = () => {
    const el = performance.now() - t0;
    const p = Math.min(1, el / total);
    // stage boundaries: 10%, 70%, 82%, 100%
    const stage = p < 0.1 ? 0 : p < 0.7 ? 1 : p < 0.82 ? 2 : 3;
    const dl = clamp((p - 0.1) / 0.6, 0, 1);
    const done = Math.round(dl * nPasses);
    if (isDates) {
      r.frames.forEach((f, i) => { const ready = i < Math.round(dl * r.frames.length); if (ready && !f.ready) { f.ready = true; markThumb(f); } });
      if (stage >= 3) r.frames.forEach((f) => { if (!f.checked) { f.checked = true; markThumb(f); } });
    } else if (stage === 3) {
      const mk = clamp((p - 0.82) / 0.18, 0, 1);
      r.frames.forEach((f, i) => { if (i < Math.round(mk * r.frames.length) && !f.ready) { f.ready = f.checked = true; markThumb(f); } });
    }
    const counts = [`${fmtInt(nPasses)} found`, `${fmtInt(done)} / ${fmtInt(nPasses)}`, stage >= 3 ? `${r.frames.filter((f) => f.status !== 'ok').length} left out` : '', stage === 3 ? `${r.frames.filter((f) => f.ready).length} / ${r.frames.length}` : ''];
    stageEl.innerHTML = STAGES.map((s, i) => `<li class="${i < stage || p === 1 ? 'done' : i === stage ? 'active' : ''}"><span class="s-ico"></span><span>${s}</span><span>${i <= stage ? counts[i] : ''}</span></li>`).join('');
    $('#prog-bar').style.width = `${p * 100}%`;
    $('#job-pill-text').textContent = `Making timelapse · ${Math.round(p * 100)}%`;
    updateCounts();
    const lastReady = [...r.frames].reverse().find((f) => f.ready);
    if (lastReady && run === r && !playing) { cur = lastReady.i; drawPlayer(); }
    if (p < 1) { job.raf = requestAnimationFrame(step); return; }
    finishJob(r);
  };
  $('#job-pill').hidden = false;
  job.raf = requestAnimationFrame(step);
}

function finishJob(r) {
  job = null;
  r.status = 'done';
  r.frames.forEach((f) => { f.ready = f.checked = true; });
  $('#job-pill').hidden = true;
  if (run === r) {
    $('#progress').hidden = true;
    const first = r.frames.find((f) => f.included);
    cur = first ? first.i : 0;
    renderStrip();
    drawPlayer();
    renderDetails();
    updateExportSummary();
  }
  renderHistory();
  const n = r.frames.filter((f) => f.included).length;
  toast(`Timelapse ready: ${n} frames. Check them, then export.`);
}

function cancelJob() {
  if (!job) return;
  cancelAnimationFrame(job.raf);
  job.run.status = 'cancelled';
  job = null;
  $('#job-pill').hidden = true;
  $('#progress').hidden = true;
  renderHistory();
  toast('Cancelled. Imagery downloaded so far stays cached.', 'info');
  location.hash = '#create';
}

// ---------------------------------------------------------------- studio

let cur = 0, playing = false, raf = 0, filter = 'all', mode = 'play', titlePreview = false;

function openRun(r, { fresh = false } = {}) {
  run = r;
  stop();
  mode = 'play';
  filter = 'all';
  titlePreview = false;
  $$('#mode-seg button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.v === 'play'));
  $$('#strip-filter button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.v === 'all'));
  $('#run-title').textContent = runTitle(r);
  $('#run-sub').textContent = runSub(r);
  $('#run-view').innerHTML = Object.entries(VIEWS).map(([k, v]) => `<option value="${k}" ${k === r.view ? 'selected' : ''}>${v.name}</option>`).join('');
  $('#progress').hidden = !fresh;
  $('#title-text').value = r.cfg.place.name;
  $('#title-sub').value = runSub(r).split(' · ').slice(1, 2).join('') || '';
  const first = r.frames.find((f) => f.included);
  cur = first ? first.i : 0;
  applyMode();
  renderStrip();
  renderDetails();
  renderExports();
  updateExportSummary();
  requestAnimationFrame(layoutStage);
}

function visibleFrames() {
  if (!run) return [];
  if (filter === 'in') return run.frames.filter((f) => f.included);
  if (filter === 'out') return run.frames.filter((f) => !f.included && f.checked !== false);
  return run.frames;
}

function layoutStage() {
  if (!run) return;
  const stage = $('#stage');
  const box = $('#frame-box');
  const ar = run.scene.W / run.scene.H;
  const sw = stage.clientWidth, sh = Math.max(200, stage.clientHeight);
  let w = sw, h = w / ar;
  if (h > sh) { h = sh; w = h * ar; }
  box.style.width = `${Math.floor(w)}px`;
  box.style.height = `${Math.floor(h)}px`;
  const dpr = window.devicePixelRatio || 1;
  for (const c of [$('#player'), $('#cmp-a'), $('#cmp-b')]) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); }
  drawPlayer();
  drawCompare();
}

function drawPlayer(fade = null) {
  if (!run || mode !== 'play') return;
  const c = $('#player'), ctx = c.getContext('2d');
  const f = run.frames[cur];
  ctx.fillStyle = '#000';
  ctx.fillRect(0, 0, c.width, c.height);
  if (!f) { updateReadout(); return; }
  if (titlePreview) {
    const first = run.frames.find((x) => x.included) || f;
    drawTitleCard(ctx, frameSrc(first), c.width, c.height, $('#title-text').value || runTitle(run), $('#title-sub').value || '');
  } else if (f.ready === false) {
    // not downloaded yet
  } else {
    drawStamped(ctx, frameSrc(f), c.width, c.height, { label: frameLabel(f), credit: credit(f) });
    if (fade) drawStamped(ctx, frameSrc(fade.to), c.width, c.height, { label: frameLabel(fade.to), credit: credit(fade.to), alpha: fade.a });
  }
  $('#veil').hidden = titlePreview || f.included || f.checked === false || playing;
  updateReadout();
  markCurrentThumb();
}

function updateReadout() {
  if (!run) return;
  const list = visibleFrames();
  const pos = list.findIndex((f) => f.i === cur);
  const scrub = $('#scrub');
  scrub.max = Math.max(0, list.length - 1);
  scrub.value = Math.max(0, pos);
  setFill(scrub);
  const f = run.frames[cur];
  $('#readout').innerHTML = list.length ? `<b>${pos + 1}</b> / ${list.length}<span class="rd-date"> · ${f ? shortLabel(f) : ''}</span>` : 'No frames';
  $('#play').innerHTML = icon(playing ? 'pause' : 'play', 'fill');
  $('#play').setAttribute('aria-label', playing ? 'Pause' : 'Play');
}

function step(dir) {
  stop();
  titlePreview = false;
  const list = visibleFrames();
  if (!list.length) return;
  let pos = list.findIndex((f) => f.i === cur);
  pos = clamp((pos < 0 ? 0 : pos) + dir, 0, list.length - 1);
  cur = list[pos].i;
  drawPlayer();
  scrollThumbIntoView();
}

// Playback: only frames that are in the video, with optional title card, crossfade and hold.
function play() {
  if (!run) return;
  const seq = run.frames.filter((f) => f.included && f.ready !== false);
  if (!seq.length) return;
  playing = true;
  titlePreview = false;
  let idx = Math.max(0, seq.findIndex((f) => f.i === cur));
  const withTitle = $('#title-on').checked;
  let showingTitle = withTitle && idx === 0;
  if (showingTitle) titlePreview = true;
  let t0 = performance.now();
  const tick = (ts) => {
    if (!playing) return;
    const fps = +$('#fps').value;
    const dur = 1000 / fps;
    const isLast = idx === seq.length - 1 && !showingTitle;
    const hold = isLast && $('#hold').checked ? 1000 : 0;
    const titleDur = 1500;
    const el = ts - t0;
    if (showingTitle) {
      if (el >= titleDur) { showingTitle = false; titlePreview = false; t0 = ts; cur = seq[0].i; }
      drawPlayer();
    } else {
      cur = seq[idx].i;
      const next = seq[(idx + 1) % seq.length];
      const xf = $('#xfade').checked && !isLast;
      const fadeStart = dur * 0.45;
      if (xf && el > fadeStart) drawPlayer({ to: next, a: clamp((el - fadeStart) / (dur - fadeStart), 0, 1) });
      else drawPlayer();
      if (el >= dur + hold) {
        idx = (idx + 1) % seq.length;
        if (idx === 0 && withTitle) { showingTitle = true; titlePreview = true; }
        t0 = ts;
        scrollThumbIntoView();
      }
    }
    raf = requestAnimationFrame(tick);
  };
  raf = requestAnimationFrame(tick);
  updateReadout();
}
function stop() { playing = false; cancelAnimationFrame(raf); if (run) updateReadout(); }
function togglePlay() { if (playing) { stop(); drawPlayer(); } else play(); }

function applyMode() {
  const cmp = mode === 'compare';
  $('#cmp').hidden = !cmp;
  $('#player').hidden = cmp;
  $('#controls').hidden = cmp;
  $('#cmp-pickers').hidden = !cmp;
  if (cmp) {
    stop();
    $('#veil').hidden = true;
    const inc = run.frames.filter((f) => f.included);
    const opts = inc.map((f) => `<option value="${f.i}">${shortLabel(f)}</option>`).join('');
    const a = $('#cmp-sel-a'), b = $('#cmp-sel-b');
    const keepA = a.value, keepB = b.value;
    a.innerHTML = b.innerHTML = opts;
    a.value = inc.some((f) => String(f.i) === keepA) ? keepA : inc[0]?.i;
    b.value = inc.some((f) => String(f.i) === keepB) ? keepB : inc[inc.length - 1]?.i;
    drawCompare();
  } else {
    drawPlayer();
  }
}

function drawCompare() {
  if (!run || mode !== 'compare') return;
  const fa = run.frames[+$('#cmp-sel-a').value], fb = run.frames[+$('#cmp-sel-b').value];
  for (const [id, f, tag] of [['#cmp-a', fa, '#cmp-tag-a'], ['#cmp-b', fb, '#cmp-tag-b']]) {
    const c = $(id), ctx = c.getContext('2d');
    ctx.fillStyle = '#000';
    ctx.fillRect(0, 0, c.width, c.height);
    if (f) drawStamped(ctx, frameSrc(f), c.width, c.height, { label: '', credit: credit(f) });
    $(tag).textContent = f ? `${tag.endsWith('a') ? 'Before' : 'After'} · ${shortLabel(f)}` : '';
  }
  $('#frame-box').style.setProperty('--split', `${$('#cmp-range').value}%`);
}

// Filmstrip with lazy thumbnails
let thumbObserver;
function renderStrip() {
  const strip = $('#strip');
  const list = visibleFrames();
  const ar = `${run.scene.W} / ${run.scene.H}`;
  strip.style.setProperty('--ar', ar);
  const w = Math.round(clamp(64 * (run.scene.W / run.scene.H), 52, 112));
  strip.innerHTML = list.map((f) => `
    <div class="thumb" data-i="${f.i}" style="width:${w}px">
      <button class="thumb-hit" type="button" aria-label="${frameLabel(f)}"><canvas width="${Math.min(160, run.scene.W)}" height="${Math.round(Math.min(160, run.scene.W) / (run.scene.W / run.scene.H))}"></canvas>
      <span class="t-label"><span>${shortLabel(f)}</span><em></em></span></button>
      <button class="inc" type="button"></button>
    </div>`).join('') || `<p class="hint" style="padding:16px 4px">${filter === 'out' ? 'No frames left out.' : 'No frames yet.'}</p>`;
  thumbObserver?.disconnect();
  thumbObserver = new IntersectionObserver((entries) => {
    entries.forEach((e) => { if (e.isIntersecting) { e.target.dataset.visible = '1'; paintThumb(e.target); } });
  }, { root: strip, rootMargin: '0px 300px' });
  $$('.thumb', strip).forEach((el) => {
    const f = run.frames[+el.dataset.i];
    $('.thumb-hit', el).onclick = () => { stop(); titlePreview = false; cur = f.i; if (mode === 'compare') { mode = 'play'; $$('#mode-seg button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.v === 'play')); applyMode(); } drawPlayer(); };
    $('.inc', el).onclick = () => toggleInclude(f);
    markThumbEl(el, f);
    thumbObserver.observe(el);
  });
  updateCounts();
  markCurrentThumb();
}
function paintThumb(el) {
  const f = run.frames[+el.dataset.i];
  if (!f || f.ready === false || el.dataset.painted === run.view) return;
  const c = $('canvas', el), ctx = c.getContext('2d');
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(frameSrc(f), 0, 0, c.width, c.height);
  el.dataset.painted = run.view;
}
function markThumbEl(el, f) {
  el.classList.toggle('pending', f.ready === false);
  el.classList.toggle('out', f.checked !== false && !f.included);
  const inc = $('.inc', el);
  inc.hidden = f.checked === false;
  inc.setAttribute('aria-pressed', f.included);
  inc.setAttribute('aria-label', f.included ? `Leave ${shortLabel(f)} out of the video` : `Put ${shortLabel(f)} back in the video`);
  inc.title = f.included ? 'In the video. Click to leave out' : `Left out${f.reason ? `: ${f.reason}` : ''}. Click to put back`;
  inc.innerHTML = f.included ? icon('check', 'sm') : icon('x', 'sm');
  const em = $('em', el);
  em.textContent = f.checked === false || f.included ? '' : f.auto === 'ok' ? 'by you' : { cloudy: 'cloud', hazy: 'haze', dup: 'duplicate', dropped: 'gaps' }[f.auto] || '';
  if (el.dataset.visible) paintThumb(el);
}
function markThumb(f) {
  const el = $(`#strip .thumb[data-i="${f.i}"]`);
  if (el) markThumbEl(el, f);
  else if (filter === 'all' && f.ready) renderStrip();
}
function markCurrentThumb() {
  $$('#strip .thumb.current').forEach((el) => el.classList.remove('current'));
  $(`#strip .thumb[data-i="${cur}"]`)?.classList.add('current');
}
function scrollThumbIntoView() {
  const el = $(`#strip .thumb[data-i="${cur}"]`);
  if (!el) return;
  const strip = $('#strip');
  const l = el.offsetLeft - strip.offsetLeft, r = l + el.offsetWidth;
  if (l < strip.scrollLeft || r > strip.scrollLeft + strip.clientWidth) strip.scrollTo({ left: l - strip.clientWidth / 2 + el.offsetWidth / 2, behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
}
function toggleInclude(f) {
  if (f.checked === false) return;
  f.included = !f.included;
  markThumb(f);
  updateCounts();
  renderDetails();
  updateExportSummary();
  if (f.i === cur) drawPlayer();
  if (filter !== 'all') renderStrip();
}
function updateCounts() {
  if (!run) return;
  const fr = run.frames.filter((f) => f.checked !== false);
  $('#n-all').textContent = fmtInt(run.frames.length);
  $('#n-in').textContent = fmtInt(fr.filter((f) => f.included).length);
  $('#n-out').textContent = fmtInt(fr.filter((f) => !f.included).length);
}

function renderDetails() {
  if (!run) return;
  const c = run.cfg, g = geom(c);
  const inc = run.frames.filter((f) => f.included).length;
  const rows = [
    ['Satellite', `${SENSORS[c.sensor].name}, ${SENSORS[c.sensor].res} m pixels`],
    ['Area', `${fmtKm(g.w)} × ${fmtKm(g.h)} km (${c.aspect})`],
    ['Image size', `${fmtInt(g.pxW)} × ${fmtInt(g.pxH)} px`],
    ['Time span', `${fmtDate(new Date(c.start))} – ${fmtDate(new Date(c.end))}`],
    ['Season', seasonLabel(c.months)],
    ['Frames', MODES[c.mode]],
    ['Passes found', fmtInt(run.plan.passes.length)],
    ['In the video', `${fmtInt(inc)} of ${fmtInt(run.frames.length)}`],
  ];
  $('#run-kv').innerHTML = rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('');
  const out = run.frames.filter((f) => !f.included);
  const groups = [
    ['Cloud over the area', out.filter((f) => f.auto === 'cloudy').length],
    ['Haze or cloud shadow', out.filter((f) => f.auto === 'hazy').length],
    ['Same day as another pass', out.filter((f) => f.auto === 'dup').length],
    ['Not enough clear pixels', out.filter((f) => f.auto === 'dropped').length],
    ['Left out by you', out.filter((f) => f.auto === 'ok').length],
  ].filter(([, n]) => n);
  const max = Math.max(1, ...groups.map(([, n]) => n));
  $('#reasons').innerHTML = groups.length
    ? groups.map(([k, n]) => `<div class="reason"><span>${k}</span><span class="n">${n}</span><div class="bar"><i style="width:${(n / max) * 100}%"></i></div></div>`).join('')
    : '<p class="hint">Every frame is in the video.</p>';
}

// Export (simulated)
let fmt = 'mp4';
function exportDims() {
  const c = run.cfg, g = geom(c);
  const size = $('#size').value;
  if (size === 'orig') return [g.pxW, g.pxH];
  const short = size === '1080' ? 1080 : 720;
  const ar = AR[c.aspect];
  return ar >= 1 ? [Math.round((short * ar) / 2) * 2, short] : [short, Math.round(short / ar / 2) * 2];
}
function updateExportSummary() {
  if (!run) return;
  const n = run.frames.filter((f) => f.included).length;
  const fps = +$('#fps').value;
  const secs = n / fps + ($('#title-on').checked ? 1.5 : 0) + ($('#hold').checked ? 1 : 0);
  const [w, h] = exportDims();
  $('#fps-out').textContent = `${fps} frame${fps > 1 ? 's' : ''} per second`;
  const busy = job && job.run === run;
  $('#export-summary').textContent = busy ? 'Waiting for frames…' : `${n} frames · ${w} × ${h}`;
  $('#export-len').textContent = busy ? '' : `${secs.toFixed(1)} s`;
  $('#export-label').textContent = `Export ${fmt.toUpperCase()}`;
  $('#export').disabled = !n || busy;
  $('#zip').disabled = !n || busy;
}
function renderExports() {
  $('#exports').innerHTML = run.exports.map((x) => `<li>${icon('film', 'sm')}<span class="x-name">${x.name}</span><span class="x-size">${x.size}</span><button class="icon-btn" type="button" aria-label="Download ${x.name}" data-mock="1">${icon('download', 'sm')}</button></li>`).join('');
  $$('#exports [data-mock]').forEach((b) => { b.onclick = () => toast('Mockup: nothing is saved to disk.', 'info'); });
}
function doExport() {
  const bar = $('#export-bar');
  bar.hidden = false;
  const i = $('i', bar);
  const t0 = performance.now();
  $('#export').disabled = true;
  const tick = () => {
    const p = Math.min(1, (performance.now() - t0) / 1400);
    i.style.width = `${p * 100}%`;
    if (p < 1) return requestAnimationFrame(tick);
    bar.hidden = true;
    i.style.width = '0';
    const n = run.frames.filter((f) => f.included).length;
    const [w, h] = exportDims();
    const mb = n * (w * h) / 2e6 * { mp4: 0.11, webp: 0.25, gif: 0.75 }[fmt];
    const name = `${slug(run.cfg.place.name)}-${run.cfg.start.slice(0, 4)}-${run.cfg.end.slice(0, 4)}.${fmt}`;
    run.exports.unshift({ name, size: mb < 1 ? `${Math.round(mb * 1000)} KB` : `${mb.toFixed(1)} MB` });
    renderExports();
    updateExportSummary();
    toast(`Exported ${name}`);
  };
  requestAnimationFrame(tick);
}

// ---------------------------------------------------------------- places and history pages

function thumbCanvas(cfg, maxPx = 220) {
  const g = geom(cfg);
  const sc = makeScene({ widthKm: g.w, heightKm: g.h, resM: SENSORS[cfg.sensor].res, seed: placeSeed(cfg.place.lat, cfg.place.lon), maxPx });
  return renderFrame(sc, new Date(cfg.end || iso(TODAY)), cfg.view || 'natural');
}

function renderPlaces() {
  const wrap = $('#place-cards');
  if (!state.places.length) {
    wrap.innerHTML = `<div class="empty" style="grid-column:1/-1">${icon('star')}<h2>No saved places yet</h2><p>On the Create page, press the star next to the place name.</p></div>`;
    return;
  }
  wrap.innerHTML = state.places.map((p, i) => `
    <article class="card">
      <div class="c-img" data-i="${i}"></div>
      <div class="c-body">
        <div><h3>${esc(p.name)}</h3><p class="meta">${fmtKm(p.widthKm)} km wide · ${p.aspect} · ${SENSORS[p.sensor].name} · ${MODES[p.mode].toLowerCase()}</p></div>
        <div class="c-actions">
          <button class="btn" type="button" data-open="${i}">${icon('map', 'sm')}Open</button>
          <button class="icon-btn" type="button" data-del="${i}" aria-label="Remove ${esc(p.name)}">${icon('trash', 'sm')}</button>
        </div>
      </div>
    </article>`).join('');
  $$('.c-img', wrap).forEach((el) => {
    const p = state.places[+el.dataset.i];
    const c = thumbCanvas({ place: p, widthKm: p.widthKm, aspect: p.aspect, sensor: p.sensor, end: iso(TODAY) });
    c.style.width = AR[p.aspect] >= 1 ? '100%' : 'auto';
    c.style.height = AR[p.aspect] >= 1 ? 'auto' : '100%';
    c.style.imageRendering = 'auto';
    el.appendChild(c);
  });
  $$('[data-open]', wrap).forEach((b) => {
    b.onclick = () => {
      const p = state.places[+b.dataset.open];
      Object.assign(state, { place: { name: p.name, lat: p.lat, lon: p.lon }, namedAt: { lat: p.lat, lon: p.lon }, widthKm: p.widthKm, aspect: p.aspect, sensor: p.sensor, mode: p.mode });
      if (p.sensor === 'landsat' && state.start < '1984-01-01') state.start = '1984-01-01';
      if (p.sensor === 'landsat') state.start = SENSORS.landsat.min;
      else state.start = iso(addDays(TODAY, -365));
      state.end = iso(TODAY);
      syncSidebar();
      location.hash = '#create';
      setTimeout(() => { updateBox(); fitBox(); afterBoxChange(); }, 60);
    };
  });
  $$('[data-del]', wrap).forEach((b) => {
    b.onclick = () => {
      const i = +b.dataset.del;
      const [removed] = state.places.splice(i, 1);
      save();
      renderPlaces();
      updateStar();
      const t = $('#toast');
      toast(`Removed ${esc(removed.name)}. <button class="btn btn-ghost" style="height:28px" id="undo">Undo</button>`, 'info');
      $('#undo', t).onclick = () => { state.places.splice(i, 0, removed); save(); renderPlaces(); updateStar(); t.classList.remove('show'); };
    };
  });
}

function renderHistory() {
  const wrap = $('#runs');
  wrap.innerHTML = runs.map((r, i) => {
    const inc = r.frames.filter((f) => f.included).length;
    const when = `${fmtDate(new Date(iso(r.created)))}, ${String(r.created.getHours()).padStart(2, '0')}:${String(r.created.getMinutes()).padStart(2, '0')}`;
    const status = r.status === 'running' ? 'Running' : r.status === 'cancelled' ? 'Cancelled' : 'Done';
    return `<div class="run-row">
      <canvas data-i="${i}" aria-hidden="true"></canvas>
      <div><h3>${esc(runTitle(r))}</h3><p class="meta">${runSub(r)} · ${r.status === 'done' ? `${inc} frames · ` : ''}${VIEWS[r.view].name} · ${when}</p></div>
      <span class="status ${r.status}">${status}</span>
      <button class="btn" type="button" data-open="${i}" ${r.status === 'cancelled' ? 'disabled' : ''}>${icon('open', 'sm')}Open</button>
    </div>`;
  }).join('');
  $$('canvas', wrap).forEach((c) => {
    const r = runs[+c.dataset.i];
    const f = r.frames.find((x) => x.included) || r.frames[0];
    if (!f) return;
    const src = frameSrc(f, r);
    c.width = 224; c.height = 126;
    const ctx = c.getContext('2d');
    const s = Math.max(c.width / src.width, c.height / src.height);
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(src, (c.width - src.width * s) / 2, (c.height - src.height * s) / 2, src.width * s, src.height * s);
  });
  $$('[data-open]', wrap).forEach((b) => { b.onclick = () => { openRun(runs[+b.dataset.open]); location.hash = '#studio'; }; });
}

function seedHistory() {
  const now = new Date();
  const mk = (over, hoursAgo, status = 'done') => {
    const cfg = { ...cfgSnapshot(), ...over };
    const r = makeRun(cfg, { status, created: new Date(now - hoursAgo * 36e5) });
    r.frames.forEach((f) => { f.ready = f.checked = true; });
    return r;
  };
  runs.push(
    mk({ place: { name: 'Union Buildings, Pretoria', lat: -25.74, lon: 28.2119 }, widthKm: 3, aspect: '16:9', sensor: 's2', start: iso(addDays(TODAY, -365)), end: iso(TODAY), months: [], mode: 'dates', view: 'natural' }, 2),
    mk({ place: { name: 'Hartbeespoort Dam', lat: -25.745, lon: 27.875 }, widthKm: 9, aspect: '16:9', sensor: 'landsat', start: '1984-01-01', end: iso(TODAY), months: [5, 6, 7, 8, 9], mode: 'yearly', view: 'water' }, 30),
    mk({ place: { name: 'Union Buildings, Pretoria', lat: -25.74, lon: 28.2119 }, widthKm: 3, aspect: '1:1', sensor: 's2', start: iso(addDays(TODAY, -730)), end: iso(TODAY), months: [], mode: 'monthly', view: 'plants' }, 75),
    mk({ place: { name: 'Lake Mead, Nevada', lat: 36.13, lon: -114.43 }, widthKm: 18, aspect: '1:1', sensor: 'landsat', start: '2000-01-01', end: iso(TODAY), months: [], mode: 'yearly', view: 'natural' }, 140, 'cancelled'),
  );
}

// ---------------------------------------------------------------- routing

function route() {
  const page = (location.hash || '#create').slice(1);
  const valid = ['create', 'studio', 'places', 'history'].includes(page) ? page : 'create';
  $$('.page').forEach((p) => p.classList.toggle('active', p.id === `page-${valid}`));
  $$('.tabs a').forEach((a) => (a.dataset.page === valid ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current')));
  if (valid !== 'studio') stop();
  if (valid === 'create' && map) setTimeout(() => map.resize(), 0);
  if (valid === 'studio') requestAnimationFrame(layoutStage);
  if (valid === 'places') renderPlaces();
  if (valid === 'history') renderHistory();
}

// ---------------------------------------------------------------- wire up

function wire() {
  hydrateIcons();

  // Create sidebar
  $('#place-name').addEventListener('input', (e) => { state.place.name = e.target.value; state.namedAt = { lat: state.place.lat, lon: state.place.lon }; updatePlaceHint(); updateStar(); save(); });
  $('#star').onclick = () => {
    const k = placeKey(state.place);
    const i = state.places.findIndex((p) => placeKey(p) === k);
    if (i >= 0) { state.places.splice(i, 1); toast('Removed from saved places.', 'info'); }
    else { state.places.unshift({ ...state.place, widthKm: state.widthKm, aspect: state.aspect, sensor: state.sensor, mode: state.mode }); toast(`Saved ${esc(state.place.name)} to places.`); }
    updateStar();
    save();
  };
  $$('input[name=sensor]').forEach((r) => r.addEventListener('change', () => {
    state.sensor = r.value;
    if (r.value === 'landsat') { state.start = SENSORS.landsat.min; state.mode = 'yearly'; }
    else { state.start = iso(addDays(TODAY, -365)); state.mode = 'dates'; }
    state.end = iso(TODAY);
    syncSidebar();
    updateBox();
    onSettings();
    scheduleViewPreviews();
  }));
  $$('input[name=mode]').forEach((r) => r.addEventListener('change', () => { state.mode = r.value; onSettings(); }));
  $('#start').addEventListener('change', (e) => { state.start = e.target.value; onSettings(); });
  $('#end').addEventListener('change', (e) => { state.end = e.target.value; onSettings(); scheduleViewPreviews(); });
  const strictHints = {
    relaxed: 'Keeps more frames, including ones with light haze or small clouds.',
    balanced: 'Drops frames with noticeable cloud. You can still add or remove frames by hand afterwards.',
    strict: 'Only very clear frames. Fewer frames, cleaner video.',
  };
  $$('#strict button').forEach((b) => { b.onclick = () => { state.strict = b.dataset.v; $$('#strict button').forEach((x) => x.setAttribute('aria-pressed', x === b)); $('#strict-hint').textContent = strictHints[state.strict]; onSettings(); }; });
  $$('input[type=range]').forEach((r) => { setFill(r); r.addEventListener('input', () => setFill(r)); });
  $$('#basemap button').forEach((b) => { b.onclick = () => { state.basemap = b.dataset.v; applyBasemap(); save(); }; });
  $('#search').addEventListener('submit', (e) => { e.preventDefault(); runSearch($('#q').value); });
  $('#q').addEventListener('keydown', (e) => { if (e.key === 'Escape') $('#results').hidden = true; });
  document.addEventListener('click', (e) => { if (!e.target.closest('#search')) $('#results').hidden = true; });
  $('#make').onclick = () => { if (job) { toast('A timelapse is already being made. Cancel it first, or wait.', 'info'); return; } startJob(); };

  // Studio
  $('#cancel').onclick = cancelJob;
  $('#play').onclick = togglePlay;
  $('#prev').onclick = () => step(-1);
  $('#next').onclick = () => step(1);
  $('#scrub').addEventListener('input', (e) => { stop(); titlePreview = false; const list = visibleFrames(); const f = list[+e.target.value]; if (f) { cur = f.i; drawPlayer(); scrollThumbIntoView(); } });
  $$('#mode-seg button').forEach((b) => { b.onclick = () => { mode = b.dataset.v; $$('#mode-seg button').forEach((x) => x.setAttribute('aria-pressed', x === b)); applyMode(); }; });
  $$('#strip-filter button').forEach((b) => { b.onclick = () => { filter = b.dataset.v; $$('#strip-filter button').forEach((x) => x.setAttribute('aria-pressed', x === b)); renderStrip(); updateReadout(); }; });
  $('#cmp-range').addEventListener('input', drawCompare);
  $('#cmp-sel-a').addEventListener('change', drawCompare);
  $('#cmp-sel-b').addEventListener('change', drawCompare);
  $('#swap').onclick = () => { const a = $('#cmp-sel-a'), b = $('#cmp-sel-b'); [a.value, b.value] = [b.value, a.value]; drawCompare(); };
  $('#run-view').addEventListener('change', (e) => {
    run.view = e.target.value;
    $$('#strip .thumb').forEach((el) => { delete el.dataset.painted; if (el.dataset.visible) paintThumb(el); });
    drawPlayer();
    drawCompare();
    renderHistory();
    toast(`Showing ${VIEWS[run.view].name.toLowerCase()}, re-rendered from cached imagery.`);
  });
  $$('#side-tabs button').forEach((b) => { b.onclick = () => { $$('#side-tabs button').forEach((x) => x.setAttribute('aria-pressed', x === b)); $('#tab-export').hidden = b.dataset.v !== 'export'; $('#tab-details').hidden = b.dataset.v !== 'details'; }; });
  $$('#formats .fmt').forEach((b) => { b.onclick = () => { fmt = b.dataset.v; $$('#formats .fmt').forEach((x) => x.setAttribute('aria-pressed', x === b)); updateExportSummary(); }; });
  ['#fps', '#size', '#hold', '#xfade'].forEach((s) => $(s).addEventListener('input', updateExportSummary));
  $('#title-on').addEventListener('change', (e) => {
    $('#title-fields').hidden = !e.target.checked;
    titlePreview = e.target.checked && !playing;
    drawPlayer();
    updateExportSummary();
  });
  ['#title-text', '#title-sub'].forEach((s) => $(s).addEventListener('input', () => { titlePreview = true; stop(); drawPlayer(); }));
  $('#export').onclick = doExport;
  $('#zip').onclick = () => toast('Mockup: the ZIP would hold every frame as a PNG.', 'info');
  $('#edit-run').onclick = () => {
    Object.assign(state, structuredClone(run.cfg));
    state.namedAt = { ...state.place };
    syncSidebar();
    setTimeout(() => { updateBox(); fitBox(); afterBoxChange(); }, 60);
  };

  document.addEventListener('keydown', (e) => {
    if (!$('#page-studio').classList.contains('active') || !run) return;
    if (e.target.closest('input:not([type=range]), select, textarea, dialog') || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === ' ' && !e.target.closest('button')) { e.preventDefault(); togglePlay(); }
    else if (e.key === 'ArrowLeft' && !e.target.closest('input[type=range]')) { e.preventDefault(); step(-1); }
    else if (e.key === 'ArrowRight' && !e.target.closest('input[type=range]')) { e.preventDefault(); step(1); }
    else if (e.key.toLowerCase() === 'x') { const f = run.frames[cur]; if (f) toggleInclude(f); }
  });

  // Chrome
  $('#about-btn').onclick = () => $('#about').showModal();
  $('#about-close').onclick = () => $('#about').close();
  $('#mock-btn').onclick = () => { const n = $('#mock-note'); n.hidden = !n.hidden; $('#mock-btn').setAttribute('aria-expanded', !n.hidden); };
  window.addEventListener('resize', debounce(() => { if ($('#page-studio').classList.contains('active')) layoutStage(); }, 100));
  window.addEventListener('hashchange', route);
}

wire();
syncSidebar();
seedHistory();
openRun(runs[0]);
renderHistory();
initMap();
scheduleEstimate();
route();
