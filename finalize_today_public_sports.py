from pathlib import Path
from datetime import datetime, timezone, timedelta
import json
import re
import xml.etree.ElementTree as ET
from sports_race_time import race_time, END_GRACE_MINUTES, keirin_emergency_cancelled

FREEWIFI = Path('freewifi')
STATUS_JSON = Path('today_public_sports_status.json')
LOCAL_EPG = Path('public_sports_epg_local.xml')
START = '# === TODAY_PUBLIC_SPORTS_START ==='
END = '# === TODAY_PUBLIC_SPORTS_END ==='
JST = timezone(timedelta(hours=9))
LIVE_ONLY_PREFIXES = ('keirin.', 'chihou.', 'auto.')
LIVE_ONLY_END_GRACE_MINUTES = 0
NON_EVENT_WORDS = (
    '本日非開催', '非開催', '開催していません', '開催予定はありません',
    '本日開催なし', '開催なし', '次回開催', 'データ取得準備中',
    '翌日開催予定', '仮時間', '休止中', '休止', '準備中', '現在準備中',
    '本日の開催は終了しました', '開催は終了しました', '開催終了', '終了しました',
)


def parse_xmltv_time(value):
    if not value:
        return None
    m = re.match(r'^(\d{14})\s*([+-]\d{4})?', value.strip())
    if not m:
        return None
    base = datetime.strptime(m.group(1), '%Y%m%d%H%M%S')
    off = m.group(2)
    if off:
        sign = 1 if off[0] == '+' else -1
        tz = timezone(sign * timedelta(hours=int(off[1:3]), minutes=int(off[3:5])))
        return base.replace(tzinfo=tz)
    return base.replace(tzinfo=JST)


def epg_state(text, now, *, meeting_day=None):
    root = ET.fromstring(text)
    meeting_day = meeting_day or now.astimezone(JST).date()
    state = {}
    for p in root.findall('programme'):
        cid = p.get('channel') or ''
        start = parse_xmltv_time(p.get('start'))
        stop = parse_xmltv_time(p.get('stop'))
        race = race_time(p)
        if not cid or not race or race['day'] != meeting_day:
            continue
        title = (p.findtext('title') or '').strip()
        s = state.setdefault(cid, {'last_stop': None, 'next_race': None, 'has_today': True})
        ej = race['stop']
        if s['last_stop'] is None or ej > s['last_stop']:
            s['last_stop'] = ej
        if race['dt'] >= now:
            if s['next_race'] is None or race['dt'] < s['next_race']['_dt']:
                s['next_race'] = {'race': race['race'], 'start': race['start'],
                                  'title': title, '_dt': race['dt']}
    return state


def parse_managed_entries(text):
    m = re.search(re.escape(START) + r'(.*?)' + re.escape(END), text, re.S)
    if not m:
        return [], None
    body = m.group(1)
    lines = body.splitlines()
    entries = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.startswith('#EXTINF:'):
            i += 1
            continue
        block = [line]
        j = i + 1
        while j < len(lines) and not lines[j].startswith('#EXTINF:'):
            if lines[j].strip() and not lines[j].startswith('## '):
                block.append(lines[j])
            j += 1
        mid = re.search(r'tvg-id="([^"]+)"', line)
        if mid:
            name_m = re.search(r'tvg-name="([^"]+)"', line)
            name = name_m.group(1) if name_m else line.rsplit(',', 1)[-1].strip()
            entries.append({'id': mid.group(1), 'name': name, 'block': block})
        i = j
    return entries, m



def sort_key(item):
    phase = {'morning':0,'day':1,'twilight':2,'night':3,'midnight':4,'overnight':5}.get(item.get('mode'), 6)
    nr = item.get('next_race')
    if nr and re.fullmatch(r'\d{2}:\d{2}', nr.get('start', '')):
        h, m = map(int, nr['start'].split(':'))
        return (phase, h * 60 + m, item['name'])
    return (phase, 9999, item['name'])


def main():
    now = datetime.now(JST)
    if not FREEWIFI.exists():
        raise SystemExit('freewifi not found')
    if not LOCAL_EPG.exists() or LOCAL_EPG.stat().st_size == 0:
        raise SystemExit('public_sports_epg_local.xml missing or empty')

    text = FREEWIFI.read_text(encoding='utf-8-sig', errors='replace')
    entries, match = parse_managed_entries(text)
    if match is None:
        print('Today public sports managed block not found')
        return 0

    state = epg_state(LOCAL_EPG.read_text(encoding='utf-8-sig', errors='replace'), now)
    old_status = {}
    if STATUS_JSON.exists():
        try:
            old_status = json.loads(STATUS_JSON.read_text(encoding='utf-8-sig'))
        except Exception:
            old_status = {}
    old_channels = old_status.get('channels') or {}

    kept = []
    removed = []
    channels = {}
    for entry in entries:
        cid = entry['id']
        if keirin_emergency_cancelled(cid, now.date()):
            removed.append((cid, entry['name'], '中止'))
            continue
        s = state.get(cid)
        # Live-only channels leave at the final race programme boundary.
        # Preserve the existing grace for unrelated entries in this block.
        if s and s.get('has_today') and s.get('last_stop'):
            grace = LIVE_ONLY_END_GRACE_MINUTES if cid.startswith(LIVE_ONLY_PREFIXES) else END_GRACE_MINUTES
            remove_after = s['last_stop'] + timedelta(minutes=grace)
            if now >= remove_after:
                removed.append((cid, entry['name'], remove_after.strftime('%H:%M')))
                continue

        nr = None
        if s and s.get('next_race'):
            nr = dict(s['next_race'])
            nr.pop('_dt', None)
        entry['next_race'] = nr
        kept.append(entry)

        meta = dict(old_channels.get(cid) or {})
        meta.setdefault('name', entry['name'])
        entry['mode'] = meta.get('mode', 'day')
        symbol = {'day':'☀️','twilight':'☀️','night':'🌙','midnight':'⭐️','overnight':'⭐️','morning':'🌅'}.get(entry['mode'], '')
        line = entry['block'][0]
        head, label = line.rsplit(',', 1)
        label = re.sub(r'^(?:☀️|🌙|⭐️|🌅)\s*', '', label)
        entry['block'][0] = head + ',' + (symbol + ' ' if symbol else '') + label
        meta['next_race'] = nr
        if nr:
            meta['next_race_text'] = f"次は {nr['race']}R {nr['start']}発走"
        elif s and s.get('has_today'):
            meta['next_race_text'] = '本日の開催は終了しました' if now >= s['last_stop'] else '最終レース進行中'
        channels[cid] = meta

    kept.sort(key=sort_key)

    body = []
    for entry in kept:
        body.extend(entry['block'])
        body.append('')
    payload = '\n'.join(body).rstrip()
    managed = START + '\n## 今日の開催場\n' + payload + ('\n' if payload else '') + END
    text = text[:match.start()] + managed + text[match.end():]
    FREEWIFI.write_text(text.rstrip() + '\n', encoding='utf-8')

    result = dict(old_status)
    result['generated_at'] = now.isoformat()
    result['end_check_at'] = now.isoformat()
    result['end_check_source'] = 'public_sports_epg_local.xml'
    result['end_grace_minutes'] = LIVE_ONLY_END_GRACE_MINUTES
    result['end_check_removed'] = [cid for cid, _, _ in removed]
    result['channels'] = channels
    STATUS_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    print('Final venue end check:', now.strftime('%H:%M JST'))
    print('End check source: public_sports_epg_local.xml')
    print('Removed ended venues:', len(removed))
    for cid, name, stop in removed:
        print(f'  REMOVE {stop} {name} [{cid}]')
    print('Remaining venues:', len(kept))
    print('Order: phase then next race start; unknown times last in phase')
    for entry in kept:
        nr = entry.get('next_race')
        print(f"  {(nr['start'] if nr else '--:--')} {entry['name']}")
    return 0



def expire_only(now=None):
    """Prune confirmed finished non-BOAT venues without any network or other owner writes.

    Do not advance generated_at: that timestamp belongs to fresh acquisition.
    The separate end_check_at records this lightweight publication.
    """
    now = (now or datetime.now(JST)).astimezone(JST)
    status = json.loads(STATUS_JSON.read_text(encoding='utf-8-sig'))
    generated = datetime.fromisoformat(status['generated_at']).astimezone(JST)
    source_day = generated.date()
    age_days = (now.date() - source_day).days
    if age_days not in (0, 1):
        print('Expiry-only: snapshot is not from today or yesterday (JST)')
        return 0
    # Before the next acquisition, the playlist still represents yesterday.
    # Use its meeting date, but compare race deadlines against the real clock.
    # A 24:xx race still belongs to yesterday and must finish before expiry.
    state = epg_state(LOCAL_EPG.read_text(encoding='utf-8-sig'), now, meeting_day=source_day)
    original = FREEWIFI.read_text(encoding='utf-8-sig')
    entries, match = parse_managed_entries(original)
    if match is None:
        raise RuntimeError('Today public sports block missing')
    channels = status.get('channels') or {}
    expired = set()
    for entry in entries:
        cid = entry['id']
        if not cid.startswith(LIVE_ONLY_PREFIXES):
            continue
        # A stale managed playlist entry may be missing from the status JSON.
        # Only a confirmed ended card from the snapshot's meeting day can
        # prove expiry; absence from status is neither proof nor protection.
        if keirin_emergency_cancelled(cid, source_day):
            expired.add(cid)
            continue
        s = state.get(cid)
        if s and s.get('last_stop') and not s.get('next_race') and now >= s['last_stop'] + timedelta(minutes=LIVE_ONLY_END_GRACE_MINUTES):
            expired.add(cid)
    if not expired:
        print('Expiry-only: no confirmed expired venues')
        return 0
    # Only remove the individual M3U entry and its URI; preserve
    # BOAT, JRA, all other sources and ordering byte-for-byte.
    lines = match.group(1).splitlines(keepends=True)
    out = []
    i = 0
    while i < len(lines):
        line = lines[i]
        mid = re.search(r'tvg-id="([^"]+)"', line) if line.startswith('#EXTINF:') else None
        if mid and mid.group(1) in expired:
            j = i + 1
            while j < len(lines) and (not lines[j].strip() or lines[j].startswith(('#EXTVLCOPT:', '#KODIPROP:', '#EXTHTTP:'))):
                j += 1
            if j >= len(lines) or lines[j].lstrip().startswith('#'):
                raise RuntimeError('Expiry-only: malformed venue entry ' + mid.group(1))
            i = j + 1
            continue
        out.append(line)
        i += 1
    body = ''.join(out)
    updated = original[:match.start(1)] + body + original[match.end(1):]
    for cid in expired:
        if re.search(r'tvg-id="' + re.escape(cid) + r'"', body):
            raise RuntimeError('Expiry-only: venue still present ' + cid)
        channels.pop(cid, None)
    status['channels'] = channels
    status['end_check_at'] = now.isoformat()
    status['end_check_source'] = 'public_sports_epg_local.xml (expiry-only)'
    status['end_grace_minutes'] = LIVE_ONLY_END_GRACE_MINUTES
    status['end_check_removed'] = sorted(expired)
    FREEWIFI.write_text(updated, encoding='utf-8')
    STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('Expiry-only removed:', ', '.join(sorted(expired)))
    return 0


if __name__ == '__main__':
    import sys
    raise SystemExit(expire_only() if '--expiry-only' in sys.argv else main())
