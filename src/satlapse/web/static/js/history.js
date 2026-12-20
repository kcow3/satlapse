// History: past runs, newest first. Open one in the Studio, or delete it.

import { api } from './api.js';
import { locale, runTitle, t, tr } from './i18n.js';
import { $, esc, icon, toast, monthYear, seasonLabel } from './ui.js';

const STATUS = { done: t('Ready'), running: t('Making…'), cancelled: t('Cancelled'), failed: t('Failed') };
const made = (iso) => new Date(iso).toLocaleString(locale, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });

export class History {
  constructor(app) {
    this.app = app;
    this.runs = [];
    $('#runs').addEventListener('click', (e) => this._click(e));
  }

  /** Re-read the list if the page is showing. */
  refresh() { if (this.app.page === 'history') this.render(); }

  async render() {
    try {
      this.runs = await api.runs();
    } catch (e) {
      $('#runs').innerHTML = `<div class="empty">${icon('warn')}<p>${esc(e.message)}</p></div>`;
      return;
    }
    if (!this.runs.length) {
      $('#runs').innerHTML = `<div class="empty">${icon('clock')}<h2>${t('Nothing here yet')}</h2><p>${t('Make a timelapse and it will appear here.')}</p><a class="btn" href="#create">${icon('map')}${t('Back to the map')}</a></div>`;
      return;
    }
    const job = this.app.jobs.job;
    $('#runs').innerHTML = this.runs.map((r) => {
      const span = monthYear(r.start) === monthYear(r.end) ? monthYear(r.start) : `${monthYear(r.start)} – ${monthYear(r.end)}`;
      const season = r.months.length ? ` · ${seasonLabel(r.months)}` : '';
      const count = { n: r.frames, used: r.included };
      const frames = !r.frames ? '' : ` · ${r.mode === 'monthly' ? t('{used} of {n} months', count) : r.mode === 'yearly' ? t('{used} of {n} years', count) : t('{used} of {n} frames', count)}`;
      const title = runTitle(r.title);
      let status = STATUS[r.status] || r.status;
      if (r.status === 'running' && job?.run_id === r.id) status = `${t('Making…')} ${Math.round(job.percent)}%`;
      const img = r.thumb ? `<img src="${r.thumb}" alt="" loading="lazy">` : '<span class="no-thumb"></span>';
      return `<div class="run-row" data-id="${r.id}">
        <a href="#studio/${r.id}" class="run-thumb" tabindex="-1" aria-hidden="true">${img}</a>
        <div><h3>${esc(title)}</h3><p class="meta">${esc(r.source)} · ${esc(span)}${esc(season)}${frames}</p><p class="meta">${esc(t('Made {when}', { when: made(r.created) }))}</p></div>
        <span class="status ${r.status}" ${r.error ? `data-tip="${esc(tr(r.error))}"` : ''}>${esc(status)}</span>
        <div class="run-actions">
          <a class="btn" href="#studio/${r.id}">${t('Open')}</a>
          <button class="icon-btn" type="button" data-del="${r.id}" aria-label="${esc(t('Delete {name}', { name: title }))}" data-tip="${t('Delete this timelapse')}" ${r.status === 'running' ? 'disabled' : ''}>${icon('trash', 'sm')}</button>
        </div>
      </div>`;
    }).join('');
  }

  async _click(e) {
    const b = e.target.closest('[data-del]');
    if (!b) return;
    const run = this.runs.find((r) => r.id === b.dataset.del);
    if (!run || !confirm(t('Delete “{name}” ({n} frames and its exports)? This cannot be undone. Downloaded imagery is kept.', { name: runTitle(run.title), n: run.frames }))) return;
    try {
      await api.deleteRun(run.id);
      if (this.app.studio.run?.id === run.id) this.app.studio.run = null;
      toast(t('Deleted.'), { kind: 'info' });
      this.render();
    } catch (err) {
      toast(err.message, { kind: 'error' });
    }
  }
}
