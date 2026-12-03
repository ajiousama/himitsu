import re, json
from pathlib import Path
import xml.etree.ElementTree as ET
from collections import Counter
media = re.compile(r'youtube\.com|youtu\.be|googlevideo\.com|youtube-nocookie\.com|kana-iptv-fresh|tvg-id="(?:youtube\.|yt_)', re.I)
ids = re.compile(r'^(?:youtube\.|yt_)',re.I)
markers = re.compile(r'^# === (?:KANA_TUBE_MANAGED|GENERAL_YOUTUBE_MANAGED|JRA_OFFICIAL_YOUTUBE)_(?:START|END) ===\s*$|^## YouTube\s*$',re.I)
def own_lines(text):
 lines=text.splitlines(keepends=True)
 i=0
 while i<len(lines):
  first=i
  if lines[i].startswith('#EXTINF:'):
   i+=1
   while i<len(lines) and not lines[i].startswith(('#EXTINF:','##','# ===')):
    i+=1
  else:i+=1
  yield ''.join(lines[first:i])
def is_ours(stanza): return bool(media.search(stanza)) and stanza.startswith('#EXTINF:')
for name in ('freewifi','mataka'):
 path=Path(name); old=path.read_bytes().decode('utf-8')
 parts=list(own_lines(old))
 new=''.join(p for p in parts if not is_ours(p) and not markers.fullmatch(p))
 assert not media.search(new),name
 assert Counter(p.strip() for p in own_lines(new) if p.startswith('#EXTINF:'))==Counter(p.strip() for p in parts if p.startswith('#EXTINF:') and not is_ours(p)),name
 path.write_bytes(new.encode('utf-8'))
 print(name, sum(is_ours(x) for x in parts),'removed')
for name in ('guides.xml','public_sports_epg_local.xml','iptvm3u_epg.xml','apps/iptvm3u/iptvm3u_epg.xml'):
 path=Path(name); old=path.read_bytes()
 nodes=re.compile(rb'(?:^[ \t]*)?<(channel|programme)\b(?=[^>]*\s(?:id|channel)=["\x27](?:youtube\.|yt_))[^>]*(?:/\s*>|>.*?</\1\s*>)(?:[ \t]*\r?\n)?',re.I|re.S|re.M)
 new,n=nodes.subn(b'',old)
 before=ET.fromstring(old); after=ET.fromstring(new)
 def owned(el):return el.tag in ('channel','programme') and ids.match(el.get('id',el.get('channel','')))
 assert n==sum(bool(owned(x)) for x in before),name
 assert not any(owned(x) for x in after),name
 assert len(before)-len(after)==n,name
 if n:path.write_bytes(new)
 print(name,n,'removed')
p=Path('epg_coverage.txt')
if p.is_file():
 p.write_text(''.join(l for l in p.read_text().splitlines(keepends=True) if not re.search(r'youtube\.|\byt_|かなチューブ',l,re.I)))
p=Path('freewifi_check_result.json')
if p.is_file() and media.search(p.read_text()):
 # This is a generated diagnostic snapshot; the existing checker republishes it.
 p.unlink()
