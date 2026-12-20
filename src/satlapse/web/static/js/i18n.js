// Languages. The English text is the key: t('Open') looks it up in /static/lang/<code>.json and
// falls back to English, so a missing translation is never worse than English.
//
// The server always speaks English (saved timelapses too); tr() translates its messages here.
// To add a language: add its code to LANGS, its JSON file, and a button in index.html.

const KEY = 'satlapse.lang.v1';
const LANGS = { en: 'en-GB', cs: 'cs-CZ' };

function pick() {
  try {
    const saved = localStorage.getItem(KEY);
    if (LANGS[saved]) return saved;
  } catch { /* storage is off */ }
  const browser = (navigator.language || 'en').slice(0, 2);
  return LANGS[browser] ? browser : 'en';
}

export let lang = pick();
let words = { page: {}, server: {} };
if (lang !== 'en') {
  try {
    const r = await fetch(`/static/lang/${lang}.json`);
    if (!r.ok) throw new Error(`status ${r.status}`);
    words = await r.json();
  } catch (e) {
    console.warn(`Language ${lang} could not be loaded:`, e);
    lang = 'en';
  }
}
export const locale = LANGS[lang];
const plural = new Intl.PluralRules(lang);

/** Use another language from the next page load on. */
export function setLang(code) {
  try { localStorage.setItem(KEY, code); } catch { /* storage is off */ }
}

/** A text with its {values} filled in. A text with plural forms picks one by the number `n`. */
function fill(text, vars) {
  const s = typeof text === 'string' ? text : text[plural.select(vars.n)] ?? text.other;
  return s.replace(/\{(\w+)\}/g, (all, k) => {
    if (!(k in vars)) return all;
    return typeof vars[k] === 'number' ? vars[k].toLocaleString(locale) : vars[k];
  });
}

/** Translate one of our own texts, e.g. t('{n} found', { n: 12 }). */
export const t = (en, vars = {}) => fill(words.page[en] ?? en, vars);

// Server messages have their values filled in already, so each key is also a pattern.
const patterns = Object.entries(words.server).filter(([k]) => k.includes('{')).map(([k, text]) => {
  const names = [];
  const parts = k.split(/\{(\w+)\}/).map((p, i) => (i % 2 ? (names.push(p), '(.+?)') : p.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));
  return { re: new RegExp(`^${parts.join('')}$`), names, text };
});

function message(en) {
  if (words.server[en]) return words.server[en];
  for (const { re, names, text } of patterns) {
    const m = en.match(re);
    if (!m) continue;
    const vars = {};
    names.forEach((k, i) => {
      const v = m[i + 1];
      vars[k] = k === 'n' ? Number(v) : k === 'reason' ? tr(v) : /^[\d.]+%$/.test(v) ? percent(v) : v;
    });
    return fill(text, vars);
  }
  return null;
}

const percent = (v) => (parseFloat(v) / 100).toLocaleString(locale, { style: 'percent', maximumFractionDigits: 1 });

/** Translate a message made by the server. Unknown ones stay in English. */
export function tr(en) {
  if (!en || lang === 'en') return en || '';
  const whole = message(en);
  if (whole) return whole;
  // checks of the settings arrive as "area: message; message"
  return en.split('; ').map((s) => message(s) ?? message(s.replace(/^[\w.]+: /, '')) ?? s).join('; ');
}

/** A timelapse's title: the name the user gave it, or "Area at ..." from the server. */
export const runTitle = (s) => (/^Area at -?\d/.test(s) ? tr(s) : s);

const ATTRS = ['aria-label', 'data-tip', 'data-help', 'placeholder'];

/** Translate the texts written in index.html. */
function translatePage() {
  document.documentElement.lang = lang;
  document.querySelectorAll('#lang button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.v === lang));
  if (lang === 'en') return;
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) {
    const node = walk.currentNode, en = node.data.trim().replace(/\s+/g, ' ');
    if (en && words.page[en] !== undefined) node.data = node.data.replace(/\S[\s\S]*\S|\S/, () => words.page[en]);
  }
  for (const a of ATTRS) {
    document.querySelectorAll(`[${a}]`).forEach((el) => { el.setAttribute(a, t(el.getAttribute(a))); });
  }
}
translatePage();
