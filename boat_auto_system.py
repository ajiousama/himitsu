#!/usr/bin/env python3
from __future__ import annotations

"""BOAT Auto v4 (v3 status schema retained for existing consumers).

One self-contained updater owns today's BOAT schedule, current-day stream cache,
FreeWiFi playlist block, BOAT EPG overlay and alert state. The playlist hides a
venue at the final race's EPG stop; historical EPG guidance remains separate.
"""

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, time, timedelta, timezone
import json
import html
from pathlib import Path
import re
import time as time_module
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import boat_playback
from sports_race_time import END_GRACE_MINUTES, BOAT_MODE_LABEL, boat_mode


FREEWIFI = Path("freewifi")
STATUS = Path("today_boat_status.json")
STATE = Path("boat_auto_state.json")
ALERT = Path("boat_auto_alert.json")
LOCAL_EPG = Path("public_sports_epg_local.xml")
GUIDES = Path("guides.xml")

START = "# === TODAY_BOAT_START ==="
END = "# === TODAY_BOAT_END ==="
PUBLIC_START = "# === TODAY_PUBLIC_SPORTS_START ==="
PUBLIC_END = "# === TODAY_PUBLIC_SPORTS_END ==="
GROUP = "今日の開催場"

JST = timezone(timedelta(hours=9))
ACQUIRE_LEAD_MINUTES = 150
ALERT_LEAD_MINUTES = 30
CANCELLATION_LEAD_MINUTES = 180
OFFICIAL_SCHEDULE_INTERVAL_SECONDS = 300
OFFICIAL_RESULT_INTERVAL_SECONDS = 300
OFFICIAL_METADATA_TIMEOUT = 24
OFFICIAL_RESULT_BACKUP = "https://race-guide-api-production.up.railway.app/data.json"
OFFICIAL_NOTICE_SNAPSHOT = Path("boat_official_notice.json")
_OFFICIAL_METADATA_CACHE = {}
_OFFICIAL_METADATA_FAILURES = set()
RACE_SWITCH_MINUTES = 3
PLAYLIST_RETENTION_POLICY = "当日の映像・音声の初回再生確認後に一覧へ追加。開始前は非表示、開始済みの一時不調は復旧待ち。最終R締切3分後（最終EPG枠終了）に一覧から非表示。前日URLは使用しない。"
INTERMISSION_MIN_GAP_MINUTES = 60
REVERIFY_ALERT_LEAD_MINUTES = 15
SCHEDULE_API = "https://boatraceopenapi.github.io/api/v1/{year}/{ymd}.json"
SCHEDULE_TODAY_API = "https://boatraceopenapi.github.io/api/v1/today.json"
SEED_API = "https://himitsu-six.vercel.app/api/boat-seed?venue={jcd}"
STREAM_SETTING_API = "https://front.player.boatrace-cdn.jp/setting/live/{code}/setting.json"
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1"
RAW_BASE = "https://raw.githubusercontent.com/ajiousama/himitsu/main"
LOGO_PROXY = "https://images.weserv.nl/?url=raw.githubusercontent.com/ajiousama/himitsu/main"
WAITING_URL = RAW_BASE + "/boat/waiting.m3u8"

def waiting_url(jcd):
    return f"{WAITING_URL}?venue={jcd}"

def is_waiting_url(url):
    return any(url == waiting_url(jcd) for jcd in VENUES)
FULLWIDTH = str.maketrans("0123456789", "０１２３４５６７８９")


VENUES = {
    "01": ("桐生", "boat.kiryu", "boat_kiryu.png"),
    "02": ("戸田", "boat.toda", "boat_toda.png"),
    "03": ("江戸川", "boat.edogawa", "boat_edogawa.png"),
    "04": ("平和島", "boat.heiwajima", "boat_heiwajima.png"),
    "05": ("多摩川", "boat.tamagawa", "boat_tamagawa.png"),
    "06": ("浜名湖", "boat.hamanako", "boat_hamanako.png"),
    "07": ("蒲郡", "boat.gamagori", "boat_gamagori.png"),
    "08": ("常滑", "boat.tokoname", "boat_tokoname.png"),
    "09": ("津", "boat.tsu", "boat_tsu.png"),
    "10": ("三国", "boat.mikuni", "boat_mikuni.png"),
    "11": ("びわこ", "boat.biwako", "boat_biwako.png"),
    "12": ("住之江", "boat.suminoe", "boat_suminoe.png"),
    "13": ("尼崎", "boat.amagasaki", "boat_amagasaki.png"),
    "14": ("鳴門", "boat.naruto", "boat_naruto.png"),
    "15": ("丸亀", "boat.marugame", "boat_marugame.png"),
    "16": ("児島", "boat.kojima", "boat_kojima.png"),
    "17": ("宮島", "boat.miyajima", "boat_miyajima.png"),
    "18": ("徳山", "boat.tokuyama", "boat_tokuyama.png"),
    "19": ("下関", "boat.shimonoseki", "boat_shimonoseki.png"),
    "20": ("若松", "boat.wakamatsu", "boat_wakamatsu.png"),
    "21": ("芦屋", "boat.ashiya", "boat_ashiya.png"),
    "22": ("福岡", "boat.fukuoka", "boat_fukuoka.png"),
    "23": ("唐津", "boat.karatsu", "boat_karatsu.png"),
    "24": ("大村", "boat.omura", "boat_omura.png"),
}
MODE_LABEL = BOAT_MODE_LABEL
MODE_ICON = {"morning": "🌅", "day": "☀️", "night": "🌙", "midnight": "⭐"}
MODE_ORDER = {"morning": 0, "day": 1, "night": 2, "midnight": 3}


def now_jst() -> datetime:
    return datetime.now(JST)


def json_read(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def json_write(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def request_json(url: str, timeout: int = 18, attempts: int = 3) -> dict:
    error = None
    for attempt in range(1, attempts + 1):
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": UA,
                "Accept": "application/json,*/*",
                "Cache-Control": "no-cache, no-store",
                "Pragma": "no-cache",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8", "replace"))
        except Exception as exc:
            error = exc
            if attempt < attempts:
                time_module.sleep(0.4 * attempt)
    raise RuntimeError(f"{type(error).__name__}: {error}")


def parse_race_datetime(value: object, day: date) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = datetime.strptime(text[:19], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=JST)
    else:
        parsed = parsed.astimezone(JST)
    return parsed if parsed.date() == day else None


def cards_from_snapshot(data: dict, day: date) -> dict[str, list[dict]]:
    stadiums = (((data or {}).get("programs") or {}).get("stadiums") or {})
    cards: dict[str, list[dict]] = {}
    for raw_code, stadium in stadiums.items():
        try:
            jcd = f"{int(raw_code):02d}"
        except (TypeError, ValueError):
            continue
        if jcd not in VENUES:
            continue
        races = []
        for raw_number, race in ((stadium or {}).get("races") or {}).items():
            race = race or {}
            try:
                number = int(race.get("race_number") or raw_number)
            except (TypeError, ValueError):
                continue
            if not 1 <= number <= 12:
                continue
            start = parse_race_datetime(race.get("closed_at"), day)
            if start is None:
                continue
            subtitle = str(race.get("subtitle") or race.get("title") or "ボートレース").strip()
            races.append({"race": number, "start": start, "name": subtitle, "meeting_title": str(race.get("title") or "")})
        races.sort(key=lambda item: item["race"])
        if [r['race'] for r in races] == list(range(1, 13)) and all(a['start'] < b['start'] for a, b in zip(races, races[1:])):
            cards[jcd] = races
    return cards


def schedule_not_published_error(exc: Exception) -> bool:
    """Return True only for the provider's normal 'not published yet' 404."""
    text = str(exc)
    return "HTTP Error 404" in text or "404: Not Found" in text


def fetch_cards(day: date) -> dict[str, list[dict]]:
    # Right after JST midnight the dated GitHub Pages snapshot can briefly be 404
    # even though the API's rolling today.json is already available. Prefer the
    # dated immutable snapshot, then fall back to today.json for the actual JST day.
    url = SCHEDULE_API.format(year=day.strftime("%Y"), ymd=day.strftime("%Y%m%d"))
    try:
        return cards_from_snapshot(request_json(url), day)
    except RuntimeError as dated_error:
        if day != now_jst().date():
            raise
        try:
            cards = cards_from_snapshot(request_json(SCHEDULE_TODAY_API), day)
            if cards:
                print(f"BOAT AUTO schedule fallback: today.json ({len(cards)} venues)")
                return cards
        except RuntimeError as today_error:
            raise RuntimeError(f"dated={dated_error}; today={today_error}") from today_error
        raise dated_error


def cached_cards(state: dict, day: date) -> dict:
    if state.get('date') != day.isoformat():
        return {}
    cards = {}
    for item in (state.get('venues') or {}).values():
        try:
            races = [{'race': int(r['race']),
                      'start': datetime.combine(day, time.fromisoformat(r['start']), tzinfo=JST),
                      'name': r.get('name') or 'ボートレース', 'meeting_title': r.get('meeting_title') or '',
                      **({'official_status': r['official_status']} if r.get('official_status') else {})} for r in item['races']]
            if races and item['jcd'] in VENUES:
                cards[item['jcd']] = races
        except (ValueError, KeyError, TypeError):
            continue
    return cards


def read_official_text(url: str) -> str:
    """Public race-date metadata only; use a separate timeout from video probes."""
    if url in _OFFICIAL_METADATA_CACHE:
        return _OFFICIAL_METADATA_CACHE[url]
    if url in _OFFICIAL_METADATA_FAILURES:
        raise RuntimeError('official metadata unavailable this cycle')
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != 'https' or parsed.hostname not in ('www.boatrace.jp', 'boatrace.jp'):
        raise ValueError('not the official race metadata host')
    if parsed.path not in ('/owpc/pc/race/index', '/owpc/pc/race/raceindex', '/owpc/pc/race/resultlist'):
        raise ValueError('not a permitted metadata page')
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'text/html', 'Cache-Control': 'no-cache'})
    try:
        with urllib.request.urlopen(req, timeout=OFFICIAL_METADATA_TIMEOUT) as response:
            body = response.read(2_000_001)
    except Exception:
        _OFFICIAL_METADATA_FAILURES.add(url)
        raise
    if len(body) > 2_000_000:
        raise ValueError('oversized race metadata')
    source = body.decode('utf-8', 'replace')
    if 'システムエラー' in source[:5000]:
        raise ValueError('official metadata temporarily unavailable')
    _OFFICIAL_METADATA_CACHE[url] = source
    return source


def read_official_index(day: date) -> str:
    # Both hostnames serve the ordinary public BOAT RACE index.
    ymd = day.strftime('%Y%m%d')
    try:
        return read_official_text(f'https://www.boatrace.jp/owpc/pc/race/index?hd={ymd}')
    except (OSError, ValueError, RuntimeError):
        return read_official_text(f'https://boatrace.jp/owpc/pc/race/index?hd={ymd}')


def parse_official_index_cancellations(source: str, day: date) -> dict:
    """The official index explicitly labels whole cards or 3R-and-later
    cancellations in the status cell. Do not infer cancellations from changes
    in the timetable or unverified text, or from another date's notice.
    """
    found = {}
    valid = set()
    for block in re.findall(r'<tbody\b[^>]*>(.*?)</tbody>', source, re.I | re.S):
        links = re.findall(r'href=["\']([^"\']*?/race/raceindex\?[^"\']+)["\']', block, re.I)
        if not links:
            continue
        qs = urllib.parse.parse_qs(urllib.parse.urlsplit(html.unescape(links[0])).query)
        jcd = (qs.get('jcd') or [''])[0]
        if qs.get('hd') != [day.strftime('%Y%m%d')] or jcd not in VENUES or jcd in valid:
            continue
        valid.add(jcd)
        cells = re.findall(r'<td\b([^>]*)>(.*?)</td>', block, re.I | re.S)
        status = next((''.join(html.unescape(re.sub('<[^>]+>', ' ', v)).split()) for attrs, v in cells if re.search(r'colspan=["\']3["\']', attrs)), '')
        normalized = __import__('unicodedata').normalize('NFKC', status)
        m = re.fullmatch(r'(?:(1[0-2]|[1-9])R以降)?中止(?:順延|打ち切り|打切り)?', normalized)
        if m:
            start = int(m[1] or 1)
            found[jcd] = {str(n): 'closed_prior' if n < start else 'cancelled' for n in range(1, 13)}
    if not valid:
        raise ValueError('official race index date/venue information unavailable')
    return found


def parse_result_backup(data: dict, now: datetime) -> dict:
    """Existing race-guide API is a metadata fallback, not a stream source.
    Only fresh, same-date, explicitly decided rows can supplement the direct
    official source; unknown/old values never turn into cancellations.
    """
    if data.get('date') != now.date().isoformat():
        raise ValueError('race-guide backup wrong date')
    stamp = datetime.fromisoformat(str(data.get('updated_at_iso') or ''))
    if stamp.tzinfo is None or not timedelta(0) <= now-stamp <= timedelta(minutes=12):
        raise ValueError('race-guide racing data stale')
    if not (data.get('source_status') or {}).get('gamble', {}).get('ok'):
        raise ValueError('race-guide racing source unavailable')
    result = {}
    for venue in data.get('boats') or []:
        code = str(venue.get('code') or '').zfill(2)
        if code not in VENUES or venue.get('name') != VENUES[code][0]:
            continue
        rows = venue.get('races') or []
        try:
            numbers = [int(row['race']) for row in rows]
        except (KeyError, ValueError, TypeError):
            continue
        if sorted(numbers) != list(range(1, 13)):
            continue
        result[code] = {str(n): ('cancelled' if r.get('status') == '中止' else 'confirmed')
                        for n, r in zip(numbers, rows) if r.get('status') in ('中止', '確定')}
    return result


def verified_notice_snapshot(day: date) -> dict:
    """Date-scoped, manually verified official facts while the network is
    unavailable. This file cannot apply to another date or infer new outcomes.
    """
    data = json_read(OFFICIAL_NOTICE_SNAPSHOT)
    if data.get('date') != day.isoformat():
        return {}
    result = {}
    for jcd, item in (data.get('venues') or {}).items():
        if jcd not in VENUES:
            continue
        expected = f'https://www.boatrace.jp/owpc/pc/race/resultlist?hd={day:%Y%m%d}&jcd={jcd}'
        if item.get('source') != expected:
            continue
        statuses = item.get('races') or {}
        if set(statuses) == {str(n) for n in range(1, 13)} and all(x in ('confirmed', 'cancelled') for x in statuses.values()):
            result[jcd] = statuses
    return result


def official_cards(day: date) -> dict:
    base = 'https://www.boatrace.jp/owpc/pc/race/'
    def read_card(url, stage):
        try:
            return read_official_text(url)
        except Exception as exc:
            raise RuntimeError(f'{stage}: {type(exc).__name__}') from exc
    source = read_official_index(day)
    if f"https://boatrace.jp/owpc/pc/race/index?hd={day:%Y%m%d}" in _OFFICIAL_METADATA_CACHE:
        base = "https://boatrace.jp/owpc/pc/race/"
    codes = sorted(set(re.findall(r'(?:[?&]|&amp;)jcd=(\d{2})', source)) & set(VENUES))
    if not codes:
        raise ValueError('official venue index empty')
    def get(code):
        source = read_card(f'{base}raceindex?hd={day:%Y%m%d}&jcd={code}', f'venue {code}')
        text = re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', source)))
        times = dict(re.findall(r'(?<!\d)(1[0-2]|[1-9])R\s+([0-2][0-9]:[0-5][0-9])', text))
        meeting_title = ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', h)) for h in re.findall(r'<h2\b[^>]*>(.*?)</h2>', source, re.I | re.S))
        races = [{'race': int(n), 'start': datetime.combine(day, time.fromisoformat(t), tzinfo=JST),
                  'name': 'ボートレース（公式締切予定時刻）', 'meeting_title': meeting_title} for n, t in times.items()]
        races.sort(key=lambda r: r['race'])
        if [r['race'] for r in races] != list(range(1, 13)) or not all(a['start'] < b['start'] for a, b in zip(races, races[1:])):
            raise ValueError(f'official incomplete or unordered race card: {code}')
        return code, races
    cards = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(get, code): code for code in codes}
        for future in as_completed(futures):
            try:
                code, races = future.result()
                cards[code] = races
            except Exception as exc:
                print(f'BOAT AUTO official card check deferred: {futures[future]} {type(exc).__name__}')
    if not cards:
        raise ValueError('no complete official venue cards')
    return cards


def load_schedule(now: datetime, state: dict) -> tuple[dict, str, list]:
    cached = cached_cards(state, now.date())
    checked = str(state.get('schedule_checked_at') or '')
    try:
        recent = (now - datetime.fromisoformat(checked)).total_seconds() < OFFICIAL_SCHEDULE_INTERVAL_SECONDS
    except ValueError:
        recent = False
    if cached and recent:
        return cached, checked, [w for w in (state.get('schedule_warnings') or []) if w.startswith(('official_cards:', 'fetch_cards:')) or '場が消失' in w]
    errors = []
    # Official race cards are authoritative; the JSON mirror provides redundancy.
    for provider_name, provider in (('official_cards', official_cards), ('fetch_cards', fetch_cards)):
        try:
            cards = provider(now.date())
            if not cards:
                raise ValueError('empty schedule')
            if cached.keys() - cards.keys():
                errors.append('開催表から場が消失したため当日確認済みの開催表を保持')
            return ({**cards, **cached} if provider_name == "fetch_cards" and cached else {**cached, **cards}), now.isoformat(), errors
        except Exception as exc:
            suffix = ' HTTP Error 404' if schedule_not_published_error(exc) else ''
            detail = f' ({str(exc)[:120]})' if provider_name == 'official_cards' else ''
            errors.append(f'{provider_name}: {type(exc).__name__}{suffix}{detail}')
    if cached:
        return cached, checked, errors
    raise RuntimeError(' / '.join(errors))


def parse_official_results(source: str, day: date, jcd: str) -> dict[int, str]:
    """Read only the official result list's first full payout table.
    Verify every returned race link matches the requested venue and date;
    absent races are pending, not errors. No stream acquisition or inference from a clock gap.
    """
    for table in re.findall(r'<table\b[^>]*>(.*?)</table>', source, re.I | re.S):
        if '払戻金' not in table or '組合わせ' not in table:
            continue
        rows = {}
        for row in re.findall(r'<tr\b[^>]*>(.*?)</tr>', table, re.I | re.S):
            cells = re.findall(r'<td\b[^>]*>(.*?)</td>', row, re.I | re.S)
            if not cells:
                continue
            m = re.search(r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>\s*(1[0-2]|[1-9])R\s*</a>', cells[0], re.I)
            if not m:
                continue
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(html.unescape(m[1])).query)
            n = int(m[2])
            if query.get('hd') != [day.strftime('%Y%m%d')] or query.get('jcd') != [jcd] or query.get('rno') != [str(n)] or n in rows:
                raise ValueError('wrong day/venue or duplicate official result row')
            text = ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', row)).split())
            if re.search(r'レース\s*中止', text):
                rows[n] = 'cancelled'
            elif re.search(r'(?:¥|￥|円)\s*[0-9,]+|[0-9,]+\s*円|不成立', text):
                rows[n] = 'confirmed'
            else:
                rows[n] = 'pending'
        if rows:
            return {n: rows.get(n, 'pending') for n in range(1, 13)}
    # Before 1R there is a valid venue/date page without a result table. Those
    # are pending results, not a failed network request. Confirm real title and
    # same-date/venue race links; a generic error page never qualifies.
    heading = re.search(r'<title[^>]*>(.*?)</title>', source, re.I | re.S)
    if heading and '結果一覧' in heading[1] and 'オフィシャルウェブサイト' in heading[1]:
        for link in re.findall(r'href=["\']([^"\']+)["\']', source, re.I):
            parsed = urllib.parse.urlsplit(html.unescape(link))
            qs = urllib.parse.parse_qs(parsed.query)
            if '/owpc/pc/race/' in parsed.path and qs.get('hd') == [day.strftime('%Y%m%d')] and qs.get('jcd') == [jcd]:
                return {n: 'pending' for n in range(1, 13)}
    raise ValueError('official result page not recognized')


def refresh_official_results(now: datetime, cards: dict, previous_state: dict) -> tuple[dict, dict, list]:
    """Poll active-day official result metadata in parallel every five minutes.
    A failure cannot clear known same-day cancellations/results. Transactional
    per-venue publication permits a single unavailable page without blocking all.
    """
    same_day = previous_state.get('date') == now.date().isoformat()
    old = previous_state.get('official_race_results') if same_day else {}
    checked = previous_state.get('official_results_checked_at') if same_day else {}
    records = dict(old or {})
    checks = dict(checked or {})
    warnings = []
    def due(jcd, races):
        if not races or now < races[0]['start'] - timedelta(minutes=CANCELLATION_LEAD_MINUTES):
            return False
        prior = records.get(jcd) or {}
        if len(prior) == 12 and all(v in ('confirmed', 'cancelled') for v in prior.values()):
            return False
        try:
            return (now - datetime.fromisoformat(checks.get(jcd, ''))).total_seconds() >= OFFICIAL_RESULT_INTERVAL_SECONDS
        except (ValueError, TypeError):
            return True
    candidates = [jcd for jcd, races in cards.items() if due(jcd, races)]
    def merge(updates, authoritative=True):
        for jcd, values in updates.items():
            if jcd not in cards:
                continue
            prior = dict(records.get(jcd) or {})
            for n, value in values.items():
                key = str(n)
                if value == 'closed_prior':
                    if prior.get(key) not in ('confirmed', 'cancelled'):
                        prior[key] = value
                elif value in ('confirmed', 'cancelled'):
                    # Explicit cancellation takes precedence over a stale result.
                    if authoritative or prior.get(key) in (None, 'pending', 'closed_prior'):
                        prior[key] = value
                else:
                    prior.setdefault(key, 'pending')
            records[jcd] = prior
    # Known official cancellations are independent of any current network failure.
    merge(verified_notice_snapshot(now.date()))
    if candidates:
        # A single central official page is enough to identify all cancellation
        # announcements. Backup reads use the existing API, never new services.
        with ThreadPoolExecutor(max_workers=2) as pool:
            index_future = pool.submit(lambda: parse_official_index_cancellations(read_official_index(now.date()), now.date()))
            backup_future = pool.submit(lambda: parse_result_backup(request_json(OFFICIAL_RESULT_BACKUP, timeout=12, attempts=1), datetime.now(JST)))
            for label, future in [('既存公式結果集約API', backup_future), ('公式開催一覧', index_future)]:
                try:
                    merge(future.result(), authoritative=(label == '公式開催一覧'))
                except Exception as exc:
                    warnings.append(f'{label}確認保留: {type(exc).__name__}')
        # The official index may have established that the whole remaining card
        # was cancelled. No individual page or live probe is needed in that case.
        candidates = [jcd for jcd in candidates if due(jcd, cards[jcd])]
    def fetch(jcd):
        host = 'boatrace.jp' if f'https://boatrace.jp/owpc/pc/race/index?hd={now:%Y%m%d}' in _OFFICIAL_METADATA_CACHE else 'www.boatrace.jp'
        url = f'https://{host}/owpc/pc/race/resultlist?hd={now:%Y%m%d}&jcd={jcd}'
        source = read_official_text(url)
        return parse_official_results(source, now.date(), jcd)
    with ThreadPoolExecutor(max_workers=min(6, max(1, len(candidates)))) as pool:
        futures = {pool.submit(fetch, jcd): jcd for jcd in candidates}
        for future in as_completed(futures):
            jcd = futures[future]
            checks[jcd] = now.isoformat()
            try:
                fresh = future.result()
                merge({jcd: fresh})
            except Exception as exc:
                warnings.append(f'公式結果確認保留: {VENUES[jcd][0]} {type(exc).__name__}')
    for jcd, races in cards.items():
        for race in races:
            status = (records.get(jcd) or {}).get(str(race['race']))
            if status in ('confirmed', 'cancelled', 'closed_prior'):
                race['official_status'] = status
    return records, checks, warnings


def terminal_cancellation(races: list[dict]) -> bool:
    """Entire meeting or all remaining races cancelled after completed races."""
    return bool(len(races) == 12 and any(r.get('official_status') == 'cancelled' for r in races)
                and all(r.get('official_status') in ('confirmed', 'cancelled', 'closed_prior') for r in races))


def jwt_payload(url: str) -> dict:
    try:
        token = (urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).get("token") or [None])[0]
        if not token or token.count(".") < 2:
            return {}
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        value = json.loads(base64.urlsafe_b64decode(payload.encode()).decode("utf-8"))
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def token_start_day(url: str) -> date | None:
    try:
        stamp = int(jwt_payload(url).get("start") or 0)
        return datetime.fromtimestamp(stamp, JST).date() if stamp else None
    except Exception:
        return None


def token_expired(url: str, margin: int = 300) -> bool:
    try:
        stamp = int(jwt_payload(url).get("exp") or 0)
        return bool(stamp and stamp <= int(time_module.time()) + margin)
    except Exception:
        return False


def current_day_stream(url: object, day: date) -> bool:
    value = str(url or "")
    return (
        value.startswith("https://manifest.streaks.jp/")
        and ".m3u8" in value
        and token_start_day(value) == day
    )


def official_stream_start(jcd: str, day: date) -> datetime | None:
    """Return the broadcaster's published BR stream start for this venue/day.

    The Playback API can return a signed URL before the HLS media itself is
    scheduled to start.  Treat that interval as an expected wait instead of a
    playback failure so day venues are not falsely reported as broken.
    """
    try:
        slug = VENUES[jcd][1].split(".")[1]
        code = f"{jcd}{slug}"
        raw = boat_playback.read_url(STREAM_SETTING_API.format(code=code)).decode("utf-8", "replace")
        data = json.loads(raw)
        item = data.get("br_dvr") or data.get("br_live") or {}
        value = str(item.get("start_at") or "").strip()
        if not value:
            return None
        start = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if start.tzinfo is None:
            start = start.replace(tzinfo=JST)
        else:
            start = start.astimezone(JST)
        return start if start.date() == day else None
    except Exception:
        return None


def detect_cancelled_venues(day: date, cards: dict[str, list[dict]]) -> set[str]:
    """Detect official same-day whole-venue cancellation/postponement."""
    day_label = f'{day.month}月{day.day}日'

    def check(jcd: str) -> tuple[str, bool, str]:
        url = f'https://www.boatrace.jp/owpc/pc/race/raceindex?hd={day:%Y%m%d}&jcd={jcd}'
        source = _OFFICIAL_METADATA_CACHE.get(url)
        last_error = None
        for attempt in range(3) if source is None else ():
            try:
                source = boat_playback.read_url(url).decode('utf-8', 'replace')
                break
            except Exception as exc:
                last_error = exc
                if attempt < 2:
                    time_module.sleep(1 + attempt)
        if source is None:
            return jcd, False, type(last_error).__name__ if last_error else 'unknown'
        text = re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', source)))
        # Official notices may say "中止・打ち切り" without repeating today's date.
        # Only match an explicit cancellation notice, not a bare race-result label.
        notice = r'(?:開催(?:は|を|が)?|全(?:１２|12)?(?:レース|[ＲR])(?:は|を|が)?)[^。\n]{0,80}?(?:中止|打ち切り|打切り|順延|延期)'
        dated = re.search(re.escape(day_label) + r'[^。\n]{0,160}?' + notice, text)
        undated = re.search(notice, text)
        dated_postponement = re.search(re.escape(day_label) + r'\s*(?:は|の開催は|開催は)?\s*(?:順延|延期|中止|打ち切り|打切り)', text)
        matched = bool(dated or undated or dated_postponement)
        return jcd, matched, ''

    cancelled = set()
    if not cards:
        return cancelled
    workers = min(8, max(1, len(cards)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(check, jcd): jcd for jcd in cards}
        for future in as_completed(futures):
            jcd = futures[future]
            try:
                code, matched, error = future.result()
            except Exception as exc:
                code, matched, error = jcd, False, type(exc).__name__
            if error:
                print(f"BOAT AUTO cancellation check warning: {code} {error}")
            elif matched:
                cancelled.add(code)
    return cancelled


def parse_m3u_urls(text: str) -> dict[str, str]:
    lines = text.splitlines()
    output: dict[str, str] = {}
    for index, line in enumerate(lines):
        if not line.startswith("#EXTINF:"):
            continue
        match = re.search(r'tvg-id="([^"]+)"', line)
        if not match:
            continue
        for next_index in range(index + 1, min(index + 6, len(lines))):
            value = lines[next_index].strip()
            if value.startswith(("http://", "https://")):
                output[match.group(1)] = value
                break
            if value.startswith("#EXTINF:"):
                break
    return output


def managed_playlist_urls() -> dict[str, str]:
    if not FREEWIFI.exists():
        return {}
    text = FREEWIFI.read_text(encoding="utf-8-sig", errors="replace")
    match = re.search(re.escape(START) + r"(.*?)" + re.escape(END), text, re.S)
    return parse_m3u_urls(match.group(1) if match else "")


def load_current_streams(day: date) -> dict[str, dict]:
    streams: dict[str, dict] = {}
    state = json_read(STATE)
    if state.get("date") == day.isoformat():
        for tvg_id, item in (state.get("streams") or {}).items():
            url = str((item or {}).get("url") or "")
            if current_day_stream(url, day):
                streams[tvg_id] = dict(item)

    sources = [
        ("previous FreeWiFi entry", managed_playlist_urls()),
    ]
    acquired = now_jst().isoformat()
    for origin, urls in sources:
        for tvg_id, url in urls.items():
            if current_day_stream(url, day):
                previous_url = str((streams.get(tvg_id) or {}).get("url") or "")
                # The verified state owns the URL. An external playlist writer
                # must not silently replace it, even with a longer-lived token.
                if not previous_url:
                    streams[tvg_id] = {"url": url, "source": origin, "acquired_at": acquired}
    return streams


def fetch_seed(jcd: str, day: date) -> tuple[str, str, str]:
    provider_start = official_stream_start(jcd, day)
    if provider_start and now_jst() < provider_start:
        return jcd, "", f"official stream scheduled {provider_start.isoformat()}"
    try:
        data = request_json(SEED_API.format(jcd=jcd), timeout=12, attempts=2)
        url = str(data.get('url') or '') if data.get('ok') is True else ''
        if data.get('venue') != jcd or str(data.get('date', '')).replace('-', '') != day.strftime('%Y%m%d'):
            url = ''
    except Exception:
        url = ''
    if not current_day_stream(url, day):
        try:
            url = boat_playback.direct_source(jcd, day, VENUES[jcd][1].split('.')[1])
        except Exception as exc:
            return jcd, '', f'cloud and official acquisition unavailable: {type(exc).__name__}'
    if not url:
        return jcd, "", 'no current stream'
    if not current_day_stream(url, day):
        return jcd, "", f"rejected stream start={token_start_day(url)}"
    return jcd, url, ""


def maintain_stream(jcd, stream, day, now):
    stream = dict(stream or {})
    url = stream.get('url', '')
    if current_day_stream(url, day) and not token_expired(url):
        try:
            age = (now - datetime.fromisoformat(stream.get('checked_at', ''))).total_seconds()
        except ValueError:
            age = 9999
        interval = 60 if stream.get('consecutive_failures') else 300
        if stream.get('playback_verified') and age < interval:
            return stream, ''
        result = boat_playback.probe(url, stream.get('probe'))
        stream['checked_at'] = now.isoformat()
        if result['ok']:
            stream.update(playback_verified=True, probe=result, consecutive_failures=0,
                          first_verified_at=stream.get('first_verified_at') or now.isoformat())
            return stream, ''
        stream['consecutive_failures'] = stream.get('consecutive_failures', 0) + 1
        # A transient probe failure does not replace a previously decoded stream.
        if stream.get('playback_verified') and stream['consecutive_failures'] < 2:
            return stream, ''
        stream['playback_verified'] = False
    _code, candidate, error = fetch_seed(jcd, day)
    if not candidate:
        return stream, error
    if url and int(jwt_payload(candidate).get('exp') or 0) < int(jwt_payload(url).get('exp') or 0):
        return stream, 'candidate token rollback rejected'
    result = boat_playback.probe(candidate, stream.get('probe') if candidate == url else None)
    if not result['ok']:
        return stream, result['error']
    stream.update(url=candidate, source='automatic acquisition + audio/video decode',
                  acquired_at=now.isoformat(), checked_at=now.isoformat(),
                  first_verified_at=stream.get('first_verified_at') or now.isoformat(),
                  playback_verified=True, probe=result, consecutive_failures=0)
    return stream, ''


def refresh_cloud_streams(cards: dict[str, list[dict]], streams: dict[str, dict], day: date) -> dict:
    failures = []
    deferred = []
    fetched = 0
    workers = min(8, max(1, len(cards)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(maintain_stream, jcd, streams.get(VENUES[jcd][1]), day, now_jst()): jcd for jcd in cards}
        for future in as_completed(futures):
            jcd = futures[future]
            try:
                candidate, error = future.result()
            except Exception as exc:
                candidate, error = {}, f"{type(exc).__name__}: acquisition failed"
            name, tvg_id, _logo = VENUES[jcd]
            url = candidate.get('url')
            if url and any(other != tvg_id and value.get('url') == url for other, value in streams.items()):
                error = 'duplicate venue URL rejected'
            elif candidate:
                streams[tvg_id] = candidate
            if not error and candidate.get('playback_verified'):
                fetched += 1
                print(f"BOAT AUTO {name}: audio/video verified; retained")
            elif str(error or "").startswith("official stream scheduled "):
                start = str(error).removeprefix("official stream scheduled ").strip()
                deferred.append({"jcd": jcd, "name": name, "start": start})
                print(f"BOAT AUTO {name}: official BR stream waiting until {start}")
            else:
                failures.append({"jcd": jcd, "name": name, "error": error})
                print(f"BOAT AUTO {name}: cloud SEED pending: {error}")
    failures.sort(key=lambda item: (str(item.get("jcd") or ""), str(item.get("error") or "")))
    deferred.sort(key=lambda item: str(item.get("jcd") or ""))
    return {"requested": len(cards), "fetched": fetched, "failures": failures, "deferred": deferred}


def mode_for(races: list[dict]) -> str:
    title = ' '.join(str(r.get('meeting_title') or '') for r in races)
    return boat_mode(races[0]["start"], races[-1]["start"], title)


def next_race(races: list[dict], now: datetime) -> dict | None:
    for race in races:
        if race["start"] >= now:
            return {"race": race["race"], "start": race["start"].strftime("%H:%M")}
    return None


def intermission_window(races: list[dict], now: datetime) -> dict | None:
    """Return a scheduled mid-card break where a stopped stream is expected.

    A gap of at least one hour is treated as an intentional intermission.
    Monitoring resumes 30 minutes before the next race so a fresh live source
    can be reacquired before racing restarts.
    """
    for previous, upcoming in zip(races, races[1:]):
        gap = upcoming["start"] - previous["start"]
        if gap < timedelta(minutes=INTERMISSION_MIN_GAP_MINUTES):
            continue
        pause_from = previous["start"] + timedelta(minutes=RACE_SWITCH_MINUTES)
        resume_from = upcoming["start"] - timedelta(minutes=ALERT_LEAD_MINUTES)
        if pause_from <= now < resume_from:
            return {
                "after_race": previous["race"],
                "next_race": upcoming["race"],
                "from": pause_from.isoformat(),
                "until": resume_from.isoformat(),
            }
    return None


def logo_url(filename: str) -> str:
    return f"{LOGO_PROXY}/logos/public_sports/venues/{filename}&output=png"


def make_entry(name: str, tvg_id: str, logo: str, url: str, label: str = "", mode: str = "") -> list[str]:
    display = f"BOATRACE{name}" + (f"【{label}】" if label else "")
    if mode in MODE_ICON:
        display = f"{MODE_ICON[mode]} {display}"
    return [
        f'#EXTINF:-1 tvg-id="{tvg_id}" tvg-name="{display}" tvg-logo="{logo}" group-title="{GROUP}",{display}',
        url,
    ]


def strip_boat_from_public(text: str) -> str:
    match = re.search(re.escape(PUBLIC_START) + r"(.*?)" + re.escape(PUBLIC_END), text, re.S)
    if not match:
        return text
    lines = match.group(1).splitlines()
    kept = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.startswith("#EXTINF:") and re.search(r'tvg-id="boat\.[^"]+"', line):
            index += 1
            while index < len(lines) and not lines[index].startswith(("#EXTINF:", "## ", "# ===")):
                index += 1
            continue
        kept.append(line)
        index += 1
    replacement = PUBLIC_START + "\n".join(kept).rstrip("\n") + "\n" + PUBLIC_END
    return text[: match.start()] + replacement + text[match.end() :]


def replace_boat_block(text: str, payload: str) -> str:
    pattern = re.compile(re.escape(START) + r".*?" + re.escape(END) + r"\n?", re.S)
    if pattern.search(text):
        return pattern.sub(payload + "\n", text, count=1)
    if PUBLIC_START in text:
        return text.replace(PUBLIC_START, payload + "\n\n" + PUBLIC_START, 1)
    return text.rstrip() + "\n\n" + payload + "\n"


def build_venue_state(
    cards: dict[str, list[dict]],
    streams: dict[str, dict],
    now: datetime,
    cancelled: set[str] | None = None,
    provider_deferred: dict[str, str] | None = None,
) -> tuple[dict, list[dict], dict]:
    cancelled = set(cancelled or ())
    provider_deferred = dict(provider_deferred or {})
    venues = {}
    rows = []
    phase_counts = {
        mode: {"held": 0, "acquired": 0, "active": 0, "ended": 0, "seed_required": 0, "cancelled": 0}
        for mode in MODE_ORDER
    }
    for jcd, races in sorted(cards.items()):
        name, tvg_id, logo = VENUES[jcd]
        first = races[0]["start"]
        last = races[-1]["start"]
        mode = mode_for(races)
        alert_from = first - timedelta(minutes=ALERT_LEAD_MINUTES)
        finish = last + timedelta(minutes=RACE_SWITCH_MINUTES)
        guidance_switch = finish + timedelta(minutes=END_GRACE_MINUTES)
        result_closed = terminal_cancellation(races)
        is_cancelled = jcd in cancelled or result_closed
        intermission = intermission_window(races, now) if not is_cancelled else None
        ended = now >= finish and not is_cancelled
        active = alert_from <= now < finish and not is_cancelled and not intermission
        stream = streams.get(tvg_id) or {}
        url = str(stream.get("url") or "")
        current_url = current_day_stream(url, now.date())
        expired = token_expired(url) if current_url else False
        source_ready = bool(current_url and not expired and stream.get('playback_verified'))
        # A venue is first published only after today's audio/video verification.
        # Preserve already-started venues during recovery without advertising
        # a pre-broadcast placeholder. Never use yesterday's stream.
        eligible = bool(now < finish and not result_closed and (not is_cancelled or current_url))
        ever_verified = bool(current_url and stream.get('first_verified_at'))
        visible = bool(eligible and (source_ready or ever_verified))
        playable = bool(visible and not ended and source_ready)
        upcoming = next((race for race in races if race["start"] >= now), None)
        if ever_verified and upcoming is not None:
            # After a venue has already been decoded successfully today, a
            # temporary between-race stop is not immediately an incident.
            # Keep recovery running, but only raise a viewer-facing alert if
            # playback is still unavailable inside the final 15-minute window.
            reverify_due = now >= upcoming["start"] - timedelta(minutes=REVERIFY_ALERT_LEAD_MINUTES)
        else:
            reverify_due = True
        seed_required = bool(active and not source_ready and reverify_due)
        race_rows = [
            {"race": race["race"], "start": race["start"].strftime("%H:%M"), "name": race["name"],
             **({"meeting_title": race["meeting_title"]} if race.get("meeting_title") else {}),
             **({"official_status": race["official_status"]} if race.get("official_status") else {})}
            for race in races
        ]
        item = {
            "jcd": jcd,
            "name": name,
            "held": True,
            "visible": visible,
            "playlist_publish_at": stream.get("first_verified_at") or (stream.get("checked_at") if source_ready else None),
            "retain_stream_cache": eligible,
            "ended": ended,
            "active": active,
            "cancelled": is_cancelled,
            "mode": mode,
            "mode_label": MODE_LABEL[mode],
            "first_race": first.strftime("%H:%M"),
            "last_race": last.strftime("%H:%M"),
            "alert_from": alert_from.isoformat(),
            "next_race": None if result_closed else next_race([r for r in races if r.get("official_status") != "cancelled"], now),
            "cancelled_races": [r["race"] for r in races if r.get("official_status") == "cancelled"],
            "official_results_closed": result_closed,
            "stream_window": "cancelled_hidden" if result_closed else ("ended_hidden" if ended else ("intermission" if intermission else ("live_or_prestart" if active else "scheduled"))),
            "intermission": intermission,
            "guidance_switch_at": guidance_switch.isoformat(),
            "seed_required": seed_required,
            "reverify_due": reverify_due if active else False,
            "playback_verified": source_ready,
            "stream_ready": playable,
            "waiting": visible and not playable and not ended,
            "remove_at": finish.isoformat(),
            "first_verified_at": stream.get('first_verified_at'),
            "ready_before_first_race": bool(stream.get('first_verified_at') and datetime.fromisoformat(stream['first_verified_at']) <= first),
            "acquire_from": (first - timedelta(minutes=ACQUIRE_LEAD_MINUTES)).isoformat(),
            "races": race_rows,
        }
        wait_until = provider_deferred.get(jcd)
        if wait_until:
            item["provider_stream_start"] = wait_until
        if playable:
            item.update({"url": url, "source": stream.get("source") or "current-day cache", "token_expired": expired})
        else:
            if ended:
                item["source"] = "本日の開催は終了しました"
            elif is_cancelled:
                item["source"] = "official schedule change"
            elif wait_until:
                try:
                    label = datetime.fromisoformat(wait_until).astimezone(JST).strftime("%H:%M")
                except Exception:
                    label = wait_until
                item["source"] = f"公式BR配信開始待ち {label}"
            else:
                item["source"] = "automatic cloud SEED pending"
        if visible:
            label = "" if playable else ("本日終了" if ended else
                      "開催予定変更" if is_cancelled else
                      "配信復旧待ち")
            rows.append({
                "name": name,
                "mode": mode,
                "first": first,
                "block": make_entry(name, tvg_id, logo_url(logo),
                                    url if playable else waiting_url(jcd), label, mode),
            })
        venues[tvg_id] = item
        phase_counts[mode]["held"] += 1
        phase_counts[mode]["acquired"] += int(playable)
        phase_counts[mode]["active"] += int(active)
        phase_counts[mode]["ended"] += int(ended)
        phase_counts[mode]["seed_required"] += int(seed_required)
        phase_counts[mode]["cancelled"] += int(is_cancelled)

    rows.sort(key=lambda row: (MODE_ORDER[row["mode"]], row["first"], row["name"]))
    return venues, rows, phase_counts


def update_playlist(rows: list[dict]) -> None:
    if not FREEWIFI.exists():
        raise RuntimeError("freewifi not found")
    body = []
    for mode in MODE_ORDER:
        selected = [row for row in rows if row["mode"] == mode]
        if not selected:
            continue
        body.append(f"## {MODE_ICON[mode]} {MODE_LABEL[mode]}場")
        for row in selected:
            body.extend(row["block"])
            body.append("")
    payload = "\n".join(body).rstrip()
    managed = (
        START
        + "\n## 今日の開催場 / BOAT AUTO v4（終了案内45分後に非表示）\n"
        + payload
        + ("\n" if payload else "")
        + END
    )
    text = FREEWIFI.read_text(encoding="utf-8-sig", errors="replace")
    text = strip_boat_from_public(text)
    FREEWIFI.write_text(replace_boat_block(text, managed).rstrip() + "\n", encoding="utf-8")


def xmltv_time(value: datetime) -> str:
    return value.astimezone(JST).strftime("%Y%m%d%H%M%S +0900")


def ensure_channel(root: ET.Element, cid: str, name: str) -> None:
    if any(channel.get("id") == cid for channel in root.findall("channel")):
        return
    channel = ET.Element("channel", {"id": cid})
    ET.SubElement(channel, "display-name").text = name
    first_programme = next((index for index, child in enumerate(root) if child.tag == "programme"), len(root))
    root.insert(first_programme, channel)


def add_programme(root: ET.Element, cid: str, start: datetime, stop: datetime, title: str, description: str) -> None:
    if stop <= start:
        return
    programme = ET.Element("programme", {"channel": cid, "start": xmltv_time(start), "stop": xmltv_time(stop)})
    ET.SubElement(programme, "title", {"lang": "ja"}).text = title
    ET.SubElement(programme, "desc", {"lang": "ja"}).text = description
    root.append(programme)


def programme_day(programme: ET.Element) -> str:
    return str(programme.get("start") or "")[:8]


def overlay_epg_file(path: Path, cards: dict[str, list[dict]], day: date, cancelled: set[str] | None = None) -> int:
    if path.exists() and path.stat().st_size:
        try:
            tree = ET.parse(path)
            root = tree.getroot()
        except Exception as exc:
            raise RuntimeError(f"{path} XML parse failed: {exc}") from exc
    else:
        root = ET.Element("tv", {"generator-info-name": "ajiousama/himitsu BOAT Auto v3"})
        tree = ET.ElementTree(root)

    cancelled = set(cancelled or ())
    ymd = day.strftime("%Y%m%d")
    boat_ids = {item[1] for item in VENUES.values()}
    for programme in list(root.findall("programme")):
        if programme.get("channel") in boat_ids and programme_day(programme) == ymd:
            root.remove(programme)

    count = 0
    end_of_day = datetime.combine(day + timedelta(days=1), time(0, 0), tzinfo=JST)
    for jcd, races in sorted(cards.items()):
        name, cid, _logo = VENUES[jcd]
        mode = mode_for(races)
        ensure_channel(root, cid, f"BOATRACE{name}")
        result_closed = terminal_cancellation(races)
        cancelled_nums = [r["race"] for r in races if r.get("official_status") == "cancelled"]
        if (jcd in cancelled and not result_closed) or (result_closed and len(cancelled_nums) == len(races)):
            start = datetime.combine(day, time(0, 0), tzinfo=JST)
            add_programme(
                root, cid, start, end_of_day,
                ("本日の開催は全12R中止" if result_closed else "本日の開催予定に変更があります"),
                (f"BOATRACE{name}は公式結果で全12R中止を確認。" if result_closed else f"BOATRACE{name}は公式発表で中止・順延・延期等の案内があります。最新情報は主催者発表をご確認ください。"),
            )
            count += 1
            continue
        start_of_day = datetime.combine(day, time(0, 0), tzinfo=JST)
        from sports_race_time import FIRST_RACE_LEAD_MINUTES
        prestart_end = max(start_of_day, races[0]["start"] - timedelta(minutes=FIRST_RACE_LEAD_MINUTES))
        if prestart_end > start_of_day:
            add_programme(
                root,
                cid,
                start_of_day,
                prestart_end,
                f"本日{name}開催　1R{races[0]['start'].strftime('%H:%M')}締切　{MODE_LABEL[mode]}",
                f"BOATRACE{name}\n本日開催\n開催区分: {MODE_LABEL[mode]}\n1R締切予定: {races[0]['start'].strftime('%H:%M')}",
            )
            count += 1
        if result_closed:
            last_confirmed = max(r["race"] for r in races if r.get("official_status") in ("confirmed", "closed_prior"))
            race_grid = [r for r in races if r["race"] <= last_confirmed]
        else:
            race_grid = races
        for index, race in enumerate(race_grid):
            start = prestart_end if index == 0 else races[index - 1]["start"] + timedelta(minutes=RACE_SWITCH_MINUTES)
            stop = race["start"] + timedelta(minutes=RACE_SWITCH_MINUTES)
            number = str(race["race"]).translate(FULLWIDTH)
            title = (f"【{number}Ｒ】 {race['start'].strftime('%H:%M')}締切（中止）  🚤【BOATRACE{name} 🚤】" if race.get("official_status") == "cancelled" else f"【{number}Ｒ】 {race['start'].strftime('%H:%M')}締切  🚤【BOATRACE{name} 🚤】")
            description = (
                f"ボートレース BOATRACE{name}\n"
                f"開催区分: {MODE_LABEL[mode]}\n"
                f"締切予定: {race['start'].strftime('%H:%M')}\n"
                f"{race['name']}"
            )
            if race.get("official_status") == "cancelled":
                description = f"BOATRACE{name} 第{race['race']}Rは公式結果で中止確認。"
            add_programme(root, cid, start, stop, title, description)
            count += 1
        if result_closed:
            stopped_at = race_grid[-1]["start"] + timedelta(minutes=RACE_SWITCH_MINUTES)
            if last_confirmed < 12:
                notice = f"{last_confirmed + 1}R以降中止"
            else:
                notice = "本日の開催は終了しました（一部中止）"
            add_programme(root, cid, stopped_at, end_of_day, notice, f"公式結果で中止確認：{'、'.join(map(str, cancelled_nums))}R")
            count += 1
            continue
        ended_at = races[-1]["start"] + timedelta(minutes=RACE_SWITCH_MINUTES)
        guidance_at = ended_at + timedelta(minutes=END_GRACE_MINUTES)
        future_days = []
        for programme in root.findall("programme"):
            if programme.get("channel") != cid:
                continue
            raw = str(programme.get("start") or "")[:8]
            if len(raw) != 8 or not raw.isdigit() or raw <= ymd:
                continue
            try:
                future_days.append(datetime.strptime(raw, "%Y%m%d").date())
            except ValueError:
                pass
        next_day = min(future_days) if future_days else None
        if ended_at < end_of_day:
            finish_stop = min(guidance_at, end_of_day) if next_day else end_of_day
            add_programme(
                root,
                cid,
                ended_at,
                finish_stop,
                "本日の開催は終了しました",
                f"BOATRACE{name}の本日の開催は終了しました。",
            )
            count += 1
            if guidance_at < end_of_day and next_day:
                if next_day == day + timedelta(days=1):
                    title = "翌日開催予定（仮時間）"
                    desc = f"BOATRACE{name}は翌日{next_day.month}月{next_day.day}日開催予定です。実締切時刻は取得後に自動更新します。"
                else:
                    title = f"次回開催：{next_day.month}月{next_day.day}日"
                    desc = f"BOATRACE{name}の次回開催予定日は{next_day.month}月{next_day.day}日です。"
                add_programme(root, cid, guidance_at, end_of_day, title, desc)
                count += 1

    channels = [item for item in list(root) if item.tag == "channel"]
    programmes = [item for item in list(root) if item.tag == "programme"]
    other = [item for item in list(root) if item.tag not in {"channel", "programme"}]
    programmes.sort(key=lambda item: (item.get("start", ""), item.get("channel", "")))
    root[:] = channels + other + programmes
    ET.indent(tree, space="  ")
    tree.write(path, encoding="utf-8", xml_declaration=True)
    return count


def write_alert(now: datetime, system_errors: list[str], seed_required: list[str], cloud: dict) -> dict:
    active = bool(system_errors or seed_required)
    if system_errors:
        kind = "system_error"
        title = "BOAT自動更新エラー"
        message = " / ".join(system_errors)
    elif seed_required:
        kind = "seed_required"
        title = "BOAT 中継開始未確認・自動復旧中"
        message = "音声・映像の再生が未確認です。自動再取得を継続: " + "、".join(seed_required)
    else:
        kind = "healthy"
        title = "BOAT自動更新 正常"
        message = "モーニング・デイ・ナイター・ミッドナイトを自動取得中です。"
    value = {
        "system": "boat-auto-v3",
        "date": now.date().isoformat(),
        "checked_at": now.isoformat(),
        "active": active,
        "kind": kind,
        "title": title,
        "message": message,
        "seed_required_venues": seed_required,
        "system_errors": system_errors,
        "cloud_failures": cloud.get("failures") or [],
        "recovery": "automatic retry; no manual SEED dependency",
    }
    json_write(ALERT, value)
    return value


def preserve_on_schedule_error(now: datetime, message: str) -> int:
    previous = json_read(STATUS)
    if previous.get("date") != now.date().isoformat():
        # A prior-day URL can show yesterday's VTR. At the JST date boundary,
        # clear it even when the new official schedule is temporarily down.
        update_playlist([])
        previous = {
            "date": now.date().isoformat(),
            "card_count": 0,
            "held_count": 0,
            "visible_count": 0,
            "active_count": 0,
            "ended_kept": [],
            "seed_required": False,
            "seed_required_venues": [],
            "phase_counts": {},
            "streams": {},
            "venues": {},
        }
    previous.update({
        "system": "boat-auto-v3",
        "generated_at": now.isoformat(),
        "last_update_ok": False,
        "system_errors": [message],
    })
    json_write(STATUS, previous)
    json_write(STATE, previous)
    write_alert(now, [message], [], {"failures": []})
    print(f"::error::{message}")
    print("BOAT AUTO: previous playlist and EPG preserved")
    return 0


def write_schedule_pending(now: datetime) -> int:
    """Reset yesterday at midnight without alerting before cards are published."""
    update_playlist([])
    epg_counts = {"public_sports_epg_local.xml": overlay_epg_file(LOCAL_EPG, {}, now.date())}
    if GUIDES.exists() and GUIDES.stat().st_size:
        epg_counts["guides.xml"] = overlay_epg_file(GUIDES, {}, now.date())
    alert = write_alert(now, [], [], {"failures": []})
    state = {
        "system": "boat-auto-v3",
        "date": now.date().isoformat(),
        "generated_at": now.isoformat(),
        "last_update_ok": True,
        "schedule_pending": True,
        "retention_policy": PLAYLIST_RETENTION_POLICY,
        "end_grace_minutes": 0,
        "epg_finished_title": "本日の開催は終了しました",
        "card_count": 0,
        "held_count": 0,
        "visible_count": 0,
        "active_count": 0,
        "ended_kept": [],
        "seed_required": False,
        "seed_required_venues": [],
        "system_errors": [],
        "phase_counts": {},
        "cloud_acquisition": {"requested": 0, "fetched": 0, "failures": []},
        "epg_programmes_written": epg_counts,
        "alert": {"active": alert["active"], "kind": alert["kind"]},
        "streams": {},
        "venues": {},
    }
    json_write(STATE, state)
    json_write(STATUS, state)
    print("BOAT AUTO: 05:00 JST前の開催表準備待ち; prior-day URLs cleared")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-guides", action="store_true", help="Do not overlay guides.xml")
    args = parser.parse_args()

    now = now_jst()
    day = now.date()
    previous_state = json_read(STATE)
    try:
        cards, schedule_checked_at, schedule_warnings = load_schedule(now, previous_state)
    except Exception as exc:
        # The upstream API explicitly returns 404 until the new JST day's data is
        # published. Treat that as a normal pre-dawn waiting state, not a system
        # failure. From 05:00 onward the same 404 is abnormal and must alert.
        if now.hour < 5 and schedule_not_published_error(exc):
            return write_schedule_pending(now)
        return preserve_on_schedule_error(now, f"BOAT EPG/開催表取得失敗: {type(exc).__name__}: {exc}")
    if not cards:
        if now.hour < 5:
            return write_schedule_pending(now)
        return preserve_on_schedule_error(now, "BOAT EPG/開催表が0場です")

    previous_cancelled = {
        str(jcd).zfill(2) for jcd in (previous_state.get("cancelled_jcd") or [])
        if previous_state.get("date") == day.isoformat()
        if str(jcd).zfill(2) in cards
    }
    official_results, official_checks, cancellation_warnings = refresh_official_results(now, cards, previous_state)
    streams = load_current_streams(day)
    # Probe official cancellation status before stream acquisition/readiness.
    # Typhoon and rough-water postponements are often announced hours before 1R.
    # Once an official cancellation is confirmed it is retained for the rest of the day.
    cancellation_candidates = {
        jcd: races for jcd, races in cards.items()
        if jcd not in previous_cancelled
        and not terminal_cancellation(races)
        and f"https://www.boatrace.jp/owpc/pc/race/raceindex?hd={day:%Y%m%d}&jcd={jcd}" in _OFFICIAL_METADATA_CACHE
        and races
        and now >= races[0]["start"] - timedelta(minutes=CANCELLATION_LEAD_MINUTES)
        # Continue checking after playback succeeds: races can be cancelled mid-card.
    }
    try:
        cancelled_jcd = previous_cancelled | detect_cancelled_venues(day, cancellation_candidates)
        cancelled_jcd.update(jcd for jcd, races in cards.items() if terminal_cancellation(races))
    except Exception as exc:
        cancelled_jcd = previous_cancelled | {jcd for jcd, races in cards.items() if terminal_cancellation(races)}
        cancellation_warnings.append(f"中止情報確認失敗: {type(exc).__name__}")
    if cancelled_jcd:
        names = "、".join(VENUES[jcd][0] for jcd in sorted(cancelled_jcd))
        print(f"BOAT AUTO official cancellation/postponement: {names}")
    # Schedule and playback acquisition are independent. The continuous worker
    # retries unready venues each minute; verified streams are only monitored.
    due_cards = {
        jcd: races for jcd, races in cards.items()
        if jcd not in cancelled_jcd and races and now >= races[0]["start"] - timedelta(minutes=ACQUIRE_LEAD_MINUTES)
        and now < races[-1]["start"] + timedelta(minutes=RACE_SWITCH_MINUTES)
        and not intermission_window(races, now)
    }
    cloud = refresh_cloud_streams(due_cards, streams, day) if due_cards else {
        "requested": 0, "fetched": 0, "failures": [], "deferred": [], "deferred_count": len(cards),
        "reason": "stream acquisition waits until each venue 1R prefetch window",
    }
    held_ids = {VENUES[jcd][1] for jcd in cards}
    streams = {tvg_id: item for tvg_id, item in streams.items() if tvg_id in held_ids}
    provider_deferred = {
        str(item.get("jcd") or ""): str(item.get("start") or "")
        for item in (cloud.get("deferred") or [])
        if item.get("jcd") and item.get("start")
    }
    venues, rows, phase_counts = build_venue_state(cards, streams, now, cancelled_jcd, provider_deferred)
    update_playlist(rows)

    epg_counts = {"public_sports_epg_local.xml": overlay_epg_file(LOCAL_EPG, cards, day, cancelled_jcd)}
    if not args.skip_guides and GUIDES.exists() and GUIDES.stat().st_size:
        epg_counts["guides.xml"] = overlay_epg_file(GUIDES, cards, day, cancelled_jcd)

    seed_required = [item["name"] for item in venues.values() if item.get("seed_required")]
    ended_kept = [item["name"] for item in venues.values() if item.get("ended") and item.get("visible")]
    system_errors = [warning for warning in schedule_warnings if '場が消失' in warning]
    if len(schedule_warnings) >= 2:
        system_errors = list(schedule_warnings)
    hard_cloud_failures = [
        item for item in (cloud.get("failures") or [])
        if "no current stream" not in str(item.get("error") or "")
    ]
    # Prefetch starts 150 minutes before 1R, when the broadcaster may still
    # legitimately be offline. Only the existing 30-minute readiness deadline
    # makes an unacquired stream an alert; acquisition keeps retrying throughout.
    if seed_required and hard_cloud_failures:
        system_errors.append("開始時刻が近い開催場の当日中継を取得・再生確認できません")

    alert = write_alert(now, system_errors, seed_required, cloud)
    state_streams = {
        tvg_id: streams[tvg_id]
        for tvg_id, item in venues.items()
        if item.get("retain_stream_cache") and tvg_id in streams
    }
    state = {
        "system": "boat-auto-v3",
        "architecture_version": 4,
        "date": day.isoformat(),
        "generated_at": now.isoformat(),
        "last_update_ok": not system_errors,
        "schedule_source": SCHEDULE_API.format(year=day.strftime("%Y"), ymd=day.strftime("%Y%m%d")),
        "schedule_checked_at": schedule_checked_at,
        "official_race_results": official_results,
        "official_results_checked_at": official_checks,
        "official_schedule_interval_seconds": OFFICIAL_SCHEDULE_INTERVAL_SECONDS,
        "official_result_interval_seconds": OFFICIAL_RESULT_INTERVAL_SECONDS,
        "schedule_warnings": schedule_warnings,
        "official_result_warnings": cancellation_warnings,
        "cancelled_jcd": sorted(cancelled_jcd),
        "cancelled_venues": [VENUES[jcd][0] for jcd in sorted(cancelled_jcd)],
        "stream_source": "cloud + official Playback API; audio/video decoded before acceptance",
        "stream_acquisition_policy": "1R150分前から監視。公式BR配信開始前は待機扱い、開始後は毎分取得。再生確認済みURLは保持し5分ごとに異常のみ確認。失敗場だけ自動復旧。",
        "retention_policy": PLAYLIST_RETENTION_POLICY,
        "end_grace_minutes": 0,
        "epg_finished_title": "本日の開催は終了しました",
        "acquire_lead_minutes": ACQUIRE_LEAD_MINUTES,
        "alert_lead_minutes": ALERT_LEAD_MINUTES,
        "card_count": len(cards),
        "held_count": len(cards),
        "visible_count": len(rows),
        "stream_ready_count": sum(1 for item in venues.values() if item.get("stream_ready")),
        "waiting_count": sum(1 for item in venues.values() if item.get("waiting")),
        "finished_guidance_count": len(ended_kept),
        "epg_end_guidance_minutes": END_GRACE_MINUTES,
        "active_count": sum(1 for item in venues.values() if item.get("active")),
        "ended_kept": ended_kept,
        "seed_required": bool(seed_required),
        "seed_required_venues": seed_required,
        "system_errors": system_errors,
        "phase_counts": phase_counts,
        "cloud_acquisition": cloud,
        "epg_programmes_written": epg_counts,
        "alert": {"active": alert["active"], "kind": alert["kind"]},
        "streams": state_streams,
        "venues": venues,
    }
    json_write(STATE, state)
    json_write(STATUS, state)

    print(
        "BOAT AUTO v3:",
        f"held={len(cards)} visible={len(rows)} active={state['active_count']}",
        f"ended-kept={len(ended_kept)} seed-required={len(seed_required)}",
    )
    for mode in MODE_ORDER:
        values = phase_counts[mode]
        print(
            f"  {MODE_LABEL[mode]}: held={values['held']} acquired={values['acquired']} "
            f"active={values['active']} ended={values['ended']}"
        )
    if seed_required:
        print("::warning::BOAT automatic recovery pending: " + "、".join(seed_required))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


