#!/usr/bin/env python3
"""Check a saved VOD1 playlist. Requires Python 3.9+ and ffmpeg on PATH.

Usage: python scripts/check_vod1_playback.py VOD1
Writes a separate .checked.m3u and a CSV with per-entry results. Never edits
the input. Green means a frame and audio samples decoded in THIS run.
Historical green changes to yellow if today's test could not confirm it.
A 403, timeout, unsupported stream, or short sample is not proof of failure.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
import datetime
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from threading import BoundedSemaphore, Lock
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

HEADER = re.compile(r'^(#EXTINF:(?:[^",\r\n]|"[^"\r\n]*")*,)([^\r\n]*)(\r?\n)?$')
ID = re.compile(r'tvg-(?:id|title)="([^"]*)"', re.I)
MARK = re.compile(r'^[🟢🟡][\uFE0F]?\s*')
HOST = re.compile(r'(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}', re.I)
LOCK = Lock()
LIMITS = defaultdict(lambda: BoundedSemaphore(2))
MAX_MANIFEST = 512 * 1024
SAMPLE = 2 * 1024 * 1024

def address(url):
    p = urlsplit(url)
    if (p.scheme not in ('https', 'http') or p.username or p.password
            or not HOST.fullmatch(p.hostname or '')
            or (p.hostname or '').lower().endswith(('.localhost','.local','.internal','.test'))):
        raise ValueError('not_public_http')
    return p.hostname.lower()

class Redirect(HTTPRedirectHandler):
    max_redirections = 3
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        address(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def download(url, seconds, limit, segment=False):
    host = address(url)
    with LOCK:
        sem = LIMITS[host]
    headers = {'User-Agent':'Mozilla/5.0', 'Accept':'*/*'}
    if segment:
        headers['Range'] = f'bytes=0-{min(limit,SAMPLE)-1}'
    with sem, build_opener(Redirect).open(Request(url,headers=headers), timeout=seconds) as r:
        return r.read(limit), r.geturl()

def plays(sample, ffmpeg):
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / 'sample.bin'
        p.write_bytes(sample)
        # Decode locally: input is a small media sample; no playlist/network
        # access by the decoder. Both mapped streams are required.
        cmd = [ffmpeg, '-nostdin', '-v', 'error', '-xerror',
               '-protocol_whitelist', 'file,pipe', '-f', 'mpegts', '-i', str(p),
               '-map', '0:v:0', '-map', '0:a:0', '-t', '1',
               '-f', 'framecrc', '-']
        r = subprocess.run(cmd,capture_output=True,timeout=7,check=False)
    data = r.stdout.decode('utf-8', errors='replace')
    return (r.returncode == 0 and re.search(r'^0,', data, re.M)
            and re.search(r'^1,', data, re.M))

def probe(url, seconds, ffmpeg):
    stage = 'manifest'
    try:
        for _ in range(4):
            b, base = download(url, seconds, MAX_MANIFEST)
            body = b.decode('utf-8-sig', errors='replace').lstrip()
            if not body.startswith('#EXTM3U'):
                return ('unknown','not_hls')
            if re.search(r'^#EXT-X-KEY:.*METHOD=(?!NONE(?:,|$))',body,re.M):
                return ('unknown','encrypted')
            locations = [s.strip() for s in body.splitlines()
                         if s.strip() and not s.lstrip().startswith('#')]
            if not locations:
                return ('unknown','empty_manifest')
            if not re.search(r'^#EXTINF:',body,re.M):
                url = urljoin(base, locations[0])
                continue
            if re.search(r'^#EXT-X-(MAP|BYTERANGE):',body,re.M):
                return ('unknown','fragmented_or_byterange')
            stage = 'segment'
            for location in locations[:2]:
                sample, _ = download(urljoin(base, location),seconds,SAMPLE,segment=True)
                if sample[:1] != b'\x47':
                    continue
                stage = 'decode'
                if plays(sample, ffmpeg):
                    return ('ok','video_and_audio_decoded')
            return ('unknown','sample_not_confirmed')
        return ('unknown','nested_manifest')
    except HTTPError as e:
        return ('unavailable' if e.code in (404,410) else 'unknown',f'{stage}_http_{e.code}')
    except (TimeoutError, subprocess.TimeoutExpired):
        return ('unknown',f'{stage}_timeout')
    except URLError as e:
        return ('unknown',f'{stage}_timeout' if 'timed out' in str(e).lower() else f'{stage}_network')
    except (OSError, ValueError):
        return ('unknown',f'{stage}_error')

def entries(lines):
    found = []
    pending = None
    for i, line in enumerate(lines):
        if line.lstrip().startswith('#EXTINF:'):
            m = HEADER.fullmatch(line)
            pending = (i,m) if m else None
        elif pending and line.strip() and not line.lstrip().startswith('#'):
            n,m = pending
            code = ID.search(m.group(1))
            found.append((n,code.group(1) if code else '',line.strip()))
            pending = None
    return found

def rewrite(lines, found, results):
    output = lines[:]
    for i, _, url in found:
        m = HEADER.fullmatch(lines[i])
        state, _ = results[url]
        base = m.group(2)
        if state == 'ok':
            title = '🟢' + MARK.sub('',base,count=1)
        elif base.startswith('🟢'):
            title = '🟡' + MARK.sub('',base,count=1)
        else:
            continue
        output[i] = m.group(1)+title+(m.group(3) or '')
    return output

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('playlist', type=Path)
    ap.add_argument('--workers', type=int, default=10, choices=range(1,15), metavar='1..14')
    ap.add_argument('--timeout', type=int, default=7, choices=range(2,21), metavar='2..20')
    ap.add_argument('--prefix', type=Path)
    args=ap.parse_args()
    ffmpeg=shutil.which('ffmpeg')
    if not ffmpeg:
        ap.error('ffmpeg is required on PATH')
    raw=args.playlist.read_bytes()
    bom=raw.startswith(b'\xef\xbb\xbf')
    lines=raw.decode('utf-8-sig').splitlines(keepends=True)
    if not lines or not lines[0].startswith('#EXTM3U'):
        ap.error('not an M3U playlist')
    found=entries(lines)
    if not found or len(found)!=sum(l.startswith('#EXTINF:') for l in lines):
        ap.error('unexpected entry structure; refusing to mark')
    prefix=args.prefix or args.playlist.with_name(args.playlist.name+'.checked')
    out=Path(str(prefix)+'.m3u')
    report=Path(str(prefix)+'.csv')
    if args.playlist.resolve() in (out.resolve(),report.resolve()):
        ap.error('output would overwrite input')
    urls=list(dict.fromkeys(url for _,_,url in found))
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results=dict(zip(urls,pool.map(lambda u:probe(u,args.timeout,ffmpeg), urls)))
    checked=datetime.datetime.now(datetime.timezone.utc).isoformat()
    source_sha=hashlib.sha256(raw).hexdigest()
    with report.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(['checked_utc','source_sha256','entry_line','code','result','detail'])
        for i,code,u in found:
            w.writerow([checked,source_sha,i+1,code,*results[u]])
    out.write_bytes((b'\xef\xbb\xbf' if bom else b'')+''.join(rewrite(lines,found,results)).encode())
    print(dict(Counter(results[u][0] for _,_,u in found)))
    print(dict(Counter(results[u][1] for _,_,u in found)))
    print(f'input_sha256={source_sha}; entries={len(found)}; urls={len(urls)}')
    print(f'{out} {report}')
if __name__=='__main__':
    main()
