// Thin JSON client for the local API. Errors carry the server's readable message.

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
    throw new Error('satlapse is not responding. Is it still running?');
  }
  const data = await r.json().catch(() => null);
  if (!r.ok) throw new Error(data?.detail || `Request failed (${r.status}).`);
  return data;
}

export const api = {
  config: () => request('GET', '/api/config'),
  places: () => request('GET', '/api/places'),
  savePlaces: (list) => request('PUT', '/api/places', list),
  estimate: (run) => request('POST', '/api/estimate', run),
  geocode: (q) => request('GET', `/api/geocode?q=${encodeURIComponent(q)}`),
};
