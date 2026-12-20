// Follows the one background job (a run or an export) through Server-Sent Events.
// Listeners get every snapshot; new frames arrive in snapshot.frames as they are made.

import { api } from './api.js';
import { t } from './i18n.js';
import { $ } from './ui.js';

export class Jobs {
  constructor(app) {
    this.app = app;
    this.job = null;
    this.source = null;
    this.listeners = new Set();
  }

  on(fn) { this.listeners.add(fn); return () => this.listeners.delete(fn); }

  get running() { return this.job?.status === 'running'; }

  /** On page load: pick up a job that is already running. */
  async init() {
    try {
      const j = await api.job();
      if (j?.status === 'running') this.follow();
    } catch { /* the page still works without it */ }
  }

  async startRun(config) {
    const j = await api.startRun(config);
    this.job = { ...j, frames: [] };
    this.follow();
    return j;
  }

  async startExport(runId, cfg) {
    const j = await api.startExport(runId, cfg);
    this.job = { ...j, frames: [] };
    this.follow();
    return j;
  }

  async startRender(runId, look) {
    const j = await api.startRender(runId, look);
    this.job = { ...j, frames: [] };
    this.follow();
    return j;
  }

  /** Resolves with the final snapshot of the job now being followed. */
  finished() {
    return new Promise((resolve) => {
      const off = this.on((j) => { if (j.status !== 'running') { off(); resolve(j); } });
    });
  }

  cancel() { return api.cancelJob(); }

  follow() {
    this.source?.close();
    const es = new EventSource('/api/jobs/current/events');
    this.source = es;
    let frames = [];
    es.onmessage = (e) => {
      const snap = JSON.parse(e.data);
      // Each event holds the frames made since the last one; after a reconnect, all of them.
      const since = snap.frame_count - snap.frames.length;
      frames = since === 0 ? snap.frames : frames.concat(snap.frames);
      this.job = { ...snap, newFrames: snap.frames, frames };
      if (snap.status !== 'running') { es.close(); this.source = null; }
      this.pill();
      this.listeners.forEach((fn) => fn(this.job));
    };
    es.onerror = () => {
      // The server ends the stream when the job ends; a broken connection is retried by the browser.
      if (es.readyState === EventSource.CLOSED) this.source = null;
    };
  }

  pill() {
    const j = this.job;
    const pill = $('#job-pill');
    pill.hidden = !j || j.status !== 'running';
    if (pill.hidden) return;
    const what = { export: t('Exporting'), render: t('Redrawing frames') }[j.kind] || t('Making timelapse');
    $('#job-pill-text').textContent = `${what} · ${Math.round(j.percent)}%`;
    pill.href = j.run_id ? `#studio/${j.run_id}` : '#studio';
  }
}
