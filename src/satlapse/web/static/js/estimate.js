// The preview: what a run would give, asked of the server whenever a setting changes.

import { api } from './api.js';
import { t, tr } from './i18n.js';
import { $, esc, icon, fmtDec, fmtInt, monthYear } from './ui.js';

const DELAY = 600; // ms after the last change

const fmtSize = (mb) => (mb === 0 ? t('None') : mb < 1 ? '<1 MB' : mb < 1000 ? `${Math.round(mb)} MB` : `${fmtDec(mb / 1000)} GB`);
const fmtTime = (s) => (s < 60 ? '<1 min' : s < 3600 ? `${Math.round(s / 60)} min` : `${fmtDec(s / 3600)} h`);

export class Estimate {
  constructor(app) {
    this.app = app;
    this.seq = 0;
    this.lastKey = '';
    this.result = null;
  }

  payload() {
    const s = this.app.create.state;
    return { name: s.name.trim(), area: s.area, source: s.source, start: s.start, end: s.end, months: s.months, mode: s.mode, view: s.view, strict: s.strict };
  }

  /** Call after any change. Repeats of the same settings are ignored. */
  schedule() {
    const p = this.payload();
    const key = JSON.stringify({ ...p, name: '' });
    if (key === this.lastKey) return;
    this.lastKey = key;
    clearTimeout(this.timer);
    this.seq++;
    const errors = this.app.create.validate();
    if (errors.length) {
      this.render(null, errors);
      return;
    }
    this.status(t('Checking passes…'), true);
    this.timer = setTimeout(() => this.fetch(p), DELAY);
  }

  /** Ask again even if the settings are the same (e.g. after a run downloaded more passes). */
  refresh() {
    this.lastKey = '';
    this.schedule();
  }

  async fetch(p) {
    const n = ++this.seq;
    try {
      const r = await api.estimate(p);
      if (n === this.seq) this.render(r, []);
    } catch (e) {
      if (n !== this.seq) return;
      this.lastKey = ''; // let the next change, or a retry, ask again
      this.render(null, [e.message]);
    }
  }

  status(text, loading = false) {
    const st = $('#est-status');
    st.textContent = text;
    st.classList.toggle('loading', loading);
  }

  render(r, errors) {
    this.result = r;
    const msgs = [...errors.map((text) => ({ kind: 'err', text })), ...(r?.messages || []).map((m) => ({ ...m, text: tr(m.text) }))];
    const blocked = msgs.some((m) => m.kind === 'err');
    this.status(blocked ? t('Needs a change') : r ? this._note(r) : '');

    const has = r && !blocked;
    $('#est-passes').textContent = has ? fmtInt(r.passes) : '–';
    $('#est-frames').textContent = has ? `~${fmtInt(r.expected)}` : '–';
    $('#est-frames-l').textContent = t(r?.unit || 'clear frames');
    $('#est-size').textContent = has ? fmtSize(r.download_mb) : '–';
    $('#est-time').textContent = has ? fmtTime(r.seconds) : '–';

    const b = has ? r.buckets : [];
    const label = (x) => (x.key.length > 4 ? monthYear(x.key) : x.key);
    const max = Math.max(1, ...b.map((x) => x.clear + x.cloudy));
    $('#est-chart').innerHTML = b.map((x) => `<i data-tip="${esc(t('{when}: {clear} clear, {cloudy} cloudy', { when: label(x), clear: x.clear, cloudy: x.cloudy }))}"><b style="height:${(x.clear / max) * 100}%"></b><em style="height:${(x.cloudy / max) * 100}%"></em></i>`).join('');
    $('#ax-a').textContent = b[0] ? label(b[0]) : '';
    $('#ax-b').textContent = b.length > 1 ? label(b[b.length - 1]) : '';

    $('#est-warn').innerHTML = msgs.map((m) => `<li class="${m.kind === 'err' ? 'err' : m.kind === 'info' ? 'info' : ''}">${icon(m.kind === 'info' ? 'info' : 'warn', 'sm')}<span>${esc(m.text)}</span></li>`).join('');
    this.ready = !blocked && !!r?.runnable;
    this.updateMake();
  }

  /** The Make button: ready settings, and no other job running. */
  updateMake() {
    const busy = this.app.jobs?.running;
    const b = $('#make');
    b.disabled = !this.app.config.features.imagery || !this.ready || busy;
    // on the wrapper, because a disabled button gets no mouse events
    $('#make-tip').dataset.tip = busy ? t('Another job is running. Wait for it, or cancel it in the Studio')
      : this.ready ? t('Download the images and make the video frames. You can check them before you export') : ''; // the notes above the button say what to change
  }

  /** What is already downloaded. Blends use only the clearest passes of each period. */
  _note(r) {
    const used = r.used ?? r.passes;
    const of = used < r.passes ? t('Uses the clearest {used} of {all}', { used, all: r.passes }) : '';
    if (r.cached && r.cached === used) return of ? t('{of}, all downloaded', { of }) : t('All downloaded');
    if (r.cached) return t('{done} of {all} already downloaded', { done: r.cached, all: used });
    return of || t('Estimate');
  }
}
