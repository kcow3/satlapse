// Entry point: load config, build pages, route between them.

import { api } from './api.js';
import { CreatePage } from './create.js';
import { Estimate } from './estimate.js';
import { initGuide, initHints } from './hints.js';
import { History } from './history.js';
import { lang, setLang, t, tr } from './i18n.js';
import { Jobs } from './jobs.js';
import { Places } from './places.js';
import { Studio } from './studio.js';
import { $, $$, hydrateIcons, esc, toast } from './ui.js';

const PAGES = ['create', 'studio', 'places', 'history'];

class App {
  async start() {
    hydrateIcons();
    try {
      this.config = await api.config();
    } catch (e) {
      document.querySelector('main').innerHTML = `<div class="empty"><h2>${t('satlapse could not start')}</h2><p>${esc(e.message)}</p></div>`;
      return;
    }
    this._translateConfig();
    $('#version').textContent = `v${this.config.version}`;
    this.jobs = new Jobs(this);
    this.places = new Places(this);
    this.estimate = new Estimate(this);
    this.create = new CreatePage(this);
    this.studio = new Studio(this);
    this.history = new History(this);
    this.create.init();
    this.studio.init();
    await this.places.init();
    $('#make').onclick = () => this.makeRun();
    this.jobs.on((j) => {
      this.estimate.updateMake();
      if (j.status !== 'running' && j.kind === 'run') this.estimate.refresh(); // more passes are downloaded now
    });
    await this.jobs.init();
    $$('#lang button').forEach((b) => { b.onclick = () => this.switchLang(b.dataset.v); });
    $('#about-btn').onclick = () => $('#about').showModal();
    $('#about-close').onclick = () => $('#about').close();
    window.addEventListener('hashchange', () => this.route());
    this.route();
    initHints();
    initGuide();
  }

  /** The names and explanations of satellites, frames and views come from the server, in English. */
  _translateConfig() {
    const { sources, modes, views } = this.config;
    for (const x of [...sources, ...modes, ...views, ...views.map((v) => v.legend).filter(Boolean)]) {
      for (const k of ['name', 'summary', 'explain', 'left', 'right']) if (x[k]) x[k] = tr(x[k]);
    }
  }

  /** Load the page again in another language. Settings and frame choices are kept; an export would be lost. */
  async switchLang(code) {
    if (code === lang) return;
    if (this.studio.exporting) {
      toast(t('Wait for the export to finish, then change the language.'), { kind: 'info' });
      return;
    }
    await this.studio.flushChoices();
    this.create.saveNow();
    setLang(code);
    location.reload();
  }

  route() {
    const [page, param] = location.hash.slice(1).split('/');
    const current = PAGES.includes(page) ? page : 'create';
    if (this.page === 'studio' && current !== 'studio') this.studio.stop();
    this.page = current;
    $$('.page').forEach((p) => p.classList.toggle('active', p.id === `page-${current}`));
    $$('.tabs a').forEach((a) => (a.dataset.page === current ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current')));
    if (current === 'create') requestAnimationFrame(() => this.create.onShow());
    if (current === 'studio') this.studio.show(param || null);
    if (current === 'places') this.places.render();
    if (current === 'history') this.history.render();
  }

  async makeRun() {
    $('#make').disabled = true;
    try {
      await this.jobs.startRun(this.estimate.payload());
      location.hash = '#studio';
    } catch (e) {
      toast(e.message, { kind: 'error' });
    } finally {
      this.estimate.updateMake();
    }
  }

  /** "Change area or settings": back to the map with a run's settings. */
  editRun(config) {
    location.hash = '#create';
    this.route(); // show the map now so it can frame the box at its real size
    this.create.applyRun(config);
  }
}

new App().start();
