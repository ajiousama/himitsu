import { createServer } from 'node:http';
const port = Number(process.env.PORT || 10000);
const deadline = Date.parse('2026-12-13T23:25:00Z');
const endpoint = 'https://coffee.linxei.biz.id/stream/master.m3u?mode=hls';
async function check() {
  if (Date.now()>deadline) return;
  try {
    const response = await fetch(endpoint, { signal: AbortSignal.timeout(8000), redirect: 'manual', cache: 'no-store' });
    if (!response.ok) {
      console.log(JSON.stringify({event:'coffee-catalog',status:response.status}));
      await response.body?.cancel();
      return;
    }
    const reader = response.body.getReader();
    let size = 0;
    const data = [];
    while (true) {
      const {done,value} = await reader.read();
      if (done) break;
      size+=value.length;
      if (size>1024*1024) { await reader.cancel(); throw new Error('large catalog'); }
      data.push(value);
    }
    const body = Buffer.concat(data).toString('utf8');
    console.log(JSON.stringify({event:'coffee-catalog',status:response.status,valid:body.startsWith('#EXTM3U'),entries:(body.match(/^#EXTINF:/gm)||[]).length}));
  } catch (error) {
    console.log(JSON.stringify({event:'coffee-catalog',failure:error?.name||'Error'}));
  }
}
createServer((req,res)=>{res.writeHead(req.url==='/health'?204:404,{'Cache-Control':'no-store'});res.end();})
  .listen(port,'0.0.0.0',()=>{void check();});
