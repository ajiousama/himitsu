"""K-Dreams public, date-qualified race programme fallback (schedule only).
No betting, video, session credentials, or historical card reuse.
"""
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from datetime import date, timedelta
import re
import unicodedata

INDEX = "https://keirin.kdreams.jp/kaisai/{year:04d}/{month:02d}/{day:02d}/"
LINK = re.compile(r'https://keirin\.kdreams\.jp/[a-z0-9_-]+/raceprogram/(\d{2})\d{8}/')
TABLE = re.compile(r'<h4\b[^>]*class=["\'][^"\']*program_table_header[^"\']*["\'][^>]*>(.*?)</h4>(.*?)(?=<h4\b|\Z)',re.I|re.S)


def plain(value):
    return unicodedata.normalize("NFKC",unescape(re.sub(r"<[^>]+>"," ",value or ""))).strip()


def date_matches(s, day):
    m=re.search(r'(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日',plain(s))
    return bool(m and tuple(map(int,m.groups()))==(day.year,day.month,day.day))


def programme_links(source,day,codes):
    heading=re.search(r'<h2\b[^>]*class=["\'][^"\']*raceinfo_contents-title[^"\']*["\'][^>]*>(.*?)</h2>',source or "",re.I|re.S)
    if not heading or not date_matches(heading.group(1),day):
        return {}
    by_code={v:k for k,v in codes.items()}
    out={}
    for m in LINK.finditer(source):
        name=by_code.get(m.group(1))
        if name:
            out.setdefault(name,m.group(0))
    return out


def parse_programme(source, day):
    if not source:
        return None
    candidates=[(h,body) for h,body in TABLE.findall(source) if date_matches(h,day)]
    if len(candidates)!=1:
        return None
    header,body=candidates[0]
    table=re.search(r'<table\b[^>]*>(.*?)</table>',body,re.I|re.S)
    if not table:
        return None
    table=table.group(1)
    if re.search(r'中止|順延|取り止め|取止め|不成立',plain(table)):
        return None
    nos=[int(m) for m in re.findall(r'<th\b[^>]*>\s*(\d{1,2})R\s*</th>',table,re.I)]
    times=re.findall(r'<dt\b[^>]*>\s*発走時間\s*</dt>\s*<dd\b[^>]*>\s*([0-2]?\d:[0-5]\d)\s*</dd>',table,re.I)
    if not 6<=len(nos)<=12 or nos!=list(range(1,len(nos)+1)) or len(times)!=len(nos):
        return None
    stamps=[int(h)*60+int(m) for h,m in (t.split(':') for t in times)]
    if any(x>=1440 for x in stamps) or any(b<=a for a,b in zip(stamps,stamps[1:])):
        return None
    names=[]
    for attrs,value in re.findall(r'<td\b([^>]*class=["\'][^"\']*\bname\b[^"\']*["\'][^>]*)>(.*?)</td>',table,re.I|re.S):
        span=re.search(r'colspan=["\']?(\d+)',attrs,re.I)
        names.extend([plain(value)]*int(span.group(1) if span else 1))
    if len(names)!=len(nos):
        names=['競走']*len(nos)
    event=re.search(r'<p\b[^>]*class=["\'][^"\']*raceinfo_contents-title[^"\']*["\'][^>]*>(.*?)</p>',source,re.I|re.S)
    event_text=plain(event.group(1)) if event else ''
    grade=re.search(r'\b(?:GP|[FG][1-3])\b',event_text)
    day_label=re.search(r'初日|最終日|\d+日目',plain(header))
    return {'grade':grade.group(0) if grade else '', 'event':event_text,
            'meeting_day':day_label.group(0) if day_label else '',
            'races':[{'race':n,'time':t.zfill(5),'name':name or '競走','girls':bool(re.search(r'ガールズ|L級',name))} for n,t,name in zip(nos,times,names)]}


def complete(races):
    return 6<=len(races)<=12 and [x.get('race') for x in races]==list(range(1,len(races)+1))



# Racecard pages include day-specific URLs and explicit start clocks even when
# the multi-day programme table is unavailable or has missing results.
CARD_LINK = re.compile(r'https://keirin\.kdreams\.jp/[a-z0-9_-]+/racecard/(\d{2})(\d{8})(\d{2})00/')
CARD_HEAD = re.compile(r'<h2\b[^>]*class=["\'][^"\']*kaisai-detail_contents-header[^"\']*["\'][^>]*>(.*?)</h2>', re.I|re.S)
CARD_RACE = re.compile(r'<span class="num">(\d{1,2})R</span><span class="name">([^<]*)</span></a>\s*<div class="header">\s*<div class="status cf">(.*?)</dl>',re.I|re.S)
CANCELLED = re.compile(r'中止|順延|取り止め|取止め|不成立')


def racecard_links(source, day, codes):
    heading=re.search(r'<h2\b[^>]*class=["\'][^"\']*raceinfo_contents-title[^"\']*["\'][^>]*>(.*?)</h2>',source or "",re.I|re.S)
    if not heading or not date_matches(heading.group(1),day):
        return {}
    by_code={v:k for k,v in codes.items()}
    out={}
    for m in CARD_LINK.finditer(source):
        name=by_code.get(m.group(1))
        try:
            first=date(int(m[2][:4]),int(m[2][4:6]),int(m[2][6:8]))
            number=int(m[3])
            if not 1<=number<=6 or first+timedelta(days=number-1)!=day:
                continue
        except ValueError:
            continue
        if name:
            out.setdefault(name,m.group(0))
    return out


def parse_racecard(source, day):
    source=source or ''
    header=CARD_HEAD.search(source)
    if not header or not date_matches(header.group(1),day):
        return None
    races=[]
    for n,name,body in CARD_RACE.findall(source):
        if CANCELLED.search(plain(name+' '+body)):
            return None
        clock=re.search(r'<dt>\s*発走\s*</dt>\s*<dd>\s*([0-2]?\d:[0-5]\d)\s*</dd>',body,re.I)
        if not clock:
            return None
        name=plain(name)
        races.append({'race':int(n),'time':clock[1].zfill(5),'name':name or '競走','girls':bool(re.search(r'ガールズ|L級',name))})
    # Require every race header, not just a sequential prefix with clocks.
    headers=re.findall(r'<span class="num">(\d{1,2})R</span><span class="name">',source,re.I)
    if not complete(races) or list(map(int,headers))!=[r['race'] for r in races]:
        return None
    minutes=[int(r['time'][:2])*60+int(r['time'][3:]) for r in races]
    if any(m>=1440 for m in minutes) or any(b<=a for a,b in zip(minutes,minutes[1:])):
        return None
    event=re.search(r'<p\b[^>]*class=["\'][^"\']*raceinfo_contents-title[^"\']*["\'][^>]*>(.*?)</p>',source,re.I|re.S)
    name=plain(event.group(1)) if event else ''
    grade=re.search(r'\b(?:GP|[FG][1-3])\b',name)
    return {'grade':grade.group(0) if grade else '', 'event':name,'meeting_day':'','races':races}


def programme_cancelled(source, day):
    return any(date_matches(h,day) and CANCELLED.search(plain(body))
               for h,body in TABLE.findall(source or ''))


def fetch_cards(day,fetch_text,codes):
    url=INDEX.format(year=day.year,month=day.month,day=day.day)
    index=fetch_text(url,'KEIRIN alternate index',timeout=8)
    links=programme_links(index,day,codes)
    day_links=racecard_links(index,day,codes)
    venues=dict.fromkeys([*links,*day_links])
    def one(venue):
        page=fetch_text(links[venue],f'KEIRIN alternate {venue}',timeout=8) if venue in links else ''
        if programme_cancelled(page,day):
            return venue,None
        parsed=parse_programme(page,day)
        if not parsed and venue in day_links:
            detail=fetch_text(day_links[venue],f'KEIRIN dated racecard {venue}',timeout=8)
            parsed=parse_racecard(detail,day)
        return venue,parsed
    with ThreadPoolExecutor(max_workers=4) as pool:
        cards={venue:card for venue,card in pool.map(one,venues) if card}
    print(f'KEIRIN alternate: dated complete venues={len(cards)}/{len(venues)} races={sum(len(c["races"]) for c in cards.values())}')
    return cards
