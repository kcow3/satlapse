// Box geometry, mirroring satlapse/area.py so the map and the server agree.

export const ASPECTS = { '16:9': 16 / 9, '1:1': 1, '9:16': 9 / 16 };
const KM_PER_DEG = 111.32;

export const heightKm = (a) => a.width_km / ASPECTS[a.aspect];

export function bbox(a) {
  const dLat = heightKm(a) / 2 / KM_PER_DEG;
  const dLon = a.width_km / 2 / (KM_PER_DEG * Math.cos((a.lat * Math.PI) / 180));
  return { west: a.lon - dLon, south: a.lat - dLat, east: a.lon + dLon, north: a.lat + dLat };
}

/**
 * This box in Esri's World Imagery Wayback, opened on its two-date swipe. Only a link: Esri's terms
 * do not let satlapse load or save those pictures itself.
 */
export function waybackUrl(a) {
  const longKm = Math.max(a.width_km, heightKm(a));
  const metresPerPixel = (longKm * 1000) / 900; // the long side about 900 px
  const zoom = Math.floor(Math.log2((156543.03 * Math.cos((a.lat * Math.PI) / 180)) / metresPerPixel));
  return `https://livingatlas.arcgis.com/wayback/#mapCenter=${a.lon.toFixed(5)},${a.lat.toFixed(5)},${Math.min(19, zoom)}&mode=swipe`;
}

export const pixels = (a, res) => [Math.round((a.width_km * 1000) / res), Math.round((heightKm(a) * 1000) / res)];

export function utmZone(a) {
  const z = Math.min(60, Math.max(1, Math.floor((a.lon + 180) / 6) + 1));
  return `${z}${a.lat >= 0 ? 'N' : 'S'}`;
}

/** Clamp a width so the box stays within the size limits for its aspect. */
export function clampWidth(width, aspect, limits) {
  const r = ASPECTS[aspect];
  const maxW = r >= 1 ? limits.max_side_km : limits.max_side_km * r;
  const minW = r >= 1 ? limits.min_side_km * r : limits.min_side_km;
  return Math.max(minW, Math.min(maxW, width));
}

/** Distance in km between two points (small-distance approximation). */
export function distKm(a, b) {
  const dy = (a.lat - b.lat) * KM_PER_DEG;
  const dx = (a.lon - b.lon) * KM_PER_DEG * Math.cos((((a.lat + b.lat) / 2) * Math.PI) / 180);
  return Math.hypot(dx, dy);
}
