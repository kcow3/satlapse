// The map: dark street style or 2016 satellite layer, with the video-shaped area box.
// Drag the box (or its centre) to move it; drag a corner to resize, keeping the aspect.

import * as maplibregl from '/static/vendor/maplibre/maplibre-gl.mjs';
import { bbox, clampWidth, ASPECTS, pixels } from './area.js';
import { t } from './i18n.js';
import { clamp, fmtKm } from './ui.js';

const ACCENT = '#8ab4ff';

export class AreaMap {
  /**
   * @param {HTMLElement} container
   * @param {object} opts { config, area: () => area, resolution: () => metres, onChange: (final) => void,
   *   onAway: (away) => void } (away: the middle of the map is outside the box)
   */
  constructor(container, opts) {
    this.opts = opts;
    this.ready = false;
    const a = opts.area();
    this.map = new maplibregl.Map({
      container,
      style: opts.config.map.style,
      center: [a.lon, a.lat],
      zoom: 12.5,
      attributionControl: { compact: true },
      dragRotate: false,
      pitchWithRotate: false,
      maxPitch: 0,
    });
    this.map.touchZoomRotate.disableRotation();
    this.map.keyboard.disableRotation();
    // The street style names a few fill patterns it does not ship; draw them as nothing.
    this.map.setMissingStyleImageResolver((id) => {
      if (!this.map.hasImage(id)) this.map.addImage(id, { width: 1, height: 1, data: new Uint8Array(4) });
    });
    // Not 'load': that waits for every tile, and the box should show at once on a slow connection.
    this.map.once('style.load', () => this._onLoad());
    this.map.on('error', (e) => console.warn('Map:', e?.error?.message || e));
    this.map.on('move', () => this._checkAway());
    this._wireDrag();
  }

  _onLoad() {
    const m = this.map;
    const sat = this.opts.config.map.satellite;
    m.addSource('satellite', { type: 'raster', tiles: [sat.tiles], tileSize: 256, maxzoom: sat.maxzoom, attribution: sat.attribution });
    // Above every street and building, below the place names that come after them in the style.
    const layers = m.getStyle().layers;
    const names = layers.slice(layers.findLastIndex((l) => l.type !== 'symbol') + 1);
    this._names = names.map((l) => ({
      id: l.id, color: m.getPaintProperty(l.id, 'text-color'), halo: m.getPaintProperty(l.id, 'text-halo-color'),
    }));
    m.addLayer({ id: 'satellite', type: 'raster', source: 'satellite', layout: { visibility: 'none' }, paint: { 'raster-brightness-max': 0.9 } }, names[0]?.id);
    m.addSource('mask', { type: 'geojson', data: this._maskGeo() });
    m.addSource('box', { type: 'geojson', data: this._boxGeo() });
    m.addLayer({ id: 'mask', type: 'fill', source: 'mask', paint: { 'fill-color': '#04060a', 'fill-opacity': 0.5 } });
    m.addLayer({ id: 'box-fill', type: 'fill', source: 'box', paint: { 'fill-color': ACCENT, 'fill-opacity': 0.05 } });
    m.addLayer({ id: 'box-glow', type: 'line', source: 'box', paint: { 'line-color': ACCENT, 'line-width': 9, 'line-blur': 7, 'line-opacity': 0.5 } });
    m.addLayer({ id: 'box-line', type: 'line', source: 'box', paint: { 'line-color': '#a9c7ff', 'line-width': 2 } });
    this._makeHandles();
    this.ready = true;
    this.setBasemap(this._basemap || 'streets');
    this.update();
    this.fit(false);
  }

  _boxGeo() {
    const b = bbox(this.opts.area());
    return { type: 'Feature', properties: {}, geometry: { type: 'Polygon', coordinates: [[[b.west, b.south], [b.east, b.south], [b.east, b.north], [b.west, b.north], [b.west, b.south]]] } };
  }

  _maskGeo() {
    const b = bbox(this.opts.area());
    return {
      type: 'Feature', properties: {},
      geometry: { type: 'Polygon', coordinates: [[[-180, -85], [180, -85], [180, 85], [-180, 85], [-180, -85]], [[b.west, b.south], [b.west, b.north], [b.east, b.north], [b.east, b.south], [b.west, b.south]]] },
    };
  }

  _makeHandles() {
    const m = this.map;
    this.corners = ['nw', 'ne', 'se', 'sw'].map((c) => {
      const el = document.createElement('div');
      el.className = `handle ${c === 'nw' || c === 'se' ? 'nwse' : 'nesw'}`;
      el.dataset.tip = t('Drag to resize');
      const mk = new maplibregl.Marker({ element: el, draggable: true }).setLngLat([0, 0]).addTo(m);
      mk.on('drag', () => {
        const a = this.opts.area();
        const p = mk.getLngLat();
        const hw = Math.abs(p.lng - a.lon) * 111.32 * Math.cos((a.lat * Math.PI) / 180);
        const hh = Math.abs(p.lat - a.lat) * 111.32;
        a.width_km = clampWidth(Math.max(hw * 2, hh * 2 * ASPECTS[a.aspect]), a.aspect, this.opts.config.limits);
        this.update(c);
        this.opts.onChange(false);
      });
      mk.on('dragend', () => { this.update(); this.opts.onChange(true); });
      return { c, mk };
    });
    const cel = document.createElement('div');
    cel.className = 'center-dot';
    cel.dataset.tip = t('Drag to move');
    this.center = new maplibregl.Marker({ element: cel, draggable: true }).setLngLat([0, 0]).addTo(m);
    this.center.on('drag', () => {
      const a = this.opts.area();
      const p = this.center.getLngLat();
      a.lat = clamp(p.lat, this.opts.config.limits.min_lat, this.opts.config.limits.max_lat);
      a.lon = ((p.lng + 540) % 360) - 180;
      this.update('center');
      this.opts.onChange(false);
    });
    this.center.on('dragend', () => this.opts.onChange(true));
    const lel = document.createElement('div');
    lel.className = 'box-label';
    this.label = new maplibregl.Marker({ element: lel, anchor: 'bottom', offset: [0, -12] }).setLngLat([0, 0]).addTo(m);
  }

  _wireDrag() {
    const m = this.map;
    let drag = null;
    const start = (e) => {
      // Presses on a corner handle or the centre dot bubble up here too; those markers handle themselves.
      if (e.originalEvent.target.closest('.maplibregl-marker')) return;
      e.preventDefault();
      const a = this.opts.area();
      drag = { start: e.lngLat, lat: a.lat, lon: a.lon };
      m.getCanvas().style.cursor = 'grabbing';
    };
    const move = (e) => {
      if (!drag) return;
      const a = this.opts.area();
      const lim = this.opts.config.limits;
      a.lat = clamp(drag.lat + (e.lngLat.lat - drag.start.lat), lim.min_lat, lim.max_lat);
      a.lon = ((drag.lon + (e.lngLat.lng - drag.start.lng) + 540) % 360) - 180;
      this.update();
      this.opts.onChange(false);
    };
    const end = () => {
      if (!drag) return;
      drag = null;
      m.getCanvas().style.cursor = '';
      this.opts.onChange(true);
    };
    m.on('mousedown', 'box-fill', (e) => { if (e.originalEvent.button === 0) start(e); });
    m.on('touchstart', 'box-fill', (e) => { if (e.points.length === 1) start(e); });
    m.on('mousemove', move);
    m.on('touchmove', move);
    m.on('mouseup', end);
    m.on('touchend', end);
    m.on('mouseenter', 'box-fill', () => { if (!drag) m.getCanvas().style.cursor = 'move'; });
    m.on('mouseleave', 'box-fill', () => { if (!drag) m.getCanvas().style.cursor = ''; });
  }

  _checkAway() {
    if (!this.ready) return;
    const c = this.map.getCenter();
    const b = bbox(this.opts.area());
    const away = c.lng < b.west || c.lng > b.east || c.lat < b.south || c.lat > b.north;
    if (away === this._away) return;
    this._away = away;
    this.opts.onAway(away);
  }

  /** Bring the box, at its current size, to the middle of the map. */
  moveBoxHere() {
    const a = this.opts.area();
    const lim = this.opts.config.limits;
    const c = this.map.getCenter().wrap();
    a.lat = clamp(c.lat, lim.min_lat, lim.max_lat);
    a.lon = c.lng;
    this.update();
    // Keep the view the user chose, unless the box would be a speck in it or spill out of it.
    const b = bbox(a);
    const nw = this.map.project([b.west, b.north]);
    const se = this.map.project([b.east, b.south]);
    const { clientWidth: w, clientHeight: h } = this.map.getContainer();
    if (Math.max(se.x - nw.x, se.y - nw.y) < 120 || nw.x < 0 || nw.y < 0 || se.x > w || se.y > h) this.fit();
    this.opts.onChange(true);
  }

  /** Redraw the box, handles and label from the current area. `skip` = the marker being dragged. */
  update(skip) {
    if (!this.ready) return;
    const a = this.opts.area();
    const b = bbox(a);
    this.map.getSource('box').setData(this._boxGeo());
    this.map.getSource('mask').setData(this._maskGeo());
    const pos = { nw: [b.west, b.north], ne: [b.east, b.north], se: [b.east, b.south], sw: [b.west, b.south] };
    this.corners.forEach(({ c, mk }) => { if (c !== skip) mk.setLngLat(pos[c]); });
    if (skip !== 'center') this.center.setLngLat([a.lon, a.lat]);
    this.label.setLngLat([a.lon, b.north]);
    if (this._away) this._checkAway(); // the box may have been dragged to the middle
    const res = this.opts.resolution();
    const [w, h] = pixels(a, res);
    const soft = Math.min(w, h) < 150;
    const el = this.label.getElement();
    el.classList.toggle('warn', soft);
    el.innerHTML = `${fmtKm(a.width_km)} × ${fmtKm(a.width_km / ASPECTS[a.aspect])} km<span class="sep">|</span>${t('{w} × {h} px at {res} m', { w, h, res })}${soft ? `<span class="sep">|</span>${t('soft')}` : ''}`;
  }

  fit(animate = true) {
    if (!this.ready) return;
    this.map.resize(); // the page may just have become visible
    const b = bbox(this.opts.area());
    const small = window.innerWidth < 900;
    this.map.fitBounds([[b.west, b.south], [b.east, b.north]], {
      padding: small ? { top: 120, bottom: 50, left: 30, right: 30 } : { top: 110, bottom: 90, left: 90, right: 90 },
      duration: animate && !matchMedia('(prefers-reduced-motion: reduce)').matches ? 900 : 0,
    });
  }

  setBasemap(kind) {
    this._basemap = kind;
    if (!this.ready) return;
    const sat = kind === 'satellite';
    this.map.setLayoutProperty('satellite', 'visibility', sat ? 'visible' : 'none');
    for (const n of this._names) { // the dark style's grey names are hard to read on imagery
      this.map.setPaintProperty(n.id, 'text-color', sat ? '#ffffff' : n.color);
      this.map.setPaintProperty(n.id, 'text-halo-color', sat ? 'rgba(0, 0, 0, .75)' : n.halo);
    }
  }

  zoomIn() { this.map.zoomIn(); }
  zoomOut() { this.map.zoomOut(); }
  resize() { this.map.resize(); }
}
