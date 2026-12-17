// Generated stand-in "satellite" frames for the design mockup.
// NOT real imagery: a made-up landscape (town, lake, fields, a building site)
// that changes with the seasons and the years, rendered at the real pixel size
// the chosen satellite would give (10 m or 30 m), so softness is shown honestly.

const TAU = Math.PI * 2;

function hash(x, y, s) {
  let h = Math.imul(x | 0, 374761393) ^ Math.imul(y | 0, 668265263) ^ Math.imul(s | 0, 982451653);
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  h ^= h >>> 16;
  return (h >>> 0) / 4294967295;
}
const smooth = (t) => t * t * (3 - 2 * t);
function vnoise(x, y, s) {
  const xi = Math.floor(x), yi = Math.floor(y), xf = x - xi, yf = y - yi;
  const a = hash(xi, yi, s), b = hash(xi + 1, yi, s), c = hash(xi, yi + 1, s), d = hash(xi + 1, yi + 1, s);
  const u = smooth(xf), v = smooth(yf);
  return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v;
}
function fbm(x, y, s, oct = 4) {
  let v = 0, amp = 0.5, f = 1, norm = 0;
  for (let i = 0; i < oct; i++) { v += amp * vnoise(x * f, y * f, s + i * 17); norm += amp; f *= 2; amp *= 0.5; }
  return v / norm;
}
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const mix = (a, b, t) => a + (b - a) * t;

// ---------- Colour ramps (magnitude = one hue; sign = two hues with grey at zero) ----------

const hex = (h) => [parseInt(h.slice(1, 3), 16), parseInt(h.slice(3, 5), 16), parseInt(h.slice(5, 7), 16)];
const GREEN = ['#f1f6ee', '#cfe5c2', '#a6d196', '#78b96b', '#4c9a48', '#2a7a33', '#145a22', '#0a3f17'].map(hex);
const BLUE = ['#9dc8f7', '#338ced', '#1b64be', '#0e3d7e'].map(hex);
const RED = ['#f7b3b0', '#eb6263', '#c93334', '#7d1a1b'].map(hex);
const SAND = ['#e2dbd0', '#c2b29b', '#94806a', '#64543f'].map(hex);
const MID = hex('#efefef');

function ramp(stops, t) {
  t = clamp(t, 0, 1) * (stops.length - 1);
  const i = Math.min(stops.length - 2, Math.floor(t)), f = t - i;
  return [mix(stops[i][0], stops[i + 1][0], f), mix(stops[i][1], stops[i + 1][1], f), mix(stops[i][2], stops[i + 1][2], f)];
}
function diverging(neg, pos, v, lim) {
  const t = clamp(v / lim, -1, 1);
  if (t >= 0) return ramp([MID, ...pos], t);
  return ramp([MID, ...neg], -t);
}

export const VIEWS = {
  natural: {
    name: 'Natural colour',
    short: 'Natural',
    explain: '<b>What your eyes would see from space.</b> Plants are green-brown, roofs grey or red, water dark. Satellite colour is flatter than a phone photo.',
  },
  infrared: {
    name: 'Infrared',
    short: 'Infrared',
    explain: '<b>Plants glow red.</b> Healthy vegetation reflects lots of infrared light, so it shows bright red; towns look blue-grey and water almost black. Great for spotting where things are green.',
  },
  plants: {
    name: 'Plant health',
    short: 'Plants',
    explain: '<b>How green and leafy an area is</b> (NDVI). Darker green means denser, healthier plants; pale means bare ground, buildings or dry grass.',
    legend: { css: 'linear-gradient(90deg,#f1f6ee,#a6d196,#4c9a48,#145a22)', left: 'Bare / dry', right: 'Lush' },
  },
  water: {
    name: 'Water',
    short: 'Water',
    explain: '<b>Where the water is</b> (NDWI). Blue is open water; land is shown in muted browns. Watch dams and lakes grow and shrink.',
    legend: { css: 'linear-gradient(90deg,#64543f,#c2b29b,#efefef,#338ced,#0e3d7e)', left: 'Dry land', right: 'Water' },
  },
  builtup: {
    name: 'Built-up',
    short: 'Built-up',
    explain: '<b>Buildings, roads and bare ground</b> (NDBI). Red means built-up or bare, blue means vegetation. Good for watching a town grow.',
    legend: { css: 'linear-gradient(90deg,#0e3d7e,#338ced,#efefef,#eb6263,#7d1a1b)', left: 'Plants', right: 'Built-up' },
  },
};

// ---------- Surface reflectances per land type (blue, green, red, nir, swir) ----------

const SPEC = {
  dry: [0.08, 0.11, 0.14, 0.22, 0.30],
  soil: [0.12, 0.16, 0.20, 0.24, 0.34],
  tree: [0.03, 0.05, 0.03, 0.32, 0.13],
  road: [0.12, 0.12, 0.12, 0.14, 0.18],
  water: [0.06, 0.05, 0.03, 0.02, 0.01],
  roofs: [
    [0.15, 0.16, 0.17, 0.20, 0.25],
    [0.11, 0.13, 0.18, 0.24, 0.29],
    [0.23, 0.24, 0.25, 0.29, 0.31],
    [0.10, 0.10, 0.11, 0.15, 0.20],
  ],
};
const greenVeg = (g) => [0.04, 0.07, 0.04 + 0.04 * (1 - g), 0.25 + 0.2 * g, 0.18 - 0.05 * g];

// ---------- Scene ----------

export function placeSeed(lat, lon) {
  return Math.floor(Math.abs(lat * 1000) * 7 + Math.abs(lon * 1000) * 13) % 100000;
}

/** A scene covers widthKm x heightKm around a place, at `resM` metres per pixel. */
export function makeScene({ widthKm, heightKm, resM, seed = 1, maxPx = 340 }) {
  let W = Math.round((widthKm * 1000) / resM), H = Math.round((heightKm * 1000) / resM);
  const scale = Math.min(1, maxPx / Math.max(W, H));
  W = Math.max(8, Math.round(W * scale));
  H = Math.max(8, Math.round(H * scale));
  const n = W * H;
  const f = {
    x: new Float32Array(n), y: new Float32Array(n),
    n1: new Float32Array(n), n2: new Float32Array(n), n3: new Float32Array(n),
    city: new Float32Array(n), lake: new Float32Array(n), park: new Float32Array(n),
    block: new Float32Array(n), grid: new Uint8Array(n), main: new Uint8Array(n),
    field: new Float32Array(n), site: new Uint8Array(n), siteH: new Float32Array(n), cloud: new Float32Array(n),
  };
  const s = seed;
  // Feature positions depend on the seed so each place looks different.
  const cx = (hash(1, 2, s) - 0.5) * 1.6, cy = (hash(3, 4, s) - 0.5) * 1.2;
  const lx = (hash(5, 6, s) - 0.5) * 4, ly = (hash(7, 8, s) - 0.5) * 3;
  const sx = cx + 0.9 + hash(9, 1, s) * 0.4, sy = cy + 0.5;
  const rot = hash(2, 9, s) * 0.6 - 0.3;
  for (let j = 0, k = 0; j < H; j++) {
    for (let i = 0; i < W; i++, k++) {
      const x = ((i + 0.5) / W - 0.5) * widthKm;
      const y = (0.5 - (j + 0.5) / H) * heightKm;
      f.x[k] = x; f.y[k] = y;
      f.n1[k] = fbm(x * 0.9, y * 0.9, s + 11);
      f.n2[k] = vnoise(x * 14, y * 14, s + 23);
      f.n3[k] = vnoise(x * 55, y * 55, s + 29);
      f.city[k] = Math.hypot(x - cx, (y - cy) * 1.15) + (fbm(x * 1.3, y * 1.3, s + 31) - 0.5) * 1.4;
      f.lake[k] = Math.hypot((x - lx) * 0.8, y - ly) + (fbm(x * 1.6, y * 1.6, s + 41) - 0.5) * 0.9;
      f.park[k] = fbm(x * 1.4, y * 1.4, s + 51);
      // City grid, slightly rotated
      const gx = x * Math.cos(rot) - y * Math.sin(rot), gy = x * Math.sin(rot) + y * Math.cos(rot);
      const bx = Math.floor(gx / 0.1), by = Math.floor(gy / 0.08);
      f.block[k] = hash(bx, by, s + 61);
      const mx = gx / 0.1 - bx, my = gy / 0.08 - by;
      f.grid[k] = mx < 0.12 || my < 0.14 ? 1 : 0;
      // Two main roads
      const r1 = Math.abs(gy - cy * 0.5 - 0.08 * Math.sin(gx * 1.3));
      const r2 = Math.abs(gx - cx - 0.15 * Math.sin(gy * 0.9));
      f.main[k] = r1 < 0.022 || r2 < 0.022 ? 1 : 0;
      // Farm fields far from the city
      f.field[k] = hash(Math.floor((gx + 7) / 0.38), Math.floor((gy + 7) / 0.27), s + 71);
      // Building site
      const inSite = x > sx && x < sx + 0.5 && y > sy && y < sy + 0.38;
      f.site[k] = inSite ? 1 : 0;
      f.siteH[k] = hash(Math.floor((x - sx) / 0.07), Math.floor((y - sy) / 0.06), s + 81);
      f.cloud[k] = fbm(x * 0.7 + 30, y * 0.7, s + 91, 5);
    }
  }
  return { W, H, widthKm, heightKm, resM, seed: s, f };
}

function season(date) {
  // Southern-hemisphere summer greenness peaks around late January.
  const doy = (date - new Date(date.getFullYear(), 0, 1)) / 864e5;
  return 0.5 + 0.5 * Math.cos((TAU * (doy - 30)) / 365);
}

function landAt(sc, k, yearF, g) {
  const f = sc.f;
  const tau = clamp((yearF - 1984) / 43, 0, 1);
  const drought = 0.12 * Math.max(0, Math.cos((TAU * (yearF - 2016.5)) / 9)) ** 6;
  const lakeR = 0.75 * (1 + 0.06 * g - drought);
  if (f.lake[k] < lakeR) return SPEC.water;
  const cityR = 0.55 + 2.4 * tau ** 1.3;
  const urban = f.city[k] < cityR;
  if (f.main[k] && f.city[k] < cityR + 1.6) return SPEC.road;
  if (urban) {
    const leafy = mixSpec(greenVeg(g), SPEC.tree, 0.45);
    if (f.park[k] > 0.64) return mixSpec(leafy, SPEC.tree, 0.4 + 0.3 * f.n3[k]);
    if (f.grid[k]) return f.n3[k] > 0.72 ? mixSpec(SPEC.road, SPEC.tree, 0.5) : SPEC.road;
    // Roofs mixed with gardens and trees; leafier towards the suburbs
    const roof = SPEC.roofs[Math.floor(f.block[k] * 4)];
    const suburb = clamp(f.city[k] / cityR, 0, 1);
    const garden = clamp((f.n3[k] - 0.5 + suburb * 0.35) * 1.8, 0, 0.85);
    return mixSpec(roof, leafy, garden);
  }
  if (f.site[k]) {
    const start = 2025.95, end = 2026.85;
    if (yearF >= start) {
      const p = clamp((yearF - start - 0.2) / (end - start - 0.2), 0, 1);
      if (f.siteH[k] < p * 0.8) return SPEC.roofs[f.siteH[k] < 0.3 ? 2 : 0];
      return SPEC.soil;
    }
  }
  if (f.park[k] > 0.68) return mixSpec(SPEC.tree, greenVeg(g), 0.25);
  if (f.city[k] > cityR + 1.2 && f.n1[k] > 0.45) {
    // Fields: each has its own crop cycle
    const phase = f.field[k];
    if (phase < 0.15) return SPEC.soil;
    const grow = 0.5 + 0.5 * Math.cos(TAU * (yearF + phase));
    return mixSpec(SPEC.soil, greenVeg(1), clamp(grow * 1.2 - 0.1, 0, 1));
  }
  const greenish = clamp(g * 0.85 + (f.n1[k] - 0.5) * 0.6, 0, 1);
  const base = mixSpec(SPEC.dry, greenVeg(g), greenish);
  return f.n2[k] > 0.82 ? mixSpec(base, SPEC.soil, 0.5) : base;
}

function mixSpec(a, b, t) { return a.map((v, i) => v + (b[i] - v) * t); }

/**
 * Render one frame into a small canvas at the scene's pixel size.
 * cond: { clouds: 0..1 cover, haze: 0..1, cloudSeed }
 */
export function renderFrame(sc, date, view = 'natural', cond = {}) {
  const { W, H, f } = sc;
  const canvas = document.createElement('canvas');
  canvas.width = W; canvas.height = H;
  const ctx = canvas.getContext('2d');
  const img = ctx.createImageData(W, H);
  const d = img.data;
  const yearF = date.getFullYear() + (date - new Date(date.getFullYear(), 0, 1)) / 31557600000;
  const g = season(date);
  const cover = cond.clouds || 0, haze = cond.haze || 0, cs = cond.cloudSeed || 0;
  const shift = cs * 3.7;
  for (let k = 0, p = 0; k < W * H; k++, p += 4) {
    let b = landAt(sc, k, yearF, g);
    const v = 0.9 + 0.12 * sc.f.n2[k] + 0.08 * sc.f.n3[k];
    b = b.map((x) => x * v);
    let cloudA = 0;
    if (cover > 0) {
      const c = fbm(f.x[k] * 0.7 + shift, f.y[k] * 0.7 - shift, sc.seed + 91 + cs, 5);
      cloudA = clamp((c - (1 - cover * 0.75)) * 6, 0, 1);
      const sh = fbm((f.x[k] - 0.12) * 0.7 + shift, (f.y[k] + 0.1) * 0.7 - shift, sc.seed + 91 + cs, 5);
      const shadow = clamp((sh - (1 - cover * 0.75)) * 6, 0, 1) * (1 - cloudA);
      b = b.map((x) => x * (1 - 0.55 * shadow));
    }
    if (haze > 0) b = b.map((x, i) => x + haze * (i < 3 ? 0.07 - i * 0.012 : 0.03));
    if (cloudA > 0) b = b.map((x) => mix(x, 0.62, cloudA));
    let rgb;
    const [bl, gr, rd, ni, sw] = b;
    if (view === 'natural') {
      rgb = [rd, gr, bl].map((x) => 255 * clamp(x / 0.3, 0, 1) ** (1 / 1.25));
    } else if (view === 'infrared') {
      rgb = [ni, rd, gr].map((x) => 255 * clamp(x / 0.45, 0, 1) ** (1 / 1.2));
    } else if (cloudA > 0.5) {
      rgb = [34, 34, 38];
    } else if (view === 'plants') {
      rgb = ramp(GREEN, ((ni - rd) / (ni + rd)) / 0.8);
    } else if (view === 'water') {
      rgb = diverging(SAND, BLUE, (gr - ni) / (gr + ni), 0.6);
    } else {
      rgb = diverging(BLUE, RED, (sw - ni) / (sw + ni), 0.5);
    }
    d[p] = rgb[0]; d[p + 1] = rgb[1]; d[p + 2] = rgb[2]; d[p + 3] = 255;
  }
  ctx.putImageData(img, 0, 0);
  return canvas;
}

/** Draw a small frame scaled into ctx, with the date and the imagery credit stamped on. */
export function drawStamped(ctx, src, w, h, { label, credit, alpha = 1 } = {}) {
  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(src, 0, 0, w, h);
  ctx.restore();
  if (alpha < 1) return;
  stamp(ctx, w, h, label, credit);
}

export function stamp(ctx, w, h, label, credit) {
  const big = Math.max(13, Math.round(w / 30));
  const small = Math.max(10, Math.round(w / 70));
  const pad = Math.round(big * 0.7);
  ctx.save();
  ctx.lineJoin = 'round';
  ctx.fillStyle = '#fff';
  ctx.strokeStyle = 'rgba(0,0,0,.85)';
  if (label) {
    ctx.font = `600 ${big}px "Segoe UI", system-ui, sans-serif`;
    ctx.lineWidth = Math.max(2, big / 7);
    ctx.textBaseline = 'alphabetic';
    ctx.strokeText(label, pad, h - pad);
    ctx.fillText(label, pad, h - pad);
  }
  if (credit) {
    ctx.font = `500 ${small}px "Segoe UI", system-ui, sans-serif`;
    ctx.lineWidth = Math.max(2, small / 5);
    ctx.textAlign = 'right';
    const labelW = label ? (ctx.font = `600 ${big}px "Segoe UI", system-ui, sans-serif`, ctx.measureText(label).width) : 0;
    ctx.font = `500 ${small}px "Segoe UI", system-ui, sans-serif`;
    const creditW = ctx.measureText(credit).width;
    const y = pad + labelW + creditW + 24 > w ? h - pad - big - 6 : h - pad;
    ctx.strokeText(credit, w - pad, y);
    ctx.fillText(credit, w - pad, y);
  }
  ctx.restore();
}

export function drawTitleCard(ctx, src, w, h, title, subtitle) {
  ctx.save();
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(src, 0, 0, w, h);
  ctx.fillStyle = 'rgba(6,8,12,.62)';
  ctx.fillRect(0, 0, w, h);
  const t = Math.max(18, Math.round(Math.min(w, h * 1.6) / 14));
  ctx.fillStyle = '#fff';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.font = `600 ${t}px "Segoe UI Variable Display", "Segoe UI", system-ui, sans-serif`;
  wrapText(ctx, title, w / 2, h / 2 - t * 0.45, w * 0.84, t * 1.15);
  ctx.font = `400 ${Math.round(t * 0.5)}px "Segoe UI", system-ui, sans-serif`;
  ctx.fillStyle = 'rgba(255,255,255,.78)';
  ctx.fillText(subtitle, w / 2, h / 2 + t * 0.75);
  ctx.restore();
}

function wrapText(ctx, text, x, y, maxW, lh) {
  const words = text.split(' ');
  const lines = [];
  let line = '';
  for (const wd of words) {
    const test = line ? line + ' ' + wd : wd;
    if (ctx.measureText(test).width > maxW && line) { lines.push(line); line = wd; } else line = test;
  }
  lines.push(line);
  const y0 = y - ((lines.length - 1) * lh) / 2;
  lines.forEach((l, i) => ctx.fillText(l, x, y0 + i * lh));
}
