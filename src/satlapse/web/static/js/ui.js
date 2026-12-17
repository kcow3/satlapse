// Small shared helpers: DOM lookup, icons, toast, formatting.

export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];

const ICONS = {
  map: '<path d="M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2Z"/><path d="M9 4v14M15 6v14"/>',
  film: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 5v14M17 5v14M3 9.5h4M3 14.5h4M17 9.5h4M17 14.5h4"/>',
  star: '<path d="m12 3.5 2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.3-4.1 5.9-.9Z"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 8h.01"/>',
  search: '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4-4"/>',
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
export const fmtKm = (v) => (v < 10 ? v.toFixed(1) : Math.round(v).toString());
export const fmtInt = (n) => n.toLocaleString('en-US');
export const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
export const isoDate = (d) => d.toISOString().slice(0, 10);
export const addDays = (iso, n) => isoDate(new Date(new Date(iso).getTime() + n * 864e5));

export function seasonLabel(months) {
  if (!months.length || months.length === 12) return 'All year';
  const sorted = [...months].sort((a, b) => a - b);
  for (let s = 0; s < sorted.length; s++) {
    const run = sorted.map((_, k) => ((sorted[s] - 1 + k) % 12) + 1);
    if (run.every((m) => sorted.includes(m))) return `${MONTHS[run[0] - 1].slice(0, 3)}–${MONTHS[run[run.length - 1] - 1].slice(0, 3)}`;
  }
  return sorted.map((m) => MONTHS[m - 1].slice(0, 3)).join(', ');
}
