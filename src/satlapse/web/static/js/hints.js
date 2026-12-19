// Hints: a short tooltip for anything with data-tip, and a "?" button with a longer
// explanation for anything with data-help. One bubble serves both.
//
// Tooltips show on mouse hover and on keyboard focus. Touch has no hover, so nothing
// important may live only in a tooltip: use a "?" button or text on the page for that.

import { $, esc } from './ui.js';

const DELAY = 350; // ms of hovering before a tooltip shows
const GAP = 8; // px between the bubble and what it explains
const EDGE = 8; // px kept free at the edges of the window

let bubble, owner, timer;
let quiet = false; // the last input was a mouse, a finger or Escape: focus alone shows nothing

export function initHints() {
  bubble = document.createElement('div');
  bubble.id = 'bubble';
  bubble.className = 'bubble';
  bubble.setAttribute('role', 'tooltip');
  bubble.setAttribute('popover', 'manual'); // drawn above everything, dialogs included
  document.body.append(bubble);

  document.addEventListener('pointerover', (e) => {
    if (e.pointerType === 'touch' || isHelp(owner)) return;
    const el = e.target.closest?.('[data-tip]');
    if (el === owner) return;
    hide();
    if (el?.dataset.tip) timer = setTimeout(() => show(el, el.dataset.tip), DELAY);
  });
  document.documentElement.addEventListener('pointerleave', () => { if (!isHelp(owner)) hide(); });
  document.addEventListener('focusin', (e) => {
    if (quiet) return;
    hide();
    const el = e.target.closest('[data-tip]');
    if (el?.dataset.tip) show(el, el.dataset.tip);
  });
  document.addEventListener('focusout', () => { if (!quiet) hide(); });

  document.addEventListener('pointerdown', (e) => {
    quiet = true;
    if (!e.target.closest?.('.help') && !bubble.contains(e.target)) hide();
  }, true);
  document.addEventListener('keydown', (e) => {
    quiet = e.key === 'Escape';
    if (e.key !== 'Escape' || !owner) return;
    if (isHelp(owner)) { e.preventDefault(); e.stopPropagation(); } // Escape closes the hint, not the dialog under it
    hide();
  }, true);
  document.addEventListener('click', (e) => {
    const b = e.target.closest?.('.help');
    if (!b) return;
    e.preventDefault(); // a "?" inside a label must not press the control too
    if (b === owner) hide();
    else { hide(); show(b, b.dataset.help); }
  });
  window.addEventListener('scroll', () => { if (quiet) hide(); else if (owner) place(); }, true); // Tab scrolls too
  window.addEventListener('resize', hide);
  window.addEventListener('hashchange', hide);
  // a button that changes its meaning while the mouse rests on it, such as Export and Cancel
  new MutationObserver((list) => { if (list.some((m) => m.target === owner)) hide(); })
    .observe(document.body, { subtree: true, attributeFilter: ['data-tip'] });
}

const isHelp = (el) => !!el?.dataset.help;

/** Show `text` beside `el`. Each line becomes a paragraph; in a long hint, "Word: ..." gets a bold word. */
function show(el, text) {
  if (!el.isConnected || !el.getClientRects().length) return;
  owner = el;
  const help = isHelp(el);
  bubble.classList.toggle('long', help);
  bubble.innerHTML = text.split('\n').map((line) => `<p>${help ? esc(line).replace(/^([^:.]+):/, '<b>$1:</b>') : esc(line)}</p>`).join('');
  bubble.showPopover?.();
  bubble.classList.add('show');
  el.setAttribute('aria-describedby', 'bubble');
  if (help) el.setAttribute('aria-expanded', 'true');
  place();
}

/** Below the owner, or above it in the lower half of the window, and always inside the window. */
function place() {
  const r = owner.getBoundingClientRect(), w = bubble.offsetWidth, h = bubble.offsetHeight;
  const roomBelow = r.bottom + GAP + h <= window.innerHeight - EDGE, roomAbove = r.top - GAP - h >= EDGE;
  const below = roomBelow && (r.top < window.innerHeight / 2 || !roomAbove);
  const top = below ? r.bottom + GAP : Math.max(EDGE, r.top - GAP - h);
  const left = Math.min(Math.max(EDGE, r.left + r.width / 2 - w / 2), document.documentElement.clientWidth - EDGE - w);
  bubble.style.top = `${top}px`;
  bubble.style.left = `${left}px`;
}

function hide() {
  clearTimeout(timer);
  if (!owner) return;
  owner.removeAttribute('aria-describedby');
  if (isHelp(owner)) owner.setAttribute('aria-expanded', 'false');
  owner = null;
  bubble.classList.remove('show');
  bubble.hidePopover?.();
}

// ------------------------------------------------------------ the guide

const GUIDE_KEY = 'satlapse.guide.v1';

/** "How it works": opens by itself on the first visit, and from the "?" at the top. */
export function initGuide() {
  const dlg = $('#guide');
  $('#guide-btn').onclick = () => dlg.showModal();
  $('#guide-close').onclick = $('#guide-ok').onclick = () => dlg.close();
  if (location.hash.startsWith('#studio')) return; // opened by a link to a timelapse
  try {
    if (localStorage.getItem(GUIDE_KEY)) return;
    localStorage.setItem(GUIDE_KEY, 'seen');
  } catch { return; } // storage is off: it would open every time
  dlg.showModal();
}
