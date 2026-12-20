// Saved places: stored by the server in data/places.json.

import { api } from './api.js';
import { ASPECTS, heightKm } from './area.js';
import { t } from './i18n.js';
import { $, $$, esc, icon, toast, fmtKm } from './ui.js';

const same = (p, s) => p.name === s.name && Math.abs(p.area.lat - s.area.lat) < 1e-3 && Math.abs(p.area.lon - s.area.lon) < 1e-3;

export class Places {
  constructor(app) {
    this.app = app;
    this.list = [];
  }

  async init() {
    try {
      this.list = await api.places();
    } catch (e) {
      toast(t('Could not load saved places: {error}', { error: e.message }), { kind: 'error' });
    }
    $('#star').onclick = () => this.toggleCurrent();
    this.updateStar();
  }

  current() {
    const s = this.app.create.state;
    return { name: s.name.trim() || t('Unnamed place'), area: { ...s.area }, source: s.source, mode: s.mode, view: s.view };
  }

  updateStar() {
    if (!this.app.create?.state) return;
    const on = this.list.some((p) => same(p, this.current()));
    const b = $('#star');
    b.setAttribute('aria-pressed', on);
    b.setAttribute('aria-label', on ? t('Remove from saved places') : t('Save to places'));
    b.dataset.tip = on ? t('Saved. Click to remove') : t('Save this box and its settings to Places');
  }

  async persist(next, okMsg, undo) {
    const prev = this.list;
    this.list = next;
    this.updateStar();
    this.render();
    try {
      this.list = await api.savePlaces(next);
      toast(okMsg, { action: undo ? { label: t('Undo'), onClick: () => this.persist(prev, t('Restored.')) } : null });
    } catch (e) {
      this.list = prev;
      toast(t('Could not save: {error}', { error: e.message }), { kind: 'error' });
    }
    this.updateStar();
    this.render();
  }

  toggleCurrent() {
    const cur = this.current();
    const i = this.list.findIndex((p) => same(p, cur));
    if (i >= 0) this.persist(this.list.filter((_, k) => k !== i), t('Removed {name} from saved places.', { name: cur.name }), true);
    else this.persist([cur, ...this.list], t('Saved {name}.', { name: cur.name }));
  }

  render() {
    const wrap = $('#place-cards');
    if (!wrap) return;
    if (!this.list.length) {
      wrap.innerHTML = `<div class="empty" style="grid-column:1/-1">${icon('star')}<h2>${t('No saved places yet')}</h2><p>${t('On the Create page, press the star next to the place name.')}</p><a class="btn" href="#create">${icon('map', 'sm')}${t('Go to the map')}</a></div>`;
      return;
    }
    const srcName = Object.fromEntries(this.app.config.sources.map((s) => [s.key, s.name]));
    const modeName = Object.fromEntries(this.app.config.modes.map((m) => [m.key, m.name.toLowerCase()]));
    wrap.innerHTML = this.list.map((p, i) => {
      const r = ASPECTS[p.area.aspect];
      const w = r >= 1 ? 120 : 120 * r * 0.75, h = w / r;
      return `
      <article class="card">
        <div class="c-img place-shape" aria-hidden="true">
          <span class="shape" style="width:${w}px;height:${h}px"><span class="dot"></span></span>
          <span class="coords">${p.area.lat.toFixed(3)}, ${p.area.lon.toFixed(3)}</span>
        </div>
        <div class="c-body">
          <div><h3>${esc(p.name)}</h3><p class="meta">${fmtKm(p.area.width_km)} × ${fmtKm(heightKm(p.area))} km · ${p.area.aspect} · ${esc(srcName[p.source] || p.source)} · ${esc(modeName[p.mode] || p.mode)}</p></div>
          <div class="c-actions">
            <button class="btn" type="button" data-open="${i}">${icon('map', 'sm')}${t('Open')}</button>
            <button class="icon-btn" type="button" data-del="${i}" aria-label="${esc(t('Remove {name}', { name: p.name }))}" data-tip="${t('Remove from saved places')}">${icon('trash', 'sm')}</button>
          </div>
        </div>
      </article>`;
    }).join('');
    $$('[data-open]', wrap).forEach((b) => {
      b.onclick = () => {
        const p = this.list[+b.dataset.open];
        location.hash = '#create';
        this.app.route(); // show the map now so it can frame the box at its real size
        this.app.create.applyPlace(p);
      };
    });
    $$('[data-del]', wrap).forEach((b) => {
      b.onclick = () => {
        const i = +b.dataset.del;
        const p = this.list[i];
        this.persist(this.list.filter((_, k) => k !== i), t('Removed {name}.', { name: p.name }), true);
      };
    });
  }
}
