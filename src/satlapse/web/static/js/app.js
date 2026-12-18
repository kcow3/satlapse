// Entry point: load config, build pages, route between them.

import { api } from './api.js';
import { CreatePage } from './create.js';
import { Estimate } from './estimate.js';
import { Places } from './places.js';
import { $, $$, hydrateIcons, esc } from './ui.js';

const PAGES = ['create', 'studio', 'places', 'history'];

class App {
  async start() {
    hydrateIcons();
    try {
      this.config = await api.config();
    } catch (e) {
      document.querySelector('main').innerHTML = `<div class="empty"><h2>satlapse could not start</h2><p>${esc(e.message)}</p></div>`;
      return;
    }
    $('#version').textContent = `v${this.config.version}`;
    this.places = new Places(this);
    this.estimate = new Estimate(this);
    this.create = new CreatePage(this);
    this.create.init();
    await this.places.init();
    $('#about-btn').onclick = () => $('#about').showModal();
    $('#about-close').onclick = () => $('#about').close();
    window.addEventListener('hashchange', () => this.route());
    this.route();
  }

  route() {
    const page = location.hash.slice(1);
    const current = PAGES.includes(page) ? page : 'create';
    $$('.page').forEach((p) => p.classList.toggle('active', p.id === `page-${current}`));
    $$('.tabs a').forEach((a) => (a.dataset.page === current ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current')));
    if (current === 'create') requestAnimationFrame(() => this.create.onShow());
    if (current === 'places') this.places.render();
  }
}

new App().start();
