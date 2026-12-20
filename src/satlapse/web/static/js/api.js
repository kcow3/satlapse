// Thin JSON client for the local API. Errors carry the server's readable message.

import { lang, t, tr } from './i18n.js';

async function request(method, path, body) {
  const opts = { method, headers: {} };
  if (body !== undefined) {
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(body);
  }
  let r;
  try {
    r = await fetch(path, opts);
  } catch {
    throw new Error(t('satlapse is not responding. Is it still running?'));
  }
  if (r.status === 204) return null;
  const data = await r.json().catch(() => null);
  if (!r.ok) throw new Error(data?.detail ? tr(data.detail) : t('Request failed ({status}).', { status: r.status }));
  return data;
}

export const api = {
  config: () => request('GET', '/api/config'),
  places: () => request('GET', '/api/places'),
  savePlaces: (list) => request('PUT', '/api/places', list),
  estimate: (run) => request('POST', '/api/estimate', run),
  geocode: (q) => request('GET', `/api/geocode?q=${encodeURIComponent(q)}&lang=${lang}`),
  startRun: (run) => request('POST', '/api/runs', run),
  runs: () => request('GET', '/api/runs'),
  run: (id) => request('GET', `/api/runs/${id}`),
  deleteRun: (id) => request('DELETE', `/api/runs/${id}`),
  chooseFrames: (id, include) => request('PATCH', `/api/runs/${id}/frames`, { include }),
  startExport: (id, cfg) => request('POST', `/api/runs/${id}/exports`, cfg),
  startRender: (id, look) => request('POST', `/api/runs/${id}/render`, look), // {view} or {steady}
  deleteExport: (id, name) => request('DELETE', `/api/runs/${id}/exports/${encodeURIComponent(name)}`),
  dropPictures: (id) => request('DELETE', `/api/runs/${id}/pictures`),
  job: () => request('GET', '/api/jobs/current'),
  cancelJob: () => request('POST', '/api/jobs/current/cancel'),

  /** Hand a browser-made MP4 to the server. */
  async uploadExport(id, name, blob) {
    let r;
    try {
      r = await fetch(`/api/runs/${id}/exports/${encodeURIComponent(name)}`, { method: 'PUT', body: blob, headers: { 'Content-Type': 'video/mp4' } });
    } catch {
      throw new Error(t('satlapse is not responding. Is it still running?'));
    }
    const data = await r.json().catch(() => null);
    if (!r.ok) throw new Error(data?.detail ? tr(data.detail) : t('Upload failed ({status}).', { status: r.status }));
    return data;
  },
};
