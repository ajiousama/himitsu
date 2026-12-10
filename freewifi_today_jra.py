from pathlib import Path
from datetime import datetime, timezone, timedelta
import html as html_lib
import json, re, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

FREEWIFI=Path('freewifi'); VERIFIED=Path('verified_daily_status.json'); STATUS=Path('today_jra_status.json'); LOCAL_EPG=Path('public_sports_epg_local.xml'); GUIDES=Path('guides.xml')
JST=timezone(timedelta(hours=9)); START='# === TODAY_JRA_START ==='; END='# === TODAY_JRA_END ==='; GROUP='今日の開催場'
RAW='https://raw.githubusercontent.com/ajiousama/himitsu/main'
LOGO=RAW+'/logos/public_sports/jra_quality'
GCH_LOCAL_LOGO='https://raw.githubusercontent.com/ajiousama/himitsu/main/logos/public_sports/jra_quality'
SOURCES={
 'jra.gch':('グリーンチャンネル MAIN','gchmain_master.m3u8','gchmain_LQ.m3u8','main_hq.webp','main_lq.webp'),
 'jra.east':('JRA EAST WEB3','gch_east_master.m3u8','gch_east_LQ.m3u8','east_hq.webp','east_lq.webp'),
 'jra.west':('JRA WEST WEB4','gch_west_master.m3u8','gch_west_LQ.m3u8','west_hq.webp','west_lq.webp'),
 'jra.hokkaido':('JRA LOCAL WEB5','gch_hokkaido_master.m3u8','gch_hokkaido_LQ.m3u8','local_hq.webp','local_lq.webp'),
}
QUALITY_IDS={f'{base}.{q}' if base!='jra.hokkaido' else f'jra.local.{q}' for base in SOURCES for q in ('hq','lq')}
# Keep sinori with the JRA-managed GCH rows, not a separate persistent section.
GCH_SINORI_ID='グリーンチャンネル_jp'
GCH_SINORI_NAME='グリーンチャンネル（sinori）'
GCH_SINORI_URL='https://ri.shinori.my.id/pxx.php?shk_cid=bs14'
GCH_SINORI_LOGO=LOGO+'/sinori.webp'
GCH_DIRECT_LOGO=LOGO+'/direct.webp'
GCH_COFFEE_LOGO=LOGO+'/coffee.webp'
GCH_COFFEE_NAME='GCH（coffee）'
GCH_COFFEE_ID='jra.gch.hq'
GCH_COFFEE_SOURCE=Path('cafeaulait.m3u')

def coffee_archive_attrs(inf):
 return ' '.join(m.group(0) for m in re.finditer(r'\b(?:catchup|catchup-days|catchup-source)="[^"]+"',inf))

def coffee_entry(name):
 lines=GCH_COFFEE_SOURCE.read_text(encoding='utf-8-sig').splitlines()
 matches=[(line,lines[i+1].strip()) for i,line in enumerate(lines[:-1]) if line.startswith('#EXTINF:') and line.rsplit(',',1)[-1].strip()==name]
 if len(matches)!=1 or not coffee_archive_attrs(matches[0][0]):
  raise SystemExit('Coffee archive metadata missing: '+name)
 return matches[0]

COFFEE_EXTRA_NAMES=["☕Fuji TV ONE（coffee）","☕Fuji TV TWO（coffee）","☕Nouvelle Paradise（coffee）","☕Pigoo NSFW（coffee）"]

def gch_coffee_url():
 lines=GCH_COFFEE_SOURCE.read_text(encoding='utf-8-sig').splitlines()
 matches=[lines[i+1].strip() for i,line in enumerate(lines[:-1])
          if line.startswith('#EXTINF:') and line.rsplit(',',1)[-1].strip()=='☕Green Channel（coffee）']
 if len(matches)!=1 or not re.fullmatch(r'https://coffee\.linxei\.biz\.id/stream/jp/green_channel/stream-output\.m3u8(?:\?[^\s]*)?',matches[0]):
  raise SystemExit('Coffee GCH source missing or unexpected')
 return matches[0]

# Additional viewing routes; programme EPG remains tied to jra.gch.hq.
GCH_PROVIDER_BACKUPS=(
 ('GCH（5002直）', 'http://67.215.237.218:5002/bs14.m3u8?gid=bs14&token=guoziyun&channel=zhongying&uin=159413&ts=0&sign=&playseek=0'),
)
LEGACY_FREE_IDS={'jra.official','jra.gch.free'}
JRA_RACE_IDS={'jra.east','jra.west','jra.hokkaido'}
FIXED_VISIBLE_SOURCES={'jra.gch'}  # No regional channel is permanently visible.
GCH_SITEMAP_URL='https://www.greenchannel.jp/sitemap.html'
GCH_LOCAL_URL='https://www.greenchannel.jp/program/racing-chihoukeiba-chukei.html'


GCH_TRIGGER_RE = re.compile(r'(?:海外競馬中継|地方競馬中継)', re.I)

def gch_special_broadcasts_today(now):
 events=[]
 if not GUIDES.exists(): return events
 try:
  root=ET.parse(GUIDES).getroot()
 except Exception:
  return events

 # Find the actual Green Channel EPG channel IDs from channel/display-name,
 # instead of assuming one hard-coded XMLTV id.
 gch_ids=set()
 for ch in root.findall('channel'):
  cid=str(ch.get('id') or '')
  names=' '.join((x.text or '') for x in ch.findall('display-name'))
  # Generated HQ/LQ mirrors must never become the trigger source themselves.
  if cid.startswith('jra.gch.'):
   continue
  if 'グリーンチャンネル' in names or 'グリーンチャンネル' in cid:
   gch_ids.add(cid)

 date_prefix=now.strftime('%Y%m%d')
 for p in root.findall('programme'):
  if str(p.get('channel') or '') not in gch_ids: continue
  start=str(p.get('start') or '')
  if not start.startswith(date_prefix): continue
  title=(p.findtext('title') or '').strip()
  desc=(p.findtext('desc') or '').strip()
  if GCH_TRIGGER_RE.search(' '.join((title,desc))):
   events.append({'channel':p.get('channel'),'title':title,'start':start})
 return events



def _gch_web_text(url,timeout=12):
 req=urllib.request.Request(url,headers={'User-Agent':'FreeWiFi-GCH-Fallback/1.0','Accept':'text/html,*/*;q=0.8','Cache-Control':'no-cache'})
 with urllib.request.urlopen(req,timeout=timeout) as r:
  return r.read().decode(r.headers.get_content_charset() or 'utf-8','replace')

def _gch_visible(raw):
 raw=re.sub(r'(?is)<(?:script|style)\b.*?</(?:script|style)>',' ',raw)
 raw=re.sub(r'(?s)<[^>]+>',' ',raw)
 return ' '.join(html_lib.unescape(raw).split())

def _gch_page_title(raw):
 m=re.search(r'(?is)<h[12][^>]*>(.*?)</h[12]>',raw)
 return _gch_visible(m.group(1)) if m else ''

def _gch_page_is_today(raw,now):
 text=_gch_visible(raw)
 m=re.search(r'放送時間\s*(.*?)(?:出演者|番組内容|新着情報|アクセスランキング)',text,re.S)
 seg=m.group(1) if m else ''
 return any(int(mo)==now.month and int(day)==now.day for mo,day in re.findall(r'(\d{1,2})月\s*(\d{1,2})日',seg))

def gch_official_fallback(now):
 events=[]; pages=[(GCH_LOCAL_URL,'グリーンチャンネル地方競馬中継')]
 try:
  sitemap=_gch_web_text(GCH_SITEMAP_URL)
  for href,inner in re.findall(r'(?is)<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',sitemap):
   title=_gch_visible(inner)
   if '中継' not in title or '中央競馬全レース中継' in title or '中央競馬パドック中継' in title: continue
   url=urllib.parse.urljoin(GCH_SITEMAP_URL,href)
   if 'greenchannel.jp/program/' in url: pages.append((url,title))
 except Exception:
  pass
 seen=set()
 for url,hint in pages:
  if url in seen or len(seen)>=14: continue
  seen.add(url)
  try:
   raw=_gch_web_text(url); text=_gch_visible(raw); title=_gch_page_title(raw) or hint
   kind='local' if ('地方競馬' in title and '中継' in title) else 'overseas' if ('海外競馬' in text and '中継' in title) else None
   if kind and _gch_page_is_today(raw,now): events.append({'kind':kind,'title':title,'url':url})
  except Exception:
   continue
 return events

def strip(text):
 text=re.sub(re.escape(START)+r'.*?'+re.escape(END)+r'\n?','',text,flags=re.S)
 lines=text.splitlines(); out=[]; i=0
 while i<len(lines):
  line=lines[i]; m=re.search(r'tvg-id="([^"]+)"',line) if line.startswith('#EXTINF:') else None
  if m and (m.group(1) in SOURCES or m.group(1) in QUALITY_IDS or m.group(1) in LEGACY_FREE_IDS or m.group(1)==GCH_SINORI_ID):
   i+=1
   while i<len(lines) and not lines[i].startswith(('#EXTINF:','## ','# ===')): i+=1
   continue
  out.append(line); i+=1
 return '\n'.join(out).rstrip()+'\n'

def regional_end_times(now):
 ends={}
 try: root=ET.parse(LOCAL_EPG).getroot()
 except (OSError,ET.ParseError): return ends
 for cid in JRA_RACE_IDS:
  rows=[]
  for p in root.findall('programme'):
   if p.get('channel')!=cid: continue
   try:
    start=datetime.strptime(p.get('start',''),'%Y%m%d%H%M%S %z').astimezone(JST)
    stop=datetime.strptime(p.get('stop',''),'%Y%m%d%H%M%S %z').astimezone(JST)
   except ValueError: continue
   if start.date()!=now.date() or stop<=start: continue
   rows.append((start,stop,p.findtext('title') or '',p.findtext('desc') or ''))
  finals=[b for a,b,t,d in rows if re.match(r'^【(?:１２|12)[ＲR]】',t) and d.startswith('JRA ') and '発走予定:' in d]
  if not finals: continue
  last=max(finals)
  if any(b>last and d.startswith('JRA ') and '発走予定:' in d for a,b,t,d in rows): continue
  notices=[b for a,b,t,d in rows if a==last and t.strip()=='本日の開催は終了しました']
  ends[cid]=max(notices) if notices else last+timedelta(minutes=45)
 return ends

def regional_visibility(now,reported):
 ends=regional_end_times(now)
 try:
  old=json.loads(STATUS.read_text(encoding='utf-8-sig'))
  for cid,value in (old.get('regional_end_at') or {}).items():
   stop=datetime.fromisoformat(value).astimezone(JST)
   if cid in JRA_RACE_IDS and stop.date()==now.date() and cid not in ends: ends[cid]=stop
 except (OSError,ValueError,TypeError): pass
 if not reported: return set(),ends
 for cid in JRA_RACE_IDS-set(reported):
  if cid not in ends and set(reported)<=set(ends):
   ends[cid]=max(ends[x] for x in reported)
 return {cid for cid in JRA_RACE_IDS if cid not in ends or now<ends[cid]},ends

def main():
 now=datetime.now(JST); reported=[]; gch_special=gch_special_broadcasts_today(now)
 try:
  cfg=json.loads(VERIFIED.read_text(encoding='utf-8-sig'))
  if cfg.get('date')==now.date().isoformat(): reported=[x for x in cfg.get('jra_active_ids',[]) if x in SOURCES]
 except Exception: pass
 race_active=[x for x in dict.fromkeys(reported) if x != 'jra.gch']
 jra_race_day=any(x in JRA_RACE_IDS for x in race_active)
 # Regional HQ routes expire at their confirmed race-day closing times.
 # Keep the actual meeting IDs separately for programme/venue metadata.
 # MAIN HQ, direct and Coffee are always visible.
 # EAST/WEST/LOCAL HQ are visible only on verified JRA race dates.
 official_fallback=[]
 regional_active,regional_ends=regional_visibility(now,race_active)
 active=['jra.gch']+[x for x in SOURCES if x in regional_active]
 base=strip(FREEWIFI.read_text(encoding='utf-8-sig',errors='replace')); rows=[]; exposed=[]
 for source in active:
  for filename in SOURCES[source][1:2]:
   if not Path(filename).is_file():
    raise SystemExit(f'Local JRA source missing: {filename}')
 for source in active:
  if source=='jra.gch':
   # MAIN HQ, independent 5002 direct, Coffee catchup.
   rows += [f'#EXTINF:-1 tvg-id="jra.gch.hq" tvg-name="GCH MAIN HQ" tvg-logo="{LOGO}/main_hq.webp" group-title="{GROUP}",GCH MAIN HQ',f'{RAW}/gchmain_master.m3u8','']
   for backup_label, backup_url in GCH_PROVIDER_BACKUPS:
    rows += [f'#EXTINF:-1 tvg-id="jra.gch.hq" tvg-name="{backup_label}" tvg-logo="{GCH_DIRECT_LOGO}" group-title="{GROUP}",{backup_label}',backup_url,'']
   rows += [f'#EXTINF:-1 tvg-id="{GCH_COFFEE_ID}" tvg-name="{GCH_COFFEE_NAME}" tvg-logo="{GCH_COFFEE_LOGO}" group-title="{GROUP}" {coffee_archive_attrs(coffee_entry("☕Green Channel（coffee）")[0])},{GCH_COFFEE_NAME}',gch_coffee_url(),'']
  name,hq,lq,hqlogo,lqlogo=SOURCES[source]
  outbase='jra.local' if source=='jra.hokkaido' else source
  for q,stream,logo in (() if source=='jra.gch' else (('hq',hq,hqlogo),)):
   cid=f'{outbase}.{q}'; label=f'{name} {q.upper()}'
   logo_url=LOGO+'/'+logo
   rows += [f'#EXTINF:-1 tvg-id="{cid}" tvg-name="{label}" tvg-logo="{logo_url}" group-title="{GROUP}",{label}',f'{RAW}/{stream}','']
   exposed.append(cid)

 for coffee_name in COFFEE_EXTRA_NAMES:
  inf,url=coffee_entry(coffee_name)
  rows += [re.sub(r'group-title="[^"]*"', 'group-title="Coffee"', inf, count=1),url,'']
 managed=START+'\n## 本日の開催場（JRA / ajiousama HQ）\n'+'\n'.join(rows).rstrip()+('\n' if rows else '')+END
 text=base.rstrip()+'\n\n'+managed+'\n'
 FREEWIFI.write_text(text.rstrip()+'\n',encoding='utf-8')
 STATUS.write_text(json.dumps({'generated_at':now.isoformat(),'active_count':len(active),'active_ids':active,'fixed_visible_ids':sorted(FIXED_VISIBLE_SOURCES),'race_active_ids':race_active,'active_labels':[SOURCES[x][0] for x in active],'exposed_quality_ids':exposed,'gch_special_broadcasts':gch_special,'gch_official_broadcasts':official_fallback,'jra_race_day':jra_race_day,'regional_end_at':{cid:t.isoformat() for cid,t in regional_ends.items()},'gch_reason':('MAIN three routes always visible; regional channels until scheduled race-day close' if jra_race_day else 'MAIN three routes always visible; regional channels hidden'),'channels':{x:{'active':x in active,'source':'ajiousama HQ canonical'} for x in SOURCES}},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print('JRA ajiousama HQ active:',exposed)
if __name__=='__main__': main()
