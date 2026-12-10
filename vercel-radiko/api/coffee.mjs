const MASTER = 'https://coffee.linxei.biz.id/stream/master.m3u?mode=hls';
const COFFEE_ORIGIN = 'https://coffee.linxei.biz.id';
const UA =
  'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/151 Safari/537.36';
const VERSION = '2026-12-11-coffee-dynamic-master-v1';

function sendJson(res, status, value) {
  res.statusCode = status;
  res.setHeader('Content-Type', 'application/json; charset=utf-8');
  res.setHeader('Cache-Control', 'no-store, max-age=0');
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.end(JSON.stringify(value));
}

function attr(line, name) {
  const match = String(line || '').match(new RegExp('(?:^|\\s)' + name + '="([^"]*)"'));
  return match ? match[1] : '';
}

function normalize(value) {
  return String(value || '').toLowerCase().replace(/[^a-z0-9]+/g, '');
}

function parseMaster(text) {
  const lines = String(text || '').replace(/\r/g, '').split('\n');
  const entries = [];
  let info = '';
  for (const raw of lines) {
    const line = raw.trim();
    if (line.startsWith('#EXTINF:')) {
      info = line;
      continue;
    }
    if (!info || !line || line.startsWith('#')) continue;
    entries.push({
      tvgId: attr(info, 'tvg-id'),
      title: info.includes(',') ? info.slice(info.lastIndexOf(',') + 1).trim() : '',
      live: new URL(line, MASTER).toString(),
      catchup: attr(info, 'catchup-source'),
    });
    info = '';
  }
  return entries;
}

function selectEntry(entries, selector) {
  const exact = entries.find((entry) => entry.tvgId === selector);
  if (exact) return exact;
  const wanted = normalize(selector);
  return entries.find((entry) => normalize(entry.tvgId) === wanted || normalize(entry.title) === wanted) || null;
}

function normalizeStart(value) {
  const raw = String(value || '').trim();
  if (!/^\d{9,13}$/.test(raw)) return '';
  const number = Number(raw);
  if (!Number.isFinite(number)) return '';
  return String(raw.length >= 13 ? Math.floor(number / 1000) : Math.floor(number));
}

function catchupUrl(template, start) {
  if (!template || !start) return '';
  const replaced = template.replace(/\$\{start\}|\{utc\}|\$\{\(b\)timestamp\}/g, start);
  return new URL(replaced, MASTER).toString();
}

async function fetchText(url) {
  const response = await fetch(url, {
    headers: {
      'User-Agent': UA,
      Accept: 'application/vnd.apple.mpegurl,application/x-mpegURL,text/plain,*/*',
      Referer: COFFEE_ORIGIN + '/',
      'Cache-Control': 'no-cache, no-store, max-age=0',
      Pragma: 'no-cache',
    },
    cache: 'no-store',
    redirect: 'follow',
  });
  const text = await response.text();
  if (!response.ok) throw new Error('HTTP ' + response.status + ' ' + new URL(url).pathname);
  return { text, url: response.url || url };
}

function absolutePlaylist(text, base) {
  return String(text || '')
    .replace(/\r/g, '')
    .split('\n')
    .map((line) => {
      if (!line) return line;
      if (!line.startsWith('#')) return new URL(line, base).toString();
      return line.replace(/URI="([^"]+)"/g, (_all, uri) => 'URI="' + new URL(uri, base).toString() + '"');
    })
    .join('\n');
}

async function resolvePlaylist(selector, start) {
  let lastError = null;
  for (let attempt = 0; attempt < 2; attempt += 1) {
    try {
      const master = await fetchText(MASTER + '&_=' + Date.now() + '-' + attempt);
      const entry = selectEntry(parseMaster(master.text), selector);
      if (!entry) throw new Error('channel not found');
      const upstream = start ? catchupUrl(entry.catchup, start) : entry.live;
      if (!upstream) throw new Error(start ? 'catch-up unavailable' : 'live unavailable');
      const playlist = await fetchText(upstream);
      if (!playlist.text.startsWith('#EXTM3U')) throw new Error('invalid upstream playlist');
      return {
        body: absolutePlaylist(playlist.text, playlist.url),
        entry,
        mode: start ? 'catchup' : 'live',
      };
    } catch (error) {
      lastError = error;
    }
  }
  throw lastError || new Error('Coffee playback unavailable');
}

export default async function handler(req, res) {
  res.setHeader('X-Coffee-Resolver-Version', VERSION);
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Cache-Control', 'no-store, max-age=0');
  res.setHeader('Pragma', 'no-cache');

  if (req.method === 'OPTIONS') {
    res.statusCode = 204;
    res.setHeader('Allow', 'GET, HEAD, OPTIONS');
    return res.end();
  }
  if (req.method !== 'GET' && req.method !== 'HEAD') {
    res.statusCode = 405;
    res.setHeader('Allow', 'GET, HEAD, OPTIONS');
    return res.end('Method Not Allowed');
  }

  if (String(req.query?.health || '') === '1') {
    return sendJson(res, 200, { ok: true, resolver: VERSION, strategy: 'dynamic-master+playlist-rewrite' });
  }

  const selector = String(req.query?.ch || '').trim();
  const startRaw = String(req.query?.start || '').trim();
  const start = startRaw ? normalizeStart(startRaw) : '';
  const probe = String(req.query?.probe || '') === '1';

  if (!selector || selector.length > 64 || !/^[A-Za-z0-9_.+\-]+$/.test(selector)) {
    return sendJson(res, 400, { ok: false, error: 'invalid or missing ch', resolver: VERSION });
  }
  if (startRaw && !start) {
    return sendJson(res, 400, { ok: false, error: 'invalid start', resolver: VERSION });
  }

  try {
    const result = await resolvePlaylist(selector, start);
    if (probe) {
      return sendJson(res, 200, {
        ok: true,
        channel: selector,
        title: result.entry.title,
        mode: result.mode,
        playlist: 'resolved',
        resolver: VERSION,
      });
    }
    res.statusCode = 200;
    res.setHeader('Content-Type', 'application/vnd.apple.mpegurl; charset=utf-8');
    res.setHeader('X-Coffee-Channel', result.entry.tvgId || selector);
    res.setHeader('X-Coffee-Mode', result.mode);
    if (req.method === 'HEAD') return res.end();
    return res.end(result.body.endsWith('\n') ? result.body : result.body + '\n');
  } catch (error) {
    return sendJson(res, 502, {
      ok: false,
      error: 'Coffee playback unavailable',
      channel: selector,
      detail: String(error?.message || error),
      resolver: VERSION,
    });
  }
}
