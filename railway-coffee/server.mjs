import http from 'node:http';

const MASTER = 'https://coffee.linxei.biz.id/stream/master.m3u?mode=hls';
const COFFEE_ORIGIN = 'https://coffee.linxei.biz.id';
const USER_AGENT =
  'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/151 Safari/537.36';
const VERSION = '2026-12-13-railway-v2';
// Public Coffee catalog snapshot; only the existing FreeWiFi channels, no media or credentials.
const PUBLIC_ROUTES = Object.freeze({
"gd05": [
"0bd2e5dd4035aba5",
true
],
"gd02": [
"c83dfb7743a1410f",
true
],
"nhk_g_tky": [
"5cd2305d56ef2131",
true
],
"gd03": [
"fab5a8563a0267b3",
true
],
"gd04": [
"23d8b4e25a6f10ba",
true
],
"gd08": [
"ec384cfdbd473749",
true
],
"tokyo_mx2": [
"f9f26f7350c663d6",
true
],
"gd06": [
"840140e97a3243df",
true
],
"gd07": [
"965581e11da2d565",
true
],
"gx02": [
"52a60c49c0bc4dc3",
true
],
"kbs": [
"c83e695351b047f5",
true
],
"gx03": [
"b422b4c7a05863bc",
true
],
"gx01": [
"2e25a6fd9a8ea217",
true
],
"gx06": [
"35cd5044be015d72",
true
],
"gx07": [
"f8d0ae8f4a9f2505",
true
],
"gx05": [
"e189785e1eab587c",
true
],
"gx04": [
"745855e8fe9ba780",
true
],
"bs15": [
"2d5cb61006d299a5",
true
],
"bs08": [
"6c5d3401dceb1efc",
true
],
"bs_12": [
"d147fd8898c9d731",
true
],
"bs03": [
"ce52b2d55b93e2e4",
true
],
"bs06": [
"bfb77766d9ed5210",
true
],
"bs02": [
"624d20f229c0159c",
true
],
"bs04": [
"7b44198469a901a9",
true
],
"bs05": [
"603db929e2a8b38c",
true
],
"bs_yoshimoto": [
"178337707d9cf351",
true
],
"bs10": [
"7fd26ec86b5c4a03",
true
],
"bs_11": [
"7d58ed9ab69109a2",
true
],
"bs24": [
"0e53640f79fc4dd0",
true
],
"bs25": [
"07f914b48bd2dd63",
true
],
"bs14": [
"be932d59c3b19e57",
true
],
"bs31": [
"5571adf894100dcd",
true
],
"bs18": [
"60eee95972e05598",
true
],
"bs19": [
"cd8d3298636a0127",
true
],
"bs21": [
"bd9bccde591eb0f6",
true
],
"bs22": [
"d86cd57f625a4f75",
true
],
"bs11": [
"4328f960ec7e52ef",
true
],
"nhk_bs_2": [
"590f192de81ade49",
true
],
"bs01": [
"513ead502e65877a",
true
],
"bs23": [
"fd2c47d4e57fb0ab",
true
],
"bs07": [
"796dadc865b1ed05",
true
],
"bs20": [
"75f6d330a87e4d56",
true
],
"wowow_plus": [
"75d8fbe749ea6e08",
true
],
"bs12": [
"26e279698c47c201",
true
],
"at-x": [
"262833d911029921",
true
],
"action_channel": [
"a9b77d3c43f9a46e",
true
],
"cs24": [
"a017eaa12e1a3585",
true
],
"cs15": [
"d81688ad995d728d",
true
],
"cs16": [
"d16b42b5a448a73e",
true
],
"cs25": [
"3794fa4147bd13db",
true
],
"cs29": [
"c4f4ed58817756a8",
true
],
"dlife": [
"35e2f9fe39fd6eb5",
true
],
"cs08": [
"491703a9057b0db4",
true
],
"cs23": [
"825453b7a73bc2a4",
true
],
"cs22": [
"4ebc8072152dbccd",
true
],
"cs20": [
"d94be6df1df0dee3",
true
],
"fighting_tv_samurai": [
"f7c11b211d77eeb9",
true
],
"cs26": [
"f82d39a470787968",
true
],
"fuji_tv_one": [
"42ec57caed279555",
true
],
"fuji_tv_two": [
"c4c4bd615ce27d73",
true
],
"cs17": [
"223fed14fffe97b0",
true
],
"cs03": [
"e5cf187e76c0f94b",
true
],
"cs09": [
"96cf4d4f5add4e4f",
true
],
"cs05": [
"210f482127572880",
true
],
"cs04": [
"c44980c731bab12c",
true
],
"kbs-world_jp": [
"1c085d1b6e18bd7d",
true
],
"kntv": [
"d994c227d3a32d08",
true
],
"cs13": [
"92a9519460ec338b",
true
],
"cs07": [
"134c81c5c98c51fc",
true
],
"cs19": [
"0f069228dd498f01",
true
],
"cs18": [
"3fe6c921ede2dbac",
true
],
"me-tele_next": [
"2ecae5b7f518cd2f",
true
],
"mnet_jp": [
"e0ba2dc7d817d9fb",
true
],
"cs21": [
"184a558637a619d4",
true
],
"movie_plus": [
"f9c6534636d72609",
true
],
"cs06": [
"ba76f1f12ff40754",
true
],
"music_on_tv": [
"ea80a78bf18cc9b1",
true
],
"mystery_channel": [
"9fd8bc967c2aa861",
true
],
"neco_ch": [
"e562f59fa6e59a55",
true
],
"cs10": [
"80afde0446c250a0",
true
],
"cs02": [
"f9ada5b00b872294",
true
],
"nittele_plus": [
"f34515603e0fbc3e",
true
],
"nouve_para": [
"054f5410076fc5fe",
true
],
"pigoo_nsfw": [
"c8ea632d1d71c529",
true
],
"shogi_channel": [
"e74ae34967be4e7e",
true
],
"cs01": [
"e866e628e934999d",
true
],
"bs26": [
"abc4eb30d984b271",
true
],
"sport_live_plus": [
"d44b80c6fd7a5393",
true
],
"tbs_channel_1": [
"6c345e1c96e179ba",
true
],
"tbs_channel_2": [
"6100de63e89ae75d",
true
],
"cs11": [
"c12f6b58e2ccf877",
true
],
"tv_asahi_channel_1": [
"13bc5b107eea357f",
true
],
"tv_asahi_channel_2": [
"52b448ffd0d363b0",
true
],
"cs12": [
"17001922b30a6a2e",
true
],
"cs28": [
"7a1f14cf99622385",
true
],
"the_cinema": [
"9f60e1f5a3d8304f",
true
],
"cs27": [
"402e4a5939a2ab29",
true
],
"v_paradise_nsfw": [
"b35f4ac6e626dd5c",
true
],
"weather_news": [
"d8152ba6f9833930",
true
]
});
let catalog = null;
let catalogUntil = 0;
let catalogRequest = null;
const PORT = Number(process.env.PORT || 3000);

function setCommonHeaders(res) {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'GET, HEAD, OPTIONS');
  res.setHeader('Cache-Control', 'no-store, max-age=0');
  res.setHeader('Pragma', 'no-cache');
  res.setHeader('X-Coffee-Resolver-Version', VERSION);
}

function sendJson(res, status, value, head = false) {
  res.statusCode = status;
  res.setHeader('Content-Type', 'application/json; charset=utf-8');
  const body = JSON.stringify(value);
  res.end(head ? '' : body);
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
  return (
    entries.find(
      (entry) => normalize(entry.tvgId) === wanted || normalize(entry.title) === wanted,
    ) || null
  );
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
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 12000);
  try {
    const response = await fetch(url, {
      headers: {
        'User-Agent': USER_AGENT,
        Accept: 'application/vnd.apple.mpegurl,application/x-mpegURL,text/plain,*/*',
        Referer: COFFEE_ORIGIN + '/',
        'Cache-Control': 'no-cache, no-store, max-age=0',
        Pragma: 'no-cache',
      },
      cache: 'no-store',
      redirect: 'follow',
      signal: controller.signal,
    });
    const text = await response.text();
    if (!response.ok) {
      const error = new Error('HTTP ' + response.status + ' ' + new URL(url).pathname);
      error.upstreamStatus = response.status;
      throw error;
    }
    return { text, url: response.url || url };
  } finally {
    clearTimeout(timeout);
  }
}

function absolutePlaylist(text, base) {
  return String(text || '')
    .replace(/\r/g, '')
    .split('\n')
    .map((line) => {
      if (!line) return line;
      if (!line.startsWith('#')) return new URL(line, base).toString();
      return line.replace(
        /URI="([^"]+)"/g,
        (_all, uri) => 'URI="' + new URL(uri, base).toString() + '"',
      );
    })
    .join('\n');
}

function isTemporary(error) {
  return error?.upstreamStatus >= 500 ||
    error?.name === 'AbortError' || error?.name === 'TypeError';
}

async function loadCatalog() {
  if (catalog && Date.now() < catalogUntil) return catalog;
  if (catalogRequest) return catalogRequest;
  catalogRequest = (async () => {
    const response = await fetchText(MASTER);
    const entries = parseMaster(response.text);
    if (!response.text.startsWith('#EXTM3U') || !entries.length) {
      throw new Error('invalid upstream catalog');
    }
    catalog = entries;
    catalogUntil = Date.now() + 30000;
    return entries;
  })();
  try {
    return await catalogRequest;
  } finally {
    catalogRequest = null;
  }
}

function publicRoute(selector, start) {
  if (!Object.hasOwn(PUBLIC_ROUTES, selector)) return '';
  const [id, replay] = PUBLIC_ROUTES[selector];
  if (start && !replay) return '';
  const target = new URL('/stream/jp/' + id + '/' +
    (start ? 'replay.m3u8' : 'stream-output.m3u8'), COFFEE_ORIGIN);
  target.searchParams.set('mode', 'hls');
  if (start) target.searchParams.set('start', start);
  return target.href;
}

async function resolvePlaylist(selector, start) {
  let lastError = null;
  for (let attempt = 0; attempt < 2; attempt += 1) {
    try {
      let entries;
      try {
        entries = await loadCatalog();
      } catch (error) {
        if (!isTemporary(error)) throw error;
        const target = publicRoute(selector, start);
        if (target) return { target, mode: start ? 'catchup' : 'live' };
        throw error;
      }
      const entry = selectEntry(entries, selector);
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
      if (!isTemporary(error)) break;
    }
  }
  throw lastError || new Error('Coffee playback unavailable');
}

const server = http.createServer(async (req, res) => {
  setCommonHeaders(res);
  const method = req.method || 'GET';
  const head = method === 'HEAD';

  if (method === 'OPTIONS') {
    res.statusCode = 204;
    return res.end();
  }
  if (method !== 'GET' && method !== 'HEAD') {
    res.statusCode = 405;
    res.setHeader('Allow', 'GET, HEAD, OPTIONS');
    return res.end(head ? '' : 'Method Not Allowed');
  }

  const requestUrl = new URL(req.url || '/', 'http://localhost');
  if (requestUrl.pathname === '/' || requestUrl.pathname === '/health') {
    return sendJson(
      res,
      200,
      { ok: true, resolver: VERSION, strategy: 'dynamic-master+playlist-rewrite' },
      head,
    );
  }
  if (requestUrl.pathname !== '/coffee') {
    return sendJson(res, 404, { ok: false, error: 'not found', resolver: VERSION }, head);
  }

  const selector = String(requestUrl.searchParams.get('ch') || '').trim();
  const startRaw = String(requestUrl.searchParams.get('start') || '').trim();
  const start = startRaw ? normalizeStart(startRaw) : '';
  const probe = requestUrl.searchParams.get('probe') === '1';

  if (!selector || selector.length > 64 || !/^[A-Za-z0-9_.+\-]+$/.test(selector)) {
    return sendJson(
      res,
      400,
      { ok: false, error: 'invalid or missing ch', resolver: VERSION },
      head,
    );
  }
  if (startRaw && !start) {
    return sendJson(res, 400, { ok: false, error: 'invalid start', resolver: VERSION }, head);
  }

  try {
    const result = await resolvePlaylist(selector, start);
    if (result.target) {
      if (probe) {
        return sendJson(res, 200, {
          ok: true, channel: selector, mode: result.mode,
          playlist: 'direct-fallback', resolver: VERSION,
        }, head);
      }
      res.statusCode = 302;
      res.setHeader('Location', result.target);
      res.setHeader('X-Coffee-Channel', selector);
      res.setHeader('X-Coffee-Mode', result.mode);
      return res.end();
    }
    if (probe) {
      return sendJson(
        res,
        200,
        {
          ok: true,
          channel: result.entry.tvgId || selector,
          title: result.entry.title,
          mode: result.mode,
          playlist: 'resolved',
          resolver: VERSION,
        },
        head,
      );
    }
    res.statusCode = 200;
    res.setHeader('Content-Type', 'application/vnd.apple.mpegurl; charset=utf-8');
    res.setHeader('X-Coffee-Channel', result.entry.tvgId || selector);
    res.setHeader('X-Coffee-Mode', result.mode);
    if (head) return res.end();
    const body = result.body.endsWith('\n') ? result.body : result.body + '\n';
    return res.end(body);
  } catch (error) {
    return sendJson(
      res,
      502,
      {
        ok: false,
        error: 'Coffee playback unavailable',
        channel: selector,
        detail: String(error?.message || error),
        resolver: VERSION,
      },
      head,
    );
  }
});

server.listen(PORT, '0.0.0.0', () => {
  console.log(JSON.stringify({ event: 'listening', port: PORT, resolver: VERSION }));
});

