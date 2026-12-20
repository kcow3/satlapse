// The Studio: watch a run being made, review its frames, play it, and export it.

import { api } from './api.js';
import { waybackUrl } from './area.js';
import { locale, runTitle, t, tr } from './i18n.js';
import { $, $$, esc, icon, toast, clamp, fmtDec, fmtInt, fmtKm, debounce, monthYear, seasonLabel } from './ui.js';

const STAGES = [['find', t('Finding satellite passes')], ['download', t('Downloading imagery')], ['check', t('Checking clouds')], ['frames', t('Making frames')]];
const EXPORT_KEY = 'satlapse.export.v2';
const OLD_EXPORT_KEY = 'satlapse.export.v1'; // from before smooth transitions were on by default
const TITLE_MS = 1500;
const HOLD_MS = 1000;
const FADE_MS = 600; // longest fade, as in compose.py
// Keep in step with render.scale_factor: frames are enlarged so their short side is at least 600 px.
const MIN_SHORT_SIDE = 600;
const MAX_LONG_SIDE = 2000;
const ASPECT = { '16:9': [16, 9], '1:1': [1, 1], '9:16': [9, 16] };
const WHY = {
  cloud: t('Cloud or shadow over the box'),
  core: t('A small, solid cloud'),
  gaps: t('The satellite did not see all of the box'),
  'same-day': t('Same day as a clearer pass'),
  you: t('Left out by you'),
};
const FORMAT_NAMES = { mp4: 'MP4', webp: 'WebP', gif: 'GIF', zip: 'ZIP' };
const WHY_SHORT = { cloud: t('cloud'), core: t('cloud'), gaps: t('gaps'), 'same-day': t('same day'), you: t('by you') };

const dateOf = (f) => new Date(`${f.date}T00:00:00Z`);
// A blend covers a month ("2025-06") or a year ("2025"); its label is what the frame shows.
const blendOf = (f) => (Array.isArray(f.blended) ? (f.id.length === 7 ? 'month' : 'year') : null);
const shortDate = (f) => (blendOf(f) === 'month' ? monthYear(f.id) : blendOf(f) ? f.label : dateOf(f).toLocaleDateString(locale, { day: 'numeric', month: 'short', year: '2-digit', timeZone: 'UTC' }));
const longDate = (f) => {
  const kind = blendOf(f);
  if (kind === 'year') return f.label;
  return dateOf(f).toLocaleDateString(locale, { ...(kind ? {} : { day: 'numeric' }), month: 'long', year: 'numeric', timeZone: 'UTC' });
};
export const fmtBytes = (b) => (b < 1e6 ? `${Math.max(1, Math.round(b / 1e3))} KB` : `${fmtDec(b / 1e6)} MB`);

function scaleFactor(w, h) {
  let f = Math.max(1, Math.ceil(MIN_SHORT_SIDE / Math.min(w, h)));
  while (f > 1 && Math.max(w, h) * f > MAX_LONG_SIDE) f--;
  return f;
}

export class Studio {
  constructor(app) {
    this.app = app;
    this.run = null; // the run on screen
    this.live = false; // frames are still being made
    this.frames = [];
    this.cur = 0;
    this.playing = false;
    this.filter = 'all';
    this.images = new Map();
    this.pending = {};
    this.exporting = null;
    this.ready = null; // the newest finished export, {run, name}: its Download button stays on screen
    this.mode = 'play'; // or 'compare'
    this.settings = this._loadSettings();
  }

  // ------------------------------------------------------------ setup

  init() {
    $$('#strip-filter button').forEach((b) => { b.onclick = () => this.setFilter(b.dataset.v); });
    $$('#side-tabs button').forEach((b) => { b.onclick = () => this.setTab(b.dataset.v); });
    $('#prev').onclick = () => this.step(-1);
    $('#next').onclick = () => this.step(1);
    $('#play').onclick = $('#player').onclick = () => this.togglePlay(); // the picture itself too, as in any video player
    $('#scrub').oninput = (e) => {
      this.stop();
      const list = this.visible();
      if (list[+e.target.value]) { this.cur = this.frames.indexOf(list[+e.target.value]); this.draw(); this.scrollToCurrent(); }
    };
    $('#cancel').onclick = async () => {
      $('#cancel').disabled = true;
      try { await this.app.jobs.cancel(); } catch (e) { toast(e.message, { kind: 'error' }); }
    };
    $('#edit-run').onclick = () => this.run && this.app.editRun(this.run.config);
    $('#run-view').onchange = (e) => this.changeLook({ view: e.target.value });
    $$('#mode-seg button').forEach((b) => { b.onclick = () => this.setMode(b.dataset.v); });
    $('#cmp-range').oninput = () => this._split();
    $('#cmp-sel-a').onchange = $('#cmp-sel-b').onchange = () => this.drawCompare();
    $('#swap').onclick = () => {
      const a = $('#cmp-sel-a'), b = $('#cmp-sel-b');
      [a.value, b.value] = [b.value, a.value];
      this.drawCompare();
    };
    $('#strip').addEventListener('click', (e) => this._stripClick(e));

    $$('#formats .fmt').forEach((b) => { b.onclick = () => { this.settings.format = b.dataset.v; this._settingsChanged(); }; });
    $('#size').onchange = (e) => { this.settings.size = e.target.value; this._settingsChanged(); };
    $('#fps').oninput = (e) => { this.settings.fps = +e.target.value; this._settingsChanged(); };
    $('#xfade').onchange = (e) => { this.settings.crossfade = e.target.checked; this._settingsChanged(); };
    $('#steady').onchange = (e) => this.changeLook({ steady: e.target.checked });
    $('#hold').onchange = (e) => { this.settings.hold = e.target.checked; this._settingsChanged(); };
    $('#title-on').onchange = (e) => {
      $('#title-fields').hidden = !e.target.checked;
      this.updateSummary();
      if (!this.playing) this.draw({ title: e.target.checked });
    };
    for (const id of ['#title-text', '#title-sub']) $(id).oninput = () => { if (!this.playing && $('#title-on').checked) this.draw({ title: true }); };
    $('#export').onclick = () => (this.exporting ? this.cancelExport() : this.export(this.settings.format));
    $('#zip').onclick = () => this.export('zip');
    $('#ready-close').onclick = () => { this.ready = null; this._showReady(); };
    $('#exports').addEventListener('click', (e) => this._exportsClick(e));

    document.addEventListener('keydown', (e) => this._key(e));
    new ResizeObserver(() => requestAnimationFrame(() => this.layout())).observe($('#stage'));
    this.app.jobs.on((j) => this.onJob(j));
    this._syncSettings();
  }

  _loadSettings() {
    const d = { format: 'mp4', size: '1080', fps: 4, crossfade: true, hold: true };
    try {
      const saved = localStorage.getItem(EXPORT_KEY);
      if (saved) return { ...d, ...JSON.parse(saved) };
      return { ...d, ...JSON.parse(localStorage.getItem(OLD_EXPORT_KEY) || '{}'), crossfade: true };
    } catch { return d; }
  }

  _settingsChanged() {
    localStorage.setItem(EXPORT_KEY, JSON.stringify(this.settings));
    this._syncSettings();
  }

  _syncSettings() {
    const s = this.settings;
    $$('#formats .fmt').forEach((b) => b.setAttribute('aria-pressed', b.dataset.v === s.format));
    $('#size').value = s.size;
    $('#fps').value = s.fps;
    $('#fps').style.setProperty('--fill', `${((s.fps - 1) / 11) * 100}%`); // the slider runs from 1 to 12
    $('#fps-out').textContent = s.fps === 1 ? t('1 frame per second') : t('{n} frames per second', { n: s.fps });
    $('#xfade').checked = s.crossfade;
    $('#hold').checked = s.hold;
    let note = '';
    if (s.format === 'mp4' && typeof VideoEncoder === 'undefined') {
      note = this.app.config.features.ffmpeg
        ? t('This browser cannot make MP4 videos, so satlapse will use FFmpeg on your computer instead.')
        : t('This browser cannot make MP4 videos. Use a current Edge or Chrome, or pick WebP.');
    } else if (s.format === 'gif' && (s.size !== '720' || s.crossfade)) {
      note = s.size === '720' ? t('GIFs get very large. To make it smaller, turn off smooth transitions, or pick WebP.')
        : !s.crossfade ? t('GIFs get very large. To make it smaller, use HD, or pick WebP.')
          : t('GIFs get very large. To make it smaller, use HD and turn off smooth transitions, or pick WebP.');
    }
    $('#fmt-note').textContent = note;
    $('#fmt-note').hidden = !note;
    this.updateSummary();
  }

  // ------------------------------------------------------------ opening a run

  /** Route #studio or #studio/<id>. */
  async show(id) {
    const job = this.app.jobs.job;
    if (!id && job?.kind === 'run' && job.status === 'running') {
      if (job.run_id) return this._go(job.run_id);
      return this._showLive(job);
    }
    if (!id) {
      if (this.run) return this._go(this.run.id);
      const runs = await api.runs().catch(() => []);
      const last = runs.find((r) => r.status === 'done' && r.included);
      if (last) return this._go(last.id);
      return this._empty();
    }
    if (this.run?.id === id && (this.live || this.run.status === 'done')) { this.layout(); return; }
    await this.open(id);
  }

  _go(id) { history.replaceState(null, '', `#studio/${id}`); return this.show(id); }

  _empty() {
    this.run = null;
    $('#studio-empty').hidden = false;
    $('#studio-main').hidden = $('#studio-side').hidden = true;
  }

  async open(id) {
    let run;
    try {
      run = await api.run(id);
    } catch (e) {
      toast(e.message, { kind: 'error' });
      return this._empty();
    }
    const job = this.app.jobs.job;
    const live = job?.kind === 'run' && job.status === 'running' && job.run_id === id;
    this.setRun(run, live ? job.frames : null);
  }

  /** Before the run folder exists: only the progress card. */
  _showLive(job) {
    this.run = null;
    this.live = true;
    this.frames = [];
    this._reveal();
    $('#run-title').textContent = runTitle(job.title);
    $('#run-sub').textContent = t('Finding satellite passes…');
    this.renderStrip();
    this.renderProgress(job);
    this.draw();
  }

  setRun(run, liveFrames = null) {
    this.stop();
    this.run = run;
    this.live = !!liveFrames;
    this.frames = liveFrames ? [...liveFrames] : run.frames;
    this.pending = {};
    this.filter = 'all';
    $$('#strip-filter button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.v === 'all'));
    const first = this.frames.findIndex((f) => f.include);
    this.cur = this.live ? Math.max(0, this.frames.length - 1) : Math.max(0, first);
    this._reveal();
    $('#run-title').textContent = runTitle(run.title);
    $('#run-sub').textContent = this._subtitle(run);
    $('#title-text').value = runTitle(run.title);
    $('#title-sub').value = this._span(run.config);
    const job = this.app.jobs.job;
    const redrawing = job?.kind === 'render' && job.status === 'running' && job.run_id === run.id;
    this.renderProgress(this.live || redrawing ? job : null);
    this.showFailure();
    this._syncView();
    this.applyMode();
    this.renderStrip();
    this.renderDetails();
    this.renderExports();
    this.updateSummary();
    this.layout();
    requestAnimationFrame(() => this.scrollToCurrent());
  }

  _reveal() {
    $('#studio-empty').hidden = true;
    $('#studio-main').hidden = $('#studio-side').hidden = false;
  }

  _span(c) {
    const a = monthYear(c.start), b = monthYear(c.end);
    return a === b ? a : `${a} – ${b}`;
  }

  _subtitle(run) {
    const c = run.config, a = c.area;
    const season = c.months.length ? ` · ${t('{season} only', { season: seasonLabel(c.months) })}` : '';
    return `${run.source.name} · ${this._span(c)}${season} · ${t('{km} km wide', { km: fmtKm(a.width_km) })} · ${a.aspect}`;
  }

  showFailure() {
    const run = this.run, box = $('#failed');
    const bad = run && !this.live && run.status !== 'done' && !run.frames.length;
    box.hidden = !bad;
    if (!bad) return;
    const msg = run.status === 'cancelled' ? t('This run was cancelled before any frames were made.') : (tr(run.error) || t('This run failed.'));
    box.innerHTML = `${icon('warn')}<p>${esc(msg)}</p><button class="btn" type="button">${icon('map')}${t('Change settings and try again')}</button>`;
    $('button', box).onclick = () => this.app.editRun(run.config);
  }

  // ------------------------------------------------------------ views

  /** The "Show as" picker and the view explanation follow the run on screen. */
  _syncView() {
    const views = this.app.config.views, run = this.run;
    const sel = $('#run-view');
    sel.innerHTML = views.map((v) => `<option value="${v.key}">${esc(v.name)}</option>`).join('');
    sel.value = run.config.view;
    const busy = this.app.jobs.running;
    sel.disabled = this.live || run.status !== 'done' || busy;
    $('#view-pick').dataset.tip = this.live ? t('Choose another view once the timelapse is made')
      : busy ? t('Wait for the current job to finish') : t('See plants, water or buildings more clearly. Nothing is downloaded again');
    const steady = $('#steady');
    steady.checked = !!run.config.steady;
    steady.disabled = sel.disabled;
    steady.closest('.switch').dataset.tip = this.live ? t('You can change this once the timelapse is made')
      : busy ? t('Wait for the current job to finish')
        : t('Evens out brightness and colour from frame to frame, so the video does not flicker. Turn it off to see the pictures as the satellite took them');
    const v = views.find((x) => x.key === run.config.view) || views[0];
    $('#run-view-name').textContent = t('What you are looking at: {view}', { view: v.name });
    $('#run-view-text').innerHTML = v.explain; // trusted text from the app's own config
    $('#run-view-legend').hidden = !v.legend;
    if (v.legend) {
      $('#run-legend-bar').style.background = `linear-gradient(90deg,${v.legend.stops.join(',')})`;
      $('#run-legend-l').textContent = v.legend.left;
      $('#run-legend-r').textContent = v.legend.right;
    }
  }

  /** Draw the frames again in another `view`, or with `steady` light on or off. */
  async changeLook(look) {
    const run = this.run;
    if (!run) return;
    this.stop();
    await this.flushChoices(); // the run is read again afterwards, so save ticks made just now
    try {
      await this.app.jobs.startRender(run.id, look);
    } catch (e) {
      toast(e.message, { kind: 'error' });
      if (this.run === run) this._syncView();
    }
  }

  _onRender(j) {
    const name = this.app.config.views.find((v) => v.key === j.result?.view)?.name;
    const here = this.run?.id === j.run_id;
    if (j.status === 'running') {
      if (here) { this.renderProgress(j); $('#run-view').disabled = $('#steady').disabled = true; }
      return;
    }
    this.app.history?.refresh();
    this.app.estimate?.updateMake();
    if (j.status === 'done') {
      toast(j.result.changed === 'view' ? t('Showing as {view}. Exports from now on use this view.', { view: name })
        : j.result.steady ? t('Light evened out. Exports from now on use it.') : t('Showing the pictures as the satellite took them.'));
      if (here) this._reopen(j.run_id);
    } else {
      toast(j.status === 'cancelled' ? t('Cancelled. The frames are as they were.') : (tr(j.error) || t('The frames could not be redrawn.')),
        { kind: j.status === 'cancelled' ? 'info' : 'error' });
      if (here) { this.renderProgress(null); this._syncView(); }
    }
  }

  /** Read the run again but stay on the frame on screen. */
  async _reopen(id) {
    const at = this.frames[this.cur]?.id;
    await this.flushChoices();
    await this.open(id);
    const i = this.frames.findIndex((f) => f.id === at);
    if (this.run?.id !== id || i < 0) return;
    this.cur = i;
    this.draw();
    this.scrollToCurrent();
  }

  // ------------------------------------------------------------ before/after compare

  setMode(mode) {
    if (mode === 'compare' && !this._canCompare()) return;
    this.mode = mode;
    this.applyMode();
  }

  _canCompare() { return !this.live && this.frames.filter((f) => f.include).length >= 2; }

  applyMode() {
    if (this.mode === 'compare' && !this._canCompare()) this.mode = 'play';
    const cmp = this.mode === 'compare';
    $$('#mode-seg button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.v === this.mode));
    const btn = $('#mode-seg button[data-v=compare]');
    btn.disabled = !this._canCompare();
    btn.dataset.tip = btn.disabled ? t('Needs two frames in the video') : t('Slide between two dates');
    $('#cmp').hidden = !cmp;
    $('#player').hidden = cmp;
    $('#controls').hidden = cmp || !this.frames.length;
    $('#cmp-pickers').hidden = !cmp;
    if (cmp) {
      this.stop();
      $('#veil').hidden = true;
      $('#sharper').href = waybackUrl(this.run.config.area);
      const inc = this.frames.filter((f) => f.include);
      const opts = inc.map((f) => `<option value="${esc(f.id)}">${esc(longDate(f))}</option>`).join('');
      const a = $('#cmp-sel-a'), b = $('#cmp-sel-b');
      const keepA = a.value, keepB = b.value;
      a.innerHTML = b.innerHTML = opts;
      const has = (id) => inc.some((f) => f.id === id);
      a.value = has(keepA) ? keepA : inc[0].id;
      b.value = has(keepB) && keepB !== a.value ? keepB : inc[inc.length - 1].id;
    }
    this.draw();
  }

  drawCompare() {
    if (this.mode !== 'compare' || !this.run) return;
    const byId = (id) => this.frames.find((f) => f.id === id);
    const when = $('#frame-box').clientWidth < 400 ? shortDate : longDate;
    for (const [side, f, word] of [['a', byId($('#cmp-sel-a').value), t('Before')], ['b', byId($('#cmp-sel-b').value), t('After')]]) {
      const c = $(`#cmp-${side}`), ctx = c.getContext('2d');
      ctx.fillStyle = '#000';
      ctx.fillRect(0, 0, c.width, c.height);
      if (f) {
        const img = this.image(f);
        if (img.complete && img.naturalWidth) ctx.drawImage(img, 0, 0, c.width, c.height);
      }
      $(`#cmp-tag-${side}`).textContent = f ? `${word} · ${when(f)}` : '';
    }
    // frames in a view with a colour scale carry its legend top-right: keep the After tag below it
    const legend = this.app.config.views.find((v) => v.key === this.run.config.view)?.legend;
    $('#cmp-tag-b').classList.toggle('below-legend', !!legend);
    this._split();
  }

  _split() { $('#frame-box').style.setProperty('--split', `${$('#cmp-range').value}%`); }

  // ------------------------------------------------------------ live progress

  onJob(j) {
    if (j.kind !== 'render' && this.run) this._syncView(); // "Show as" waits for other jobs
    if (j.kind === 'export') return this._exportProgress(j);
    if (j.kind === 'render') return this._onRender(j);
    const page = this.app.page === 'studio';
    if (j.status === 'running') {
      if (j.run_id && !this.run && this.live && page) {
        // the run folder now exists: switch to its address and details
        history.replaceState(null, '', `#studio/${j.run_id}`);
        this.open(j.run_id);
        return;
      }
      if (this.live && (!this.run || this.run.id === j.run_id)) {
        this.renderProgress(j);
        if (j.newFrames?.length && this.run) this._addFrames(j.newFrames);
      }
      return;
    }
    // finished
    const mine = this.live && (!this.run || this.run.id === j.run_id);
    this.app.history?.refresh();
    this.app.estimate?.updateMake();
    if (j.status === 'done') {
      const kept = j.result?.stats?.kept ?? 0;
      const ready = { monthly: t('Timelapse ready: {n} clear months. Check them, then export.', { n: kept }), yearly: t('Timelapse ready: {n} clear years. Check them, then export.', { n: kept }) }[j.result?.mode]
        || t('Timelapse ready: {n} clear frames. Check them, then export.', { n: kept });
      toast(ready, mine || page ? {} : { action: { label: t('Open'), onClick: () => { location.hash = `#studio/${j.run_id}`; } } });
      if (mine) { this.live = false; this.open(j.run_id); }
    } else if (j.status === 'cancelled') {
      toast(t('Cancelled. Imagery downloaded so far is kept, so trying again is quicker.'), { kind: 'info' });
      if (mine) { this.live = false; if (j.run_id) this.open(j.run_id); else location.hash = '#create'; }
    } else {
      toast(tr(j.error) || t('The timelapse could not be made.'), { kind: 'error' });
      if (mine) {
        this.live = false;
        if (j.run_id) this.open(j.run_id);
        else { this.renderProgress(null); this._failedNoRun(j); }
      }
    }
  }

  _failedNoRun(j) {
    const box = $('#failed');
    box.hidden = false;
    box.innerHTML = `${icon('warn')}<p>${esc(tr(j.error) || t('The timelapse could not be made.'))}</p><a class="btn" href="#create">${icon('map')}${t('Back to the map')}</a>`;
  }

  renderProgress(j) {
    const card = $('#progress');
    card.hidden = !j || j.status !== 'running';
    $('#controls').hidden = !this.frames.length || this.mode === 'compare';
    if (card.hidden) return;
    if (j.kind === 'render') {
      const name = j.title.match(/\(([^)]+)\)$/)?.[1] || ''; // the job's title ends with what changes
      const doing = j.stage === 'light' ? t('Comparing the light of the frames') : t('Redrawing frames from the downloaded imagery');
      $('#stages').innerHTML = `<li class="active"><span class="s-ico"></span><span>${doing}</span><span>${j.total ? `${fmtInt(j.done)} / ${fmtInt(j.total)}` : ''}</span></li>`;
      $('#prog-bar').style.width = `${j.percent}%`;
      $('#prog-title').textContent = { 'steady light on': t('Evening out the light'), 'steady light off': t('Bringing back the original light') }[name] || t('Showing as {view}', { view: tr(name) });
      return;
    }
    if (this._prog?.job !== j.id) this._prog = { job: j.id, passes: 0, downloaded: false };
    const p = this._prog;
    if (j.stage === 'find' && j.total) p.passes = j.total;
    if (j.stage === 'download') p.downloaded = true;
    const at = STAGES.findIndex(([k]) => k === j.stage);
    const passes = p.passes || this.run?.stats?.passes;
    const counts = {
      find: passes ? t('{n} found', { n: passes }) : '',
      download: j.stage === 'download' ? `${fmtInt(j.done)} / ${fmtInt(j.total)}` : at > 1 ? (p.downloaded ? t('done') : t('already downloaded')) : '',
      check: j.stage === 'check' ? `${fmtInt(j.done)} / ${fmtInt(j.total)}` : at > 2 ? tr(j.message) : '', // "41 clear"
      frames: j.stage === 'frames' ? `${fmtInt(j.done)} / ${fmtInt(j.total)}` : '',
    };
    const blends = (this.run?.config?.mode || 'dates') !== 'dates';
    $('#stages').innerHTML = STAGES.map(([k, label], i) => {
      if (k === 'check' && blends) label = t('Blending passes and checking clouds');
      if (k === 'frames' && this.run?.config?.steady) label = t('Evening out the light and making frames');
      const cls = i < at ? 'done' : i === at ? 'active' : '';
      return `<li class="${cls}"><span class="s-ico"></span><span>${label}</span><span>${i <= at ? esc(counts[k] || '') : ''}</span></li>`;
    }).join('');
    $('#prog-bar').style.width = `${j.percent}%`;
    $('#prog-title').textContent = j.message === 'Cancelling…' ? t('Cancelling…') : t('Making your timelapse');
  }

  _addFrames(list) {
    const follow = !this.playing && this.cur >= this.frames.length - 1;
    this.frames.push(...list);
    if (follow) this.cur = this.frames.length - 1;
    $('#controls').hidden = false;
    this.renderStrip();
    this.updateSummary();
    this.draw();
    if (follow) this.scrollToCurrent();
  }

  // ------------------------------------------------------------ player

  // The look is part of the address, so pictures drawn again are not taken from the browser cache.
  url(f, kind = 'image') {
    const c = this.run.config;
    return `/files/runs/${this.run.id}/${f[kind]}?v=${c.view}${c.steady ? '-steady' : ''}`;
  }

  /** A frame's picture, or its "stamp": the corner with the date, for fades (see render.stamp). */
  image(f, kind = 'image') {
    const url = this.url(f, kind);
    let img = this.images.get(url);
    if (!img) {
      img = new Image();
      img.decoding = 'async';
      img.src = url;
      img.onload = () => {
        if (kind !== 'image') return;
        if (this.mode === 'compare') this.drawCompare();
        else if (this.frames[this.cur] === f && !this.playing) this.draw();
      };
      this.images.set(url, img);
    }
    return img;
  }

  ratio() {
    const g = this.run?.grid;
    if (g) return g.width / g.height;
    const [a, b] = ASPECT[this.app.create.state.area.aspect] || [16, 9];
    return a / b;
  }

  layout() {
    if (this.app.page !== 'studio' || $('#studio-main').hidden) return;
    const stage = $('#stage'), box = $('#frame-box');
    const ar = this.ratio();
    const sw = stage.clientWidth;
    // On a phone the page scrolls, so the frame sets the height: up to just over half the screen.
    const sh = window.innerWidth <= 900 ? Math.max(240, window.innerHeight * 0.55) : Math.max(200, stage.clientHeight);
    let w = sw, h = w / ar;
    if (h > sh) { h = sh; w = h * ar; }
    box.style.width = `${Math.floor(w)}px`;
    box.style.height = `${Math.floor(h)}px`;
    const dpr = window.devicePixelRatio || 1;
    for (const c of [$('#player'), $('#cmp-a'), $('#cmp-b')]) {
      c.width = Math.max(1, Math.round(w * dpr));
      c.height = Math.max(1, Math.round(h * dpr));
    }
    this.draw();
  }

  visible() {
    if (this.filter === 'in') return this.frames.filter((f) => f.include);
    if (this.filter === 'out') return this.frames.filter((f) => !f.include);
    return this.frames;
  }

  /** Draw the current frame, a crossfade into `fade.to`, or the title card. */
  draw({ fade = null, title = false } = {}) {
    if (this.mode === 'compare') return this.drawCompare();
    const c = $('#player'), ctx = c.getContext('2d');
    ctx.fillStyle = '#000';
    ctx.fillRect(0, 0, c.width, c.height);
    const f = this.frames[this.cur];
    if (title) {
      this.drawTitle(ctx, c.width, c.height);
    } else if (f && this.run) {
      const img = this.image(f);
      if (img.complete && img.naturalWidth) ctx.drawImage(img, 0, 0, c.width, c.height);
      if (fade) {
        const next = this.image(fade.to);
        if (next.complete && next.naturalWidth) {
          ctx.globalAlpha = fade.a;
          ctx.drawImage(next, 0, 0, c.width, c.height);
          ctx.globalAlpha = 1;
          this._fadeDate(ctx, f, fade.to, fade.a, next);
        }
      }
    }
    $('#veil').hidden = title || this.playing || !f || f.include || this.live;
    this.updateReadout();
    this.markCurrent();
  }

  /** During a fade: the corner with the date, mixed without the dates, then the date of the nearer frame on top. */
  _fadeDate(ctx, from, to, a, picture) {
    if (!from.stamp || !to.stamp) return; // made before dates were saved on their own
    const strips = [from, to].map((f) => this.image(f, 'stamp'));
    if (!strips.every((s) => s.complete && s.naturalWidth)) return;
    const { width, height } = ctx.canvas;
    const part = (s, side) => {
      const w = s.naturalWidth / 2, h = s.naturalHeight, k = height / picture.naturalHeight;
      ctx.drawImage(s, side * w, 0, w, h, 0, height - h * k, (w * width) / picture.naturalWidth, h * k);
    };
    part(strips[0], 0);
    ctx.globalAlpha = a;
    part(strips[1], 0);
    ctx.globalAlpha = 1;
    part(strips[a < 0.5 ? 0 : 1], 1);
  }

  /** A preview of the title card. The exported one is drawn by the server in the same layout. */
  drawTitle(ctx, w, h) {
    const first = this.frames.find((f) => f.include);
    if (first) {
      const img = this.image(first);
      if (img.complete && img.naturalWidth) {
        ctx.filter = `blur(${Math.max(4, Math.sqrt(w * h) / 90)}px)`;
        ctx.drawImage(img, 0, 0, w, h);
        ctx.filter = 'none';
      }
      ctx.fillStyle = 'rgba(8, 10, 14, .6)';
      ctx.fillRect(0, 0, w, h);
    }
    const s = Math.sqrt(w * h);
    const title = $('#title-text').value.trim(), sub = $('#title-sub').value.trim();
    const fit = (text, size, weight) => {
      let px = size;
      do { ctx.font = `${weight} ${px}px "Segoe UI", system-ui, sans-serif`; px *= 0.92; } while (px > 10 && ctx.measureText(text).width > w * 0.88);
    };
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    const gap = title && sub ? s / 40 : 0;
    const th = title ? s / 13 : 0, sh = sub ? s / 30 : 0;
    let y = (h - th - gap - sh) / 2;
    if (title) { fit(title, s / 13, 400); ctx.fillStyle = '#fff'; ctx.fillText(title, w / 2, y + th / 2); y += th + gap; }
    if (sub) { fit(sub, s / 30, 400); ctx.fillStyle = '#c8d0dc'; ctx.fillText(sub, w / 2, y + sh / 2); }
    const credit = first && this.run?.credits?.[first.date.slice(0, 4)];
    if (credit) {
      const m = Math.max(8, s / 60);
      let px = Math.max(10, s / 52);
      do { ctx.font = `${px}px system-ui, sans-serif`; px *= 0.94; } while (px > 5 && ctx.measureText(credit).width > w - 2 * m);
      ctx.textAlign = 'right';
      ctx.textBaseline = 'bottom';
      ctx.fillStyle = '#fff';
      ctx.fillText(credit, w - m, h - m);
    }
  }

  updateReadout() {
    const list = this.visible();
    const f = this.frames[this.cur];
    const pos = list.indexOf(f);
    const scrub = $('#scrub');
    scrub.max = Math.max(0, list.length - 1);
    scrub.value = Math.max(0, pos);
    scrub.style.setProperty('--fill', `${list.length > 1 ? (Math.max(0, pos) / (list.length - 1)) * 100 : 0}%`);
    $('#readout').innerHTML = list.length && f ? `<b>${pos + 1}</b> / ${list.length}<span class="rd-date"> · ${esc(longDate(f))}</span>` : (this.live ? t('Frames appear here as they are made') : t('No frames'));
    const label = this.playing ? t('Pause') : t('Play'), play = $('#play');
    // Only on a change: this runs on every screen refresh, and replacing the icon between
    // press and release would swallow the click.
    if (play.getAttribute('aria-label') !== label) {
      play.setAttribute('aria-label', label);
      play.dataset.tip = this.playing ? t('Pause (Space)') : t('Play (Space)');
      play.innerHTML = icon(this.playing ? 'pause' : 'play', 'fill');
    }
  }

  step(dir) {
    if (this.mode === 'compare') this.setMode('play');
    this.stop();
    const list = this.visible();
    if (!list.length) return;
    let pos = list.indexOf(this.frames[this.cur]);
    pos = clamp((pos < 0 ? 0 : pos) + dir, 0, list.length - 1);
    this.cur = this.frames.indexOf(list[pos]);
    this.draw();
    this.scrollToCurrent();
  }

  /** Play the frames in the video, timed as the export will be. */
  play() {
    const seq = this.frames.filter((f) => f.include);
    if (!seq.length || !this.run) return;
    if (this.filter === 'out') this.setFilter('all'); // the frames that play are not in that list
    seq.forEach((f) => { this.image(f); if (f.stamp) this.image(f, 'stamp'); });
    this.playing = true;
    let idx = Math.max(0, seq.indexOf(this.frames[this.cur]));
    const withTitle = $('#title-on').checked;
    let onTitle = withTitle && idx === 0;
    let t0 = performance.now();
    const tick = (ts) => {
      if (!this.playing) return;
      const dur = 1000 / this.settings.fps;
      const last = idx === seq.length - 1;
      const el = ts - t0;
      if (onTitle) {
        this.draw({ title: true });
        if (el >= TITLE_MS) { onTitle = false; t0 = ts; }
      } else {
        this.cur = this.frames.indexOf(seq[idx]);
        const start = Math.max(0, dur - FADE_MS);
        if (this.settings.crossfade && !last && el > start) this.draw({ fade: { to: seq[idx + 1], a: clamp((el - start) / (dur - start), 0, 1) } });
        else this.draw();
        if (el >= dur + (last && this.settings.hold ? HOLD_MS : 0)) {
          idx = (idx + 1) % seq.length;
          if (idx === 0 && withTitle) onTitle = true;
          t0 = ts;
          this.scrollToCurrent();
        }
      }
      this.raf = requestAnimationFrame(tick);
    };
    this.raf = requestAnimationFrame(tick);
  }

  stop() {
    if (!this.playing) return;
    this.playing = false;
    cancelAnimationFrame(this.raf);
    this.draw();
  }

  togglePlay() {
    if (this.mode === 'compare') this.setMode('play');
    if (this.playing) this.stop(); else this.play();
  }

  _key(e) {
    if (this.app.page !== 'studio' || !this.run || e.target.closest('input, select, textarea, [contenteditable]') || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === ' ' && !e.target.closest('button')) { e.preventDefault(); this.togglePlay(); }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); this.step(-1); }
    else if (e.key === 'ArrowRight') { e.preventDefault(); this.step(1); }
    else if (e.key.toLowerCase() === 'x' && this.frames[this.cur]) this.toggle(this.frames[this.cur]);
  }

  // ------------------------------------------------------------ filmstrip and review

  setFilter(v) {
    this.filter = v;
    $$('#strip-filter button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.v === v));
    this._settle();
    this.renderStrip();
    this.draw();
    this.scrollToCurrent();
  }

  /** If the list no longer holds the frame on screen, move to the nearest one it does hold. */
  _settle() {
    const list = this.visible(), f = this.frames[this.cur];
    if (!list.length || list.includes(f)) return;
    const next = list.find((x) => this.frames.indexOf(x) > this.cur) || list[list.length - 1];
    this.cur = this.frames.indexOf(next);
  }

  why(f) {
    if (f.include) return f.keep ? '' : WHY_SHORT.you;
    return f.keep ? WHY_SHORT.you : WHY_SHORT[f.why] || '';
  }

  renderStrip() {
    const strip = $('#strip');
    const list = this.visible();
    const ar = this.ratio();
    strip.style.setProperty('--ar', `${ar}`);
    const w = Math.round(clamp(64 * ar, 70, 112));
    strip.classList.toggle('narrow', w < 100);
    if (!list.length) {
      const why = this.live ? t('Frames appear here as they are made.')
        : !this.frames.length ? t('No frames were made.')
          : this.filter === 'out' ? t('No frames are left out.') : t('No frames are in the video. Pick “All” and tick the frames you want.');
      strip.innerHTML = `<p class="hint" style="padding:16px 4px">${why}</p>`;
    } else {
      strip.innerHTML = list.map((f) => {
        const i = this.frames.indexOf(f);
        const reason = tr(f.reason);
        const label = `${longDate(f)}: ${f.include ? t('in the video') : t('left out')}. ${reason}`;
        const tick = { date: shortDate(f), reason };
        return `<div class="thumb${f.include ? '' : ' out'}" data-i="${i}" style="width:${w}px">
          <button class="thumb-hit" type="button" aria-label="${esc(label)}" data-tip="${esc(reason)}"><img src="${this.url(f, 'thumb')}" alt="" loading="lazy" decoding="async"><span class="t-label"><span>${esc(shortDate(f))}</span><em>${esc(this.why(f))}</em></span></button>
          <button class="inc" type="button" ${this.live ? 'hidden' : ''} aria-pressed="${f.include}" aria-label="${esc(f.include ? t('Leave out {date}', tick) : t('Put back {date}', tick))}" data-tip="${esc(f.include ? t('In the video. Click to leave it out') : t('Left out: {reason}. Click to put it back', tick))}">${icon(f.include ? 'check' : 'x', 'sm')}</button>
        </div>`;
      }).join('');
    }
    this.updateCounts();
    this.markCurrent();
  }

  _stripClick(e) {
    const el = e.target.closest('.thumb');
    if (!el) return;
    const f = this.frames[+el.dataset.i];
    if (e.target.closest('.inc')) return this.toggle(f);
    this.stop();
    this.cur = +el.dataset.i;
    if (this.mode === 'compare') this.setMode('play');
    else this.draw();
  }

  toggle(f) {
    if (this.live || !this.run) return;
    f.include = !f.include;
    this.pending[f.id] = f.include;
    this.saveChoices();
    const shown = f === this.frames[this.cur];
    if (!this.playing) this._settle();
    const scroll = $('#strip').scrollLeft;
    this.renderStrip();
    $('#strip').scrollLeft = scroll;
    this.renderDetails();
    this.updateSummary();
    if (shown) this.draw();
  }

  saveChoices = debounce(() => this.flushChoices(), 500);

  async flushChoices() {
    const include = this.pending;
    if (!this.run || !Object.keys(include).length) return;
    this.pending = {};
    const id = this.run.id;
    try {
      await api.chooseFrames(id, include);
    } catch (e) {
      if (this.run?.id === id) this.pending = { ...include, ...this.pending }; // sent again with the next change
      toast(t('Your frame choices were not saved: {error}', { error: e.message }), { kind: 'error' });
    }
  }

  updateCounts() {
    if (this.run && !this._canCompare() && this.mode === 'compare') this.setMode('play');
    $('#mode-seg button[data-v=compare]').disabled = !this._canCompare();
    const n = this.frames.filter((f) => f.include).length;
    $('#n-all').textContent = fmtInt(this.frames.length);
    $('#n-in').textContent = fmtInt(n);
    $('#n-out').textContent = fmtInt(this.frames.length - n);
  }

  markCurrent() {
    $$('#strip .thumb.current').forEach((el) => el.classList.remove('current'));
    $(`#strip .thumb[data-i="${this.cur}"]`)?.classList.add('current');
  }

  scrollToCurrent() {
    const el = $(`#strip .thumb[data-i="${this.cur}"]`);
    if (!el) return;
    const strip = $('#strip');
    const l = el.offsetLeft - strip.offsetLeft, r = l + el.offsetWidth;
    if (l < strip.scrollLeft || r > strip.scrollLeft + strip.clientWidth) {
      strip.scrollTo({ left: l - strip.clientWidth / 2 + el.offsetWidth / 2, behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    }
  }

  // ------------------------------------------------------------ details

  setTab(v) {
    $$('#side-tabs button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.v === v));
    $('#tab-export').hidden = v !== 'export';
    $('#tab-details').hidden = v !== 'details';
  }

  renderDetails() {
    const run = this.run;
    if (!run) return;
    const c = run.config, a = c.area, g = run.grid, st = run.stats || {};
    const [ra, rb] = ASPECT[a.aspect];
    const inc = this.frames.filter((f) => f.include).length;
    const mode = this.app.config.modes.find((m) => m.key === c.mode)?.name || c.mode;
    const rows = [
      [t('Satellite'), t('{name}, {res} m pixels', { name: run.source.name, res: run.source.resolution_m })],
      [t('Area'), `${fmtKm(a.width_km)} × ${fmtKm((a.width_km * rb) / ra)} km (${a.aspect})`],
      [t('Image size'), `${fmtInt(g.width)} × ${fmtInt(g.height)} px`],
      [t('Time span'), t('{start} to {end}', { start: c.start, end: c.end })],
      [t('Season'), seasonLabel(c.months)],
      [t('Frames'), mode],
      [t('Passes found'), st.passes != null ? fmtInt(st.passes) : '–'],
      [t('In the video'), t('{some} of {all}', { some: inc, all: this.frames.length })],
    ];
    if (st.seconds != null) rows.push([t('Made in'), t('{s} s ({new} downloaded, {old} already here)', { s: Math.round(st.seconds), new: st.downloaded, old: st.cached })]);
    const failed = Object.keys(st.failed || {}).length;
    if (failed) rows.push([t('Could not download'), failed === 1 ? t('1 pass') : t('{n} passes', { n: failed })]);
    $('#run-kv').innerHTML = rows.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join('');

    const out = this.frames.filter((f) => !f.include);
    const counts = {};
    for (const f of out) { const k = f.keep ? 'you' : f.why || 'cloud'; counts[k] = (counts[k] || 0) + 1; }
    const added = this.frames.filter((f) => f.include && !f.keep).length;
    const groups = Object.entries(WHY).filter(([k]) => counts[k]).map(([k, label]) => [label, counts[k]]);
    if (added) groups.push([t('Put back by you'), added]);
    const max = Math.max(1, ...groups.map(([, n]) => n));
    $('#reasons').innerHTML = groups.length
      ? groups.map(([k, n]) => `<div class="reason"><span>${esc(k)}</span><span class="n">${n}</span><div class="bar"><i style="width:${(n / max) * 100}%"></i></div></div>`).join('')
      : `<p class="hint">${t('Every frame is in the video.')}</p>`;
  }

  // ------------------------------------------------------------ export

  frameSize() {
    const g = this.run?.grid;
    if (!g) return [0, 0];
    const f = scaleFactor(g.width, g.height);
    return [g.width * f, g.height * f];
  }

  /** Same sizes as compose.output_size on the server. */
  outputSize(size = this.settings.size) {
    if (size === 'orig') { const [w, h] = this.frameSize(); return [Math.floor(w / 2) * 2, Math.floor(h / 2) * 2]; }
    const [a, b] = ASPECT[this.run?.config.area.aspect || '16:9'];
    const short = size === '1080' ? 1080 : 720;
    return a >= b ? [Math.round((short * a) / b / 2) * 2, short] : [short, Math.round((short * b) / a / 2) * 2];
  }

  updateSummary() {
    const run = this.run;
    const n = this.frames.filter((f) => f.include).length;
    const busy = this.live || !run || run.status !== 'done';
    const [w, h] = run ? this.outputSize() : [0, 0];
    const secs = n / this.settings.fps + ($('#title-on').checked ? TITLE_MS / 1000 : 0) + (this.settings.hold && n ? HOLD_MS / 1000 : 0);
    $('#export-summary').textContent = this.live ? t('Waiting for frames…') : run ? `${n === 1 ? t('1 frame') : t('{n} frames', { n })} · ${w} × ${h}` : '';
    $('#export-len').textContent = busy ? '' : `${fmtDec(secs)} s`;
    if (!this.exporting) {
      $('#export-label').textContent = t('Export {format}', { format: FORMAT_NAMES[this.settings.format] });
      $('#export').disabled = !n || busy || this.app.jobs.running;
      $('#export-tip').dataset.tip = this.app.jobs.running ? t('Wait for the current job to finish')
        : !n ? t('No frames are in the video. Tick at least one') : t('Make the file. You can then download it');
      $('#zip').disabled = !n || busy || this.app.jobs.running;
    }
    const sizes = { 1080: 'Full HD', 720: 'HD', orig: t('Original pixels') };
    if (run) $$('#size option').forEach((o) => { const [ow, oh] = this.outputSize(o.value); o.textContent = `${sizes[o.value]} (${ow} × ${oh})`; });
  }

  exportConfig(format) {
    const s = this.settings;
    const titled = $('#title-on').checked;
    return {
      format, size: s.size, fps: s.fps, crossfade: s.crossfade, hold: s.hold,
      title_card: titled && format !== 'zip', title: $('#title-text').value, subtitle: $('#title-sub').value, encoder: 'browser',
    };
  }

  async export(format) {
    const run = this.run;
    if (!run || this.exporting) return;
    this.stop();
    await this.flushChoices();
    const cfg = this.exportConfig(format);
    let encode = null;
    if (format === 'mp4') {
      const [w, h] = this.outputSize();
      const mod = await import('./export.js').catch(() => null);
      if (mod && await mod.canMakeMp4(w, h)) encode = mod.encodeMp4;
      else if (this.app.config.features.ffmpeg) cfg.encoder = 'ffmpeg';
      else return toast(t('This browser cannot make MP4 videos. Use a current Edge or Chrome, or export WebP.'), { kind: 'error' });
    }
    this.exporting = { format, run: run.id, cancelled: false, encode };
    this.ready = null;
    this._showReady();
    this._exportUi(true, format === 'zip' ? t('Packing frames…') : t('Preparing pictures…'), 0);
    try {
      await this.app.jobs.startExport(run.id, cfg);
    } catch (e) {
      this.exporting = null;
      this._exportUi(false);
      toast(e.message, { kind: 'error' });
    }
  }

  async _exportProgress(j) {
    const ex = this.exporting;
    if (!ex) { this.updateSummary(); return; } // another tab's export
    const share = ex.encode ? 0.4 : 1;
    if (j.status === 'running') {
      const what = j.stage === 'encode' ? t('Encoding MP4 with FFmpeg…') : ex.format === 'zip' ? t('Packing frames…') : t('Preparing pictures ({done} / {total})…', { done: j.done, total: j.total });
      this._exportUi(true, what, j.percent * share);
      return;
    }
    if (j.status !== 'done') {
      this.exporting = null;
      this._exportUi(false);
      if (j.status === 'failed') toast(tr(j.error) || t('The export failed.'), { kind: 'error' });
      else toast(t('Export cancelled.'), { kind: 'info' });
      return;
    }
    let name = j.result.name;
    try {
      if (ex.encode) {
        const blob = await ex.encode(j.result, (done, total) => this._exportUi(true, t('Encoding MP4 in your browser ({done} / {total})…', { done, total }), 40 + 55 * (done / total)), () => ex.cancelled);
        if (!blob) throw Object.assign(new Error('Cancelled'), { cancelled: true });
        this._exportUi(true, t('Saving…'), 97);
        await api.uploadExport(ex.run, name, blob);
      }
      this.exporting = null;
      this.ready = { run: ex.run, name };
      this._exportUi(false);
      const here = this.run?.id === ex.run;
      if (here) await this.refreshExports();
      if (here && this.app.page === 'studio') {
        if (document.activeElement === $('#export')) $('#ready-dl').focus({ preventScroll: true }); // Enter downloads, and screen readers say it is ready
        $('#ready').scrollIntoView({ block: 'nearest' });
      } else toast(this._readyTitle(name), { action: { label: t('Open'), onClick: () => { location.hash = `#studio/${ex.run}`; } } });
    } catch (e) {
      this.exporting = null;
      this._exportUi(false);
      api.dropPictures(ex.run).catch(() => {}); // the pictures it was made from
      if (e.cancelled) toast(t('Export cancelled.'), { kind: 'info' });
      else toast(t('The MP4 could not be made: {error}', { error: e.message }), { kind: 'error' });
    }
  }

  async cancelExport() {
    if (!this.exporting) return;
    this.exporting.cancelled = true;
    if (this.app.jobs.running) await this.app.jobs.cancel().catch(() => {});
  }

  _exportUi(on, text = '', percent = 0) {
    $('#export-bar').hidden = !on;
    $('#export-status').hidden = !on;
    $('#export-status').textContent = text;
    $('i', $('#export-bar')).style.width = `${percent}%`;
    if (on) $('#export-tip').dataset.tip = t('Stop this export');
    $('#export-label').textContent = on ? t('Cancel export') : t('Export {format}', { format: FORMAT_NAMES[this.settings.format] });
    $('#zip').disabled = on;
    if (on) $('#export').disabled = false;
    else this.updateSummary();
    this._showReady();
  }

  _readyTitle(name) { return name.endsWith('.zip') ? t('Your frames are ready') : t('Your {format} is ready', { format: FORMAT_NAMES[name.split('.').pop()] }); }

  /** The finished file with a big Download button. It stays until it is closed or a new export starts. */
  _showReady() {
    const x = this.ready?.run === this.run?.id && this.run?.exports?.find((e) => e.name === this.ready.name);
    $('#ready').hidden = !x;
    $('#export').classList.toggle('btn-primary', !x && !this.exporting); // one main button at a time
    if (!x) return;
    $('#ready-title').textContent = this._readyTitle(x.name);
    $('#ready-name').textContent = x.name;
    $('#ready-name').dataset.tip = x.name;
    $('#ready-dl').href = `${x.url}?download=1`;
    $('#ready-size').textContent = fmtBytes(x.bytes);
  }

  async refreshExports() {
    try {
      const r = await api.run(this.run.id);
      this.run.exports = r.exports;
    } catch { /* keep the old list */ }
    this.renderExports();
  }

  renderExports() {
    const list = this.run?.exports || [];
    $('#exports-head').hidden = !list.length;
    this._showReady();
    $('#exports').innerHTML = list.map((x) => {
      const kind = x.name.split('.').pop();
      return `<li>${icon(kind === 'zip' ? 'archive' : 'film', 'sm')}<span class="x-name" data-tip="${esc(x.name)}">${esc(x.name)}</span><span class="x-size">${FORMAT_NAMES[kind] || kind} · ${fmtBytes(x.bytes)}</span>
        <a class="icon-btn" href="${x.url}?download=1" aria-label="${esc(t('Download {name}', { name: x.name }))}" data-tip="${t('Download')}">${icon('download', 'sm')}</a>
        <button class="icon-btn" type="button" data-del="${esc(x.name)}" aria-label="${esc(t('Delete {name}', { name: x.name }))}" data-tip="${t('Delete this file')}">${icon('trash', 'sm')}</button></li>`;
    }).join('');
  }

  async _exportsClick(e) {
    const b = e.target.closest('[data-del]');
    if (!b || !this.run) return;
    const name = b.dataset.del;
    if (!confirm(t('Delete {name}? This cannot be undone.', { name }))) return;
    try {
      await api.deleteExport(this.run.id, name);
      await this.refreshExports();
    } catch (err) {
      toast(err.message, { kind: 'error' });
    }
  }
}
