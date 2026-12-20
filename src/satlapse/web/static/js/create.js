// The Create page: place, satellite, time span, season, frames, view, and the map box.

import { api } from './api.js';
import { AreaMap } from './map.js';
import { ASPECTS, clampWidth, distKm, heightKm } from './area.js';
import { t, tr } from './i18n.js';
import { $, $$, esc, debounce, toast, MONTHS, addDays, seasonLabel } from './ui.js';

const KEY = 'satlapse.create.v1';
const STRICT_HINTS = {
  relaxed: t('Keeps more frames, including ones with light haze or small clouds.'),
  balanced: t('Drops frames with noticeable cloud. You can still add or remove frames by hand afterwards.'),
  strict: t('Only very clear frames. Fewer frames, cleaner video.'),
};
// Example colours for each view, until real previews of your area are available.
const SWATCH = {
  natural: 'linear-gradient(135deg,#59683f 0%,#8b7d5c 35%,#b4a487 60%,#3e4a33 100%)',
  infrared: 'linear-gradient(135deg,#b3394a 0%,#7f8c95 40%,#c96a6a 65%,#16191d 100%)',
};

export class CreatePage {
  constructor(app) {
    this.app = app;
    this.cfg = app.config;
    this.sources = Object.fromEntries(this.cfg.sources.map((s) => [s.key, s]));
    this.views = Object.fromEntries(this.cfg.views.map((v) => [v.key, v]));
    this.state = this._load();
  }

  // ------------------------------------------------------------ state

  _defaults() {
    const d = this.cfg.defaults;
    return {
      name: d.name,
      namedAt: { lat: d.area.lat, lon: d.area.lon },
      area: { ...d.area },
      source: d.source,
      start: addDays(this.cfg.today, -365),
      end: this.cfg.today,
      months: [],
      mode: d.mode,
      view: d.view,
      strict: 'balanced',
      basemap: 'streets',
    };
  }

  _load() {
    const d = this._defaults();
    try {
      const s = { ...d, ...JSON.parse(localStorage.getItem(KEY) || '{}') };
      if (!this.sources[s.source]) s.source = d.source;
      if (!this.views[s.view]) s.view = d.view;
      if (!ASPECTS[s.area?.aspect]) s.area = d.area;
      return s;
    } catch {
      return d;
    }
  }

  saveNow() { localStorage.setItem(KEY, JSON.stringify(this.state)); }

  save = debounce(() => {
    this.saveNow();
    this.updateSummary();
  }, 200);

  get source() { return this.sources[this.state.source]; }

  // ------------------------------------------------------------ render

  init() {
    this._renderSources();
    this._renderModes();
    $$('#strict button').forEach((b) => { b.dataset.tip = STRICT_HINTS[b.dataset.v]; });
    this._renderViews();
    this._renderMonths();
    this._renderAspect();
    this._wire();
    this.sync();
    this.map = new AreaMap($('#map'), {
      config: this.cfg,
      area: () => this.state.area,
      resolution: () => this.source.resolution_m,
      onChange: (final) => { if (final) this.afterAreaChange(); },
      onAway: (away) => { $('#move-here').hidden = !away; },
    });
    this.map.setBasemap(this.state.basemap);
  }

  sync() {
    const s = this.state;
    $('#place-name').value = s.name;
    $$('input[name=source]').forEach((r) => { r.checked = r.value === s.source; });
    $$('input[name=mode]').forEach((r) => { r.checked = r.value === s.mode; });
    $$('#strict button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.v === s.strict));
    $('#strict-hint').textContent = STRICT_HINTS[s.strict];
    $$('#basemap button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.v === s.basemap));
    const st = $('#start'), en = $('#end');
    st.min = en.min = this.source.first_date;
    st.max = en.max = this.cfg.today;
    st.value = s.start;
    en.value = s.end;
    this._renderPresets();
    this._syncMonths();
    this._syncViews();
    this._syncAspect();
    this.updatePlaceHint();
    this.updateSummary();
    this.app.places.updateStar();
  }

  _renderSources() {
    $('#sources').innerHTML = this.cfg.sources.map((s) => `
      <label class="choice">
        <input type="radio" name="source" value="${s.key}">
        <span class="choice-body">
          <span class="choice-title">${esc(s.name)} <span class="tag">${s.resolution_m} m</span></span>
          <span class="choice-desc">${esc(s.summary)}</span>
        </span>
      </label>`).join('');
  }

  _renderModes() {
    $('#modes').innerHTML = this.cfg.modes.map((m) => `
      <label class="choice compact">
        <input type="radio" name="mode" value="${m.key}">
        <span class="choice-body">
          <span class="choice-title">${esc(m.name)}</span>
          <span class="choice-desc">${esc(m.summary)}</span>
        </span>
      </label>`).join('');
  }

  _renderViews() {
    $('#views').innerHTML = this.cfg.views.map((v) => {
      const bg = v.legend ? `linear-gradient(90deg,${v.legend.stops.join(',')})` : SWATCH[v.key] || 'var(--raised-2)';
      return `<button type="button" class="view-card" data-v="${v.key}" aria-pressed="false" data-tip="${esc(v.explain.match(/<b>(.*?)<\/b>/)?.[1] || '')}"><span class="swatch" style="background:${bg}" aria-hidden="true"></span><span>${esc(v.name)}</span></button>`;
    }).join('');
  }

  _syncViews() {
    $$('#views .view-card').forEach((b) => b.setAttribute('aria-pressed', b.dataset.v === this.state.view));
    const v = this.views[this.state.view];
    $('#view-text').innerHTML = v.explain; // trusted text from our own server (bold lead phrase)
    $('#view-legend').hidden = !v.legend;
    if (v.legend) {
      $('#legend-bar').style.background = `linear-gradient(90deg,${v.legend.stops.join(',')})`;
      $('#legend-l').textContent = v.legend.left;
      $('#legend-r').textContent = v.legend.right;
    }
  }

  _renderMonths() {
    $('#months').innerHTML = MONTHS.map((m, i) => `<button type="button" data-m="${i + 1}" aria-pressed="false" aria-label="${m}" data-tip="${m}">${m[0].toUpperCase()}</button>`).join('');
  }

  _syncMonths() {
    $$('#months button').forEach((b) => b.setAttribute('aria-pressed', this.state.months.includes(+b.dataset.m)));
    $('#season-label').textContent = seasonLabel(this.state.months);
  }

  _renderAspect() {
    const glyph = { '16:9': [16, 9], '1:1': [11, 11], '9:16': [8, 14] };
    const tip = { '16:9': t('Wide video, for YouTube and screens'), '1:1': t('Square video, for social feeds'), '9:16': t('Tall video, for stories and reels') };
    $('#aspect').innerHTML = Object.keys(ASPECTS).map((k) => `<button type="button" data-v="${k}" aria-pressed="false" data-tip="${tip[k]}"><span class="ar-glyph" style="width:${glyph[k][0]}px;height:${glyph[k][1]}px"></span>${k}</button>`).join('');
  }

  _syncAspect() {
    $$('#aspect button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.v === this.state.area.aspect));
  }

  _presets() {
    const today = this.cfg.today;
    return this.state.source === 'landsat'
      ? [[t('10 years'), addDays(today, -3652)], [t('20 years'), addDays(today, -7305)], [t('Since 1984'), this.source.first_date]]
      : [[t('6 months'), addDays(today, -182)], [t('1 year'), addDays(today, -365)], [t('2 years'), addDays(today, -730)], [t('3 years'), addDays(today, -1095)]];
  }

  _renderPresets() {
    $('#presets').innerHTML = this._presets().map(([label, start]) => {
      const on = this.state.start === start && this.state.end === this.cfg.today;
      return `<button type="button" class="chip" data-start="${start}" aria-pressed="${on}">${label}</button>`;
    }).join('');
  }

  updatePlaceHint() {
    const { area, namedAt } = this.state;
    const moved = distKm(area, namedAt) > Math.max(1, area.width_km * 0.6);
    $('#place-hint').innerHTML = `${area.lat.toFixed(4)}, ${area.lon.toFixed(4)} · `
      + (moved ? `<span style="color:var(--warn)">${t('You moved the box. Rename it?')}</span>` : t('drag the box to move it, a corner to resize'));
  }

  /** Settings changed: refresh the preview (it ignores repeats). */
  updateSummary() {
    this.app.estimate?.schedule();
  }

  /** What must change before a run is possible, in plain words. */
  validate() {
    const s = this.state, src = this.source, lim = this.cfg.limits, errs = [];
    if (s.area.lat < lim.min_lat || s.area.lat > lim.max_lat) errs.push(t('This is too close to the pole. Move the box between {south}° south and {north}° north.', { south: -lim.min_lat, north: lim.max_lat }));
    if (!s.start || !s.end) return [t('Pick a start and an end date.')];
    if (s.start > s.end) errs.push(t('The start date is after the end date.'));
    if (s.start < src.first_date) {
      const since = { name: src.name, year: src.first_date.slice(0, 4) };
      errs.push(src.key === 'sentinel-2' ? t('{name} data starts in {year}. Pick a later start, or switch to Landsat for older imagery.', since)
        : t('{name} data starts in {year}. Pick a later start.', since));
    };
    if (s.end > this.cfg.today) errs.push(t('The end date is in the future.'));
    const years = (new Date(s.end) - new Date(s.start)) / (365.25 * 864e5);
    if (years > src.max_span_years + 0.01) {
      const limit = { name: src.name, n: src.max_span_years };
      errs.push(src.key === 'sentinel-2' ? t('{name} runs are limited to {n} years. Shorten the time span or switch to Landsat.', limit)
        : t('{name} runs are limited to {n} years. Shorten the time span.', limit));
    };
    return errs;
  }

  afterAreaChange() {
    this.updatePlaceHint();
    this.updateSummary();
    this.app.places.updateStar();
    this.save();
  }

  /** Apply a place (from search or Saved places) and fly to it. */
  applyPlace({ name, area, source, mode, view }) {
    const s = this.state;
    s.name = name;
    s.area = { ...s.area, ...area };
    s.area.width_km = clampWidth(s.area.width_km, s.area.aspect, this.cfg.limits);
    s.namedAt = { lat: s.area.lat, lon: s.area.lon };
    if (source && source !== s.source) this._setSource(source);
    if (mode) s.mode = mode;
    if (view && this.views[view]) s.view = view;
    this.sync();
    this.map.update();
    this.map.fit();
    this.save();
  }

  /** Load a past run's settings (from the Studio's "Change area or settings"). */
  applyRun(c) {
    const s = this.state;
    if (this.sources[c.source]) s.source = c.source;
    Object.assign(s, { start: c.start, end: c.end, months: [...c.months], mode: c.mode, strict: c.strict });
    this.applyPlace({ name: c.name || s.name, area: c.area, view: c.view });
  }

  _setSource(key) {
    const s = this.state;
    s.source = key;
    s.start = key === 'landsat' ? this.sources[key].first_date : addDays(this.cfg.today, -365);
    s.end = this.cfg.today;
    s.mode = this.sources[key].default_mode;
  }

  // ------------------------------------------------------------ events

  _wire() {
    const s = this.state;
    const changed = () => { this.updateSummary(); this._renderPresets(); this.save(); };

    $('#place-name').addEventListener('input', (e) => {
      s.name = e.target.value;
      s.namedAt = { lat: s.area.lat, lon: s.area.lon };
      this.updatePlaceHint();
      this.app.places.updateStar();
      this.save();
    });
    $('#sources').addEventListener('change', (e) => {
      if (e.target.name !== 'source') return;
      this._setSource(e.target.value);
      this.sync();
      this.map.update();
      this.save();
    });
    $('#modes').addEventListener('change', (e) => { if (e.target.name === 'mode') { s.mode = e.target.value; this.save(); } });
    $('#presets').addEventListener('click', (e) => {
      const b = e.target.closest('.chip');
      if (!b) return;
      s.start = b.dataset.start;
      s.end = this.cfg.today;
      $('#start').value = s.start;
      $('#end').value = s.end;
      changed();
    });
    $('#start').addEventListener('change', (e) => { s.start = e.target.value; changed(); });
    $('#end').addEventListener('change', (e) => { s.end = e.target.value; changed(); });
    $('#months').addEventListener('click', (e) => {
      const b = e.target.closest('button');
      if (!b) return;
      const m = +b.dataset.m;
      s.months = s.months.includes(m) ? s.months.filter((x) => x !== m) : [...s.months, m];
      if (s.months.length === 12) s.months = [];
      this._syncMonths();
      this.save();
    });
    $('#views').addEventListener('click', (e) => {
      const b = e.target.closest('.view-card');
      if (!b) return;
      s.view = b.dataset.v;
      this._syncViews();
      this.save();
    });
    $('#strict').addEventListener('click', (e) => {
      const b = e.target.closest('button');
      if (!b) return;
      s.strict = b.dataset.v;
      this.sync();
      this.save();
    });
    $('#aspect').addEventListener('click', (e) => {
      const b = e.target.closest('button');
      if (!b) return;
      const a = s.area;
      const areaKm2 = a.width_km * heightKm(a);
      a.aspect = b.dataset.v;
      a.width_km = clampWidth(Math.sqrt(areaKm2 * ASPECTS[a.aspect]), a.aspect, this.cfg.limits);
      this._syncAspect();
      this.map.update();
      this.afterAreaChange();
    });
    $('#basemap').addEventListener('click', (e) => {
      const b = e.target.closest('button');
      if (!b) return;
      s.basemap = b.dataset.v;
      $$('#basemap button').forEach((x) => x.setAttribute('aria-pressed', x === b));
      this.map.setBasemap(s.basemap);
      this.save();
    });
    $('#fit').onclick = () => this.map.fit();
    $('#move-here').onclick = () => {
      const { lat, lon } = s.area;
      this.map.moveBoxHere();
      toast(t('Box moved here.'), { action: { label: t('Undo'), onClick: () => {
        Object.assign(s.area, { lat, lon });
        this.map.update();
        this.map.fit();
        this.afterAreaChange();
      } } });
    };
    $('#zin').onclick = () => this.map.zoomIn();
    $('#zout').onclick = () => this.map.zoomOut();

    // Search: only on submit (Nominatim policy forbids autocomplete)
    $('#search').addEventListener('submit', (e) => { e.preventDefault(); this.search($('#q').value); });
    $('#search').addEventListener('keydown', (e) => { // from the box or the list, which takes the focus
      if (e.key !== 'Escape' || $('#results').hidden) return;
      $('#results').hidden = true;
      $('#q').focus();
    });
    document.addEventListener('click', (e) => { if (!e.target.closest('#search')) $('#results').hidden = true; });
  }

  async search(q) {
    q = q.trim();
    const list = $('#results');
    if (!q) { list.hidden = true; return; }
    list.hidden = false;
    list.innerHTML = `<li class="r-empty">${t('Searching…')}</li>`;
    let data;
    try {
      data = await api.geocode(q);
    } catch (e) {
      list.innerHTML = `<li class="r-empty">${esc(e.message)}</li>`;
      return;
    }
    const items = data.results;
    if (!items.length) {
      list.innerHTML = `<li class="r-empty">${t('No places found. Try a town, suburb or street name, or coordinates.')}</li>`;
      return;
    }
    list.innerHTML = items.map((it, i) => `<li><button type="button" data-i="${i}"><span class="r-name">${esc(it.name)}</span><span class="r-detail">${esc(it.kind === 'coordinates' ? tr(it.detail) : [tr(it.kind), it.detail].filter(Boolean).join(' · '))}</span></button></li>`).join('')
      + (items[0].kind === 'coordinates' ? '' : `<li class="r-credit">${esc(tr(data.attribution))}</li>`);
    $$('button', list).forEach((b) => { b.onclick = () => this.pick(items[+b.dataset.i]); });
    $('button', list)?.focus();
  }

  pick(it) {
    const a = this.state.area;
    let width = a.width_km;
    if (it.bbox) {
      const [w, s, e, n] = it.bbox;
      const bw = (e - w) * 111.32 * Math.cos((it.lat * Math.PI) / 180);
      const bh = (n - s) * 111.32;
      width = Math.max(1.5, Math.max(bw, bh * ASPECTS[a.aspect]) * 1.15);
    }
    $('#results').hidden = true;
    $('#q').value = '';
    this.applyPlace({ name: it.kind === 'coordinates' ? t('Area at {where}', { where: it.name }) : it.name, area: { lat: it.lat, lon: it.lon, width_km: width } });
  }

  onShow() { this.map?.resize(); }
}
