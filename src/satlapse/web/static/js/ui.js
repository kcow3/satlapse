// Small shared helpers: DOM lookup, icons, toast, formatting.

import { lang, locale, t } from './i18n.js';

export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];

const ICONS = {
  map: '<path d="M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2Z"/><path d="M9 4v14M15 6v14"/>',
  film: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 5v14M17 5v14M3 9.5h4M3 14.5h4M17 9.5h4M17 14.5h4"/>',
  star: '<path d="m12 3.5 2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.3-4.1 5.9-.9Z"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  help: '<circle cx="12" cy="12" r="8.5"/><path d="M9.6 9.6a2.4 2.4 0 1 1 3.5 2.1c-.8.4-1.1.9-1.1 1.7M12 16.2h.01"/>',
  info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 8h.01"/>',
  compare: '<rect x="3.5" y="5" width="17" height="14" rx="2"/><path d="M12 3v18"/>',
  swap: '<path d="M4 8h15l-4-4M20 16H5l4 4"/>',
  search: '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4-4"/>',
  external: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  target: '<rect x="4" y="6" width="16" height="12" rx="1.5"/><path d="M12 3v3M12 18v3M1.5 12h2.5M20 12h2.5"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  chevron: '<path d="m6 9 6 6 6-6"/>',
  sparkle: '<path d="M12 3.5c.6 4.4 2.1 5.9 6.5 6.5-4.4.6-5.9 2.1-6.5 6.5-.6-4.4-2.1-5.9-6.5-6.5 4.4-.6 5.9-2.1 6.5-6.5ZM18.5 15.5c.3 1.9.9 2.6 2.5 3-1.6.3-2.2 1-2.5 3-.3-2-.9-2.7-2.5-3 1.6-.4 2.2-1.1 2.5-3Z"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7"/>',
  warn: '<path d="M12 4 2.8 19.5h18.4Z"/><path d="M12 10v4M12 16.8h.01"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
  back: '<path d="M19 12H5M11 6l-6 6 6 6"/>',
  play: '<path d="M7.5 5.3v13.4a1 1 0 0 0 1.5.86l11-6.7a1 1 0 0 0 0-1.72l-11-6.7a1 1 0 0 0-1.5.86Z"/>',
  pause: '<rect x="6.5" y="5" width="4" height="14" rx="1"/><rect x="13.5" y="5" width="4" height="14" rx="1"/>',
  prev: '<path d="M18 6.5 9.5 12l8.5 5.5ZM6 6v12"/>',
  next: '<path d="M6 6.5 14.5 12 6 17.5ZM18 6v12"/>',
  eyeoff: '<path d="m3 3 18 18M10.6 6.1Q11.3 6 12 6c5 0 9 6 9 6a16 16 0 0 1-2.6 3.1M6.6 6.6C4.3 8.1 3 12 3 12s4 6 9 6a8.6 8.6 0 0 0 4.3-1.2"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',
  download: '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
  archive: '<rect x="3" y="4" width="18" height="5" rx="1"/><path d="M5 9v10a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V9M10 13h4"/>',
  open: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
};

export const icon = (name, cls = '') => `<svg class="i ${cls}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ''}</svg>`;

export function hydrateIcons(root = document) {
  $$('i[data-icon]', root).forEach((el) => { el.outerHTML = icon(el.dataset.icon, el.className); });
}

export const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

let toastTimer;
/** Show a short message. `action` = {label, onClick} adds a button (e.g. Undo). */
export function toast(msg, { kind = 'ok', action = null } = {}) {
  const t = $('#toast');
  t.innerHTML = `${icon(kind === 'ok' ? 'check' : kind === 'error' ? 'warn' : 'info')}<span>${esc(msg)}</span>`;
  t.firstElementChild.style.color = kind === 'error' ? 'var(--bad)' : kind === 'ok' ? 'var(--ok)' : 'var(--accent)';
  if (action) {
    const b = document.createElement('button');
    b.className = 'btn btn-ghost';
    b.style.height = '28px';
    b.textContent = action.label;
    b.onclick = () => { t.classList.remove('show'); action.onClick(); };
    t.appendChild(b);
  }
  t.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove('show'), action ? 6000 : 3500);
}

export function debounce(fn, ms) {
  let t;
  return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
}

export const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
export const fmtDec = (v, digits = 1) => v.toLocaleString(locale, { minimumFractionDigits: digits, maximumFractionDigits: digits });
export const fmtKm = (v) => (v < 10 ? fmtDec(v) : Math.round(v).toString());
export const fmtInt = (n) => n.toLocaleString(locale);
const monthNames = (month) => Array.from({ length: 12 }, (_, i) => new Date(Date.UTC(2025, i, 1)).toLocaleDateString(locale, { month, timeZone: 'UTC' }));
export const MONTHS = monthNames('long');
// Three letters in English ("Sep", not "Sept"); in Czech June and July would both be "čer".
const MONTHS_SHORT = lang === 'en' ? MONTHS.map((m) => m.slice(0, 3)) : monthNames('short');
/** "2025-06" or "2025-06-12" as "Jun 2025", or "6/2025" in Czech (there "pro 2025" also means "for 2025"). */
export const monthYear = (iso) => {
  const y = iso.slice(0, 4), m = +iso.slice(5, 7);
  return lang === 'cs' ? `${m}/${y}` : `${MONTHS_SHORT[m - 1]} ${y}`;
};
export const isoDate = (d) => d.toISOString().slice(0, 10);
export const addDays = (iso, n) => isoDate(new Date(new Date(iso).getTime() + n * 864e5));

export function seasonLabel(months) {
  if (!months.length || months.length === 12) return t('All year');
  const sorted = [...months].sort((a, b) => a - b);
  if (sorted.length === 1) return MONTHS[sorted[0] - 1];
  for (let s = 0; s < sorted.length; s++) {
    const run = sorted.map((_, k) => ((sorted[s] - 1 + k) % 12) + 1);
    if (run.every((m) => sorted.includes(m))) return `${MONTHS_SHORT[run[0] - 1]}–${MONTHS_SHORT[run[run.length - 1] - 1]}`;
  }
  return sorted.map((m) => MONTHS_SHORT[m - 1]).join(', ');
}
