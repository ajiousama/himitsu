const ROOT = 'https://api.github.com/repos/ajiousama/himitsu';
const WORKFLOW = '/actions/workflows/update_tver_live.yml';
const STALE = 15 * 60 * 1000;
const COOLDOWN = 10 * 60 * 1000;
const ACTIVE = ['queued', 'in_progress', 'waiting', 'requested', 'pending'];
const headers = token => ({
  Authorization: 'Bearer ' + token,
  Accept: 'application/vnd.github+json',
  'X-GitHub-Api-Version': '2022-11-28',
  'User-Agent': 'himitsu-tver-watchdog',
  'Cache-Control': 'no-cache'
});
async function api(fetcher, token, path, options = {}) {
  const r = await fetcher(ROOT + path, {
    ...options,
    headers: { ...headers(token), ...options.headers },
    redirect: 'error',
    signal: AbortSignal.timeout(12000)
  });
  if (!r.ok) throw new Error('GitHub HTTP ' + r.status);
  return r;
}
async function status(fetcher, token) {
  const r = await api(fetcher, token, '/contents/tver/live_status.json?ref=main', {
    headers: { Accept: 'application/vnd.github.raw+json' }
  });
  const data = await r.json();
  // Never dispatch on transient authentication, malformed data or future clock.
  if (typeof data.generated_at !== 'string') throw new Error('invalid generated_at');
  const generated = Date.parse(data.generated_at);
  if (!Number.isFinite(generated)) throw new Error('invalid generated_at');
  return generated;
}
async function runs(fetcher, token, query) {
  const r = await api(fetcher, token, WORKFLOW + '/runs?branch=main&per_page=1' + query);
  const data = await r.json();
  if (!Array.isArray(data.workflow_runs) || !Number.isInteger(data.total_count)) {
    throw new Error('invalid workflow run response');
  }
  return data;
}
async function active(fetcher, token) {
  const statuses = await Promise.all(ACTIVE.map(s => runs(fetcher, token, '&status=' + s)));
  return statuses.some(result => result.total_count > 0);
}
export async function check({ fetcher = fetch, token, storage, clock = Date.now }) {
  if (!token) throw new Error('GITHUB_TOKEN secret missing');
  const generated = await status(fetcher, token);
  let now = clock();
  if (generated > now + 60_000) throw new Error('generated_at is in the future');
  if (now - generated < STALE) return 'fresh';
  if (await active(fetcher, token)) return 'active';
  const recent = (await runs(fetcher, token, '')).workflow_runs[0];
  now = clock();
  if (recent) {
    if (recent.status !== 'completed') return 'active';
    const created = Date.parse(recent.created_at);
    if (!Number.isFinite(created)) throw new Error('invalid run creation time');
    if (now - created < COOLDOWN) return 'recent-run';
  }
  const last = await storage.get('last_attempt');
  if (typeof last === 'number' && now - last < COOLDOWN) return 'dispatch-cooldown';
  // Re-read catalogue and active state immediately before requesting a run.
  const latestGenerated = await status(fetcher, token);
  if (latestGenerated > clock() + 60_000) throw new Error('generated_at is in the future');
  if (clock() - latestGenerated < STALE) return 'fresh';
  if (await active(fetcher, token)) return 'active';
  // Persist reservation before POST: a lost response cannot cause a retry storm.
  await storage.put('last_attempt', clock());
  await api(fetcher, token, WORKFLOW + '/dispatches', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ref: 'main' })
  });
  return 'dispatched';
}
export class WatchdogLock {
  constructor(state, env) { this.state = state; this.env = env; this.running = null; }
  async fetch(request) {
    if (request.method !== 'POST') return new Response('not found', { status: 404 });
    if (this.running) return new Response('already-checking');
    this.running = check({ token: this.env.GITHUB_TOKEN, storage: this.state.storage });
    try {
      return new Response(await this.running);
    } catch (error) {
      // Do not log request headers, response body, or credentials.
      console.error('TVer watchdog check failed');
      return new Response('check-failed', { status: 502 });
    } finally {
      this.running = null;
    }
  }
}
export default {
  async scheduled(_event, env, ctx) {
    ctx.waitUntil((async () => {
      const lock = env.WATCHDOG_LOCK.get(env.WATCHDOG_LOCK.idFromName('tver-only'));
      const response = await lock.fetch('https://internal.invalid/check', { method: 'POST' });
      const result = await response.text();
      console.log('TVer watchdog:', result);
      if (!response.ok) throw new Error('TVer watchdog check failed');
    })());
  },
  fetch() { return new Response('not found', { status: 404 }); }
};
