import http from 'node:http';

const MASTER = 'https://coffee.linxei.biz.id/stream/master.m3u';
const CATALOG_MIRROR = 'https://raw.githubusercontent.com/ajiousama/himitsu/main/railway-coffee/catalog.current.json';
const COFFEE_ORIGIN = 'https://coffee.linxei.biz.id';
const USER_AGENT =
  'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/151 Safari/537.36';
const VERSION = '2026-12-15-actions-mirror-v2';
// Public Coffee catalog snapshot; only the existing FreeWiFi channels, no media or credentials.
const PUBLIC_ROUTES = Object.freeze({
"gd05":[
"ccb4d6f018d4adf0",
true
],
"gd02":[
"96d1ac0ba2f65752",
true
],
"nhk_g_tky":[
"67525ab91edb5b5c",
true
],
"gd03":[
"10d5f2f3f2e9bea6",
true
],
"gd04":[
"ed7c6408c9592c9f",
true
],
"gd08":[
"7f0bff6167deee84",
true
],
"tokyo_mx2":[
"b7f4fc146c7aadbb",
true
],
"gd06":[
"66b416d130badc82",
true
],
"gd07":[
"ffc5ddb54e8ca630",
true
],
"gx02":[
"d57abe4b79298316",
true
],
"kbs":[
"c6ad1dc384856220",
true
],
"gx03":[
"a511e49652227a61",
true
],
"gx01":[
"991c8702c245c52a",
true
],
"gx06":[
"384b012ff45d43c7",
true
],
"gx07":[
"632decd110a4f450",
true
],
"gx05":[
"7b0812ee28c1f0a1",
true
],
"gx04":[
"0f0034d7d2d921a5",
true
],
"bs15":[
"ee3ea722df719bf0",
true
],
"bs08":[
"05dbce91e701b721",
true
],
"bs_12":[
"dbc827e460b6115c",
true
],
"bs03":[
"df8d0347f47b83d9",
true
],
"bs06":[
"ecbd0c8419873c55",
true
],
"bs02":[
"a7f9d0c34f8981c1",
true
],
"bs04":[
"bbf8e12931652164",
true
],
"bs05":[
"12424e497919d1d1",
true
],
"bs_yoshimoto":[
"c63dea2005d3217c",
true
],
"bs10":[
"b08983354657bcd6",
true
],
"bs_11":[
"e42636ee5f9aea57",
true
],
"bs24":[
"981d86152b8d2595",
true
],
"bs25":[
"39b23e5d99144ab6",
true
],
"bs14":[
"80fba29d931df2ea",
true
],
"bs31":[
"0ada5ba8b15b50a8",
true
],
"bs18":[
"2f1d9263444d716d",
true
],
"bs19":[
"4c14e4c2e181ef9a",
true
],
"bs21":[
"26e08c52fb6b835b",
true
],
"bs22":[
"d6db89ef952f69a0",
true
],
"bs11":[
"667929f7bfd10bb2",
true
],
"nhk_bs_2":[
"ebe2cb9192b29584",
true
],
"bs01":[
"7253f1b54504d4df",
true
],
"bs23":[
"1e310dc32d39c06e",
true
],
"bs07":[
"e3caec0a2bb7bc50",
true
],
"bs20":[
"33f95fd1c432973b",
true
],
"wowow_plus":[
"5c8d5f80a7b1a33d",
true
],
"bs12":[
"c3c019f3bf8fff8c",
true
],
"at-x":[
"17c35465b84a2c2c",
true
],
"action_channel":[
"74d1da717f4a8c83",
true
],
"cs24":[
"0a7528e2f42004d0",
true
],
"cs15":[
"df9dd3f2941c2ae8",
true
],
"cs16":[
"01d58d8f848a8af3",
true
],
"cs25":[
"ef4a18cb92d24e7e",
true
],
"cs29":[
"fdc73bb0c218705d",
true
],
"dlife":[
"dcdf192fc51ba460",
true
],
"cs08":[
"46bf81f648003049",
true
],
"cs23":[
"eaff3968e7d6e219",
true
],
"cs22":[
"04252e223278ffa8",
true
],
"cs20":[
"0b0510882b324c36",
true
],
"fighting_tv_samurai":[
"f2e15fac926ccd94",
true
],
"cs26":[
"88711d3b58cec49d",
true
],
"fuji_tv_one":[
"98cba179c7b02e00",
true
],
"fuji_tv_two":[
"837272c06e12efe6",
true
],
"cs17":[
"a3166cf123e3faf5",
true
],
"cs03":[
"b4b5f3addba1248e",
true
],
"cs09":[
"bcd3932261e5e312",
true
],
"cs05":[
"bbb7270ffb94a2a5",
true
],
"cs04":[
"1d2980a81f050971",
true
],
"kbs-world_jp":[
"115ebab6d904a638",
true
],
"kntv":[
"c04925c1316a623d",
true
],
"cs13":[
"0a1e97851e172d4e",
true
],
"cs07":[
"accb1c55d3a2ea21",
true
],
"cs19":[
"abe432b31091cc8c",
true
],
"cs18":[
"98c6c902db2d33f1",
true
],
"me-tele_next":[
"faaa811020b80772",
true
],
"mnet_jp":[
"9cd7618e5856381e",
true
],
"cs21":[
"be823e94d277bde9",
true
],
"movie_plus":[
"deb6a33ebedeecc4",
true
],
"cs06":[
"60aedaffcac5ab69",
true
],
"music_on_tv":[
"f500d1e7b97903dc",
true
],
"mystery_channel":[
"3f573f8e46022bec",
true
],
"neco_ch":[
"3b423f4e816e3300",
true
],
"cs10":[
"18b6da85847084c5",
true
],
"cs02":[
"f2032c5383ca8929",
true
],
"nittele_plus":[
"23af603a1e519ff3",
true
],
"nouve_para":[
"927f2bd259aa4a33",
true
],
"pigoo_nsfw":[
"099f2ad1e52de4e4",
true
],
"shogi_channel":[
"747abb0bb9f8d2b3",
true
],
"cs01":[
"2ed8cc1cff4c4a58",
true
],
"bs26":[
"5ed3804df9bbbb1c",
true
],
"sport_live_plus":[
"4543adcd66622706",
true
],
"tbs_channel_1":[
"35d80d4305cb959f",
true
],
"tbs_channel_2":[
"0438514070ab3898",
true
],
"cs11":[
"de6fc3056239c98a",
true
],
"tv_asahi_channel_1":[
"4a401bb719be4722",
true
],
"tv_asahi_channel_2":[
"d38ac8dbf4b8c6f5",
true
],
"cs12":[
"343813eccbcd14c3",
true
],
"cs28":[
"e47c53115f67f2d0",
true
],
"the_cinema":[
"c56527c8aae0c512",
true
],
"cs27":[
"80e311fe015ecae4",
true
],
"v_paradise_nsfw":[
"a19b6559643ccb01",
true
],
"weather_news":[
"58ebab831d689c75",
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

async function fetchText(url, catalog = false) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 12000);
  try {
    const response = await fetch(url, {
      headers: catalog ? {
        'User-Agent': USER_AGENT,
        Accept: '*/*',
        'Accept-Language': 'ja,en-US;q=0.9,en;q=0.8',
        'Cache-Control': 'no-cache',
        Pragma: 'no-cache',
      } : {
        'User-Agent': USER_AGENT,
        Accept: 'application/vnd.apple.mpegurl,application/x-mpegURL,text/plain,*/*',
        Referer: COFFEE_ORIGIN + '/',
        'Cache-Control': 'no-cache, no-store, max-age=0',
        Pragma: 'no-cache',
      },
      cache: catalog ? 'default' : 'no-store',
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

async function loadCatalog(force = false) {
  if (!force && catalog && Date.now() < catalogUntil) return catalog;
  if (catalogRequest) return catalogRequest;
  catalogRequest = (async () => {
    let mirrorError = null;
    try {
      const mirror = new URL(CATALOG_MIRROR);
      mirror.searchParams.set('v', String(Math.floor(Date.now() / 300000)));
      const response = await fetchText(mirror.href, true);
      const payload = JSON.parse(response.text);
      const entries = Array.isArray(payload?.entries) ? payload.entries : [];
      if (payload?.version !== 1 || entries.length < 80) {
        throw new Error('invalid mirrored catalog');
      }
      const required = ['gd04', 'bs14', 'fuji_tv_one', 'fuji_tv_two', 'nouve_para', 'pigoo_nsfw'];
      if (required.some((id) => !entries.some((entry) => entry?.tvgId === id))) {
        throw new Error('mirrored catalog missing required channels');
      }
      const changed = JSON.stringify(entries) !== JSON.stringify(catalog || []);
      catalog = entries;
      catalogUntil = Date.now() + 300000;
      console.log(JSON.stringify({
        event: changed ? 'catalog-updated' : 'catalog-unchanged',
        entries: entries.length,
        source: 'github-actions-mirror',
        sha256: payload.sha256 || '',
      }));
      return entries;
    } catch (error) {
      mirrorError = error;
      console.warn(JSON.stringify({
        event: 'catalog-mirror-failed',
        status: error?.upstreamStatus || null,
        name: error?.name || '',
        error: String(error?.message || error),
      }));
    }

    try {
      const response = await fetchText(MASTER, true);
      const entries = parseMaster(response.text);
      if (!response.text.startsWith('#EXTM3U') || entries.length < 80) {
        throw new Error('invalid upstream catalog');
      }
      catalog = entries;
      catalogUntil = Date.now() + 300000;
      console.log(JSON.stringify({
        event: 'catalog-updated',
        entries: entries.length,
        source: 'direct-master',
      }));
      return entries;
    } catch (error) {
      console.warn(JSON.stringify({
        event: 'catalog-fetch-failed',
        status: error?.upstreamStatus || null,
        name: error?.name || '',
        error: String(error?.message || error),
        mirrorError: String(mirrorError?.message || mirrorError || ''),
      }));
      if (catalog && catalog.length) {
        catalogUntil = Date.now() + 60000;
        console.warn(JSON.stringify({
          event: 'catalog-stale-fallback',
          entries: catalog.length,
          error: String(error?.message || error),
        }));
        return catalog;
      }
      throw error;
    }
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
        entries = await loadCatalog(attempt > 0);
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
      { ok: true, resolver: VERSION, strategy: 'github-actions-mirror+stale-cache+playlist-rewrite', catalogEntries: catalog?.length || 0 },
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


