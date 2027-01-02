"""Reapply the BOAT-owned blocks to the latest shared files.

When run as a command by the continuous worker, also refresh the short-lived
GameCenter CX2 KICK playback URL before publishing the BOAT-owned blocks.
"""
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET
import boat_auto_system as boat

BOAT_LOGO_BASE = (
    'https://raw.githubusercontent.com/ajiousama/himitsu/main/'
    'logos/public_sports/venues'
)


def refresh_cx2():
    try:
        result = subprocess.run(['python', 'kick_gccx2_sync.py'], timeout=60)
        if result.returncode != 0:
            print(f'::warning::CX2 KICK refresh exited {result.returncode}; keeping current entry')
    except Exception as exc:
        print(f'::warning::CX2 KICK refresh failed: {type(exc).__name__}; keeping current entry')


def use_canonical_boat_logos():
    """Point BOAT entries at the canonical local 24-venue logo set."""
    path = boat.FREEWIFI
    text = path.read_text(encoding='utf-8-sig')
    for _jcd, (_name, tvg_id, filename) in boat.VENUES.items():
        logo = f'{BOAT_LOGO_BASE}/{filename}'
        pattern = re.compile(r'(^#EXTINF:.*?tvg-id="' + re.escape(tvg_id) + r'".*?tvg-logo=")[^"]+(".*$)', re.M)
        text = pattern.sub(lambda m: m.group(1) + logo + m.group(2), text)
    path.write_text(text, encoding='utf-8')


def overlay_state(epg_only=False):
    state = boat.json_read(boat.STATE)
    now = boat.now_jst()
    if state.get('date') != now.date().isoformat():
        raise RuntimeError('refuse previous-day BOAT state')
    cards = boat.cached_cards(state, now.date())
    cancelled = {str(jcd).zfill(2) for jcd in (state.get('cancelled_jcd') or [])}
    venues, rows, _ = boat.build_venue_state(cards, state.get('streams') or {}, now, cancelled)
    if not epg_only:
        boat.update_playlist(rows)
        use_canonical_boat_logos()
    # Keep the compatibility EPG current even when the morning ganble job is delayed.
    # The overlay removes/recreates only today's BOAT programmes.
    for path in (boat.LOCAL_EPG, boat.GUIDES, Path('ganble/epg.xml')):
        if path.exists():
            boat.overlay_epg_file(path, cards, now.date(), cancelled)
    validate(state, cards)
    # The BOAT worker commits its own current-day stream state and calls
    # the very same canonical publication gate as every other race worker.
    if not epg_only:
        from publish_public_sports import publish
        # Other sports are published by their own worker. A stale non-BOAT
        # playlist must not block a validated current-day BOAT publication.
        publish(prefixes=("boat.",))


def validate(state=None, cards=None):
    state = state or boat.json_read(boat.STATE)
    day = boat.now_jst().date()
    cards = cards if cards is not None else boat.cached_cards(state, day)
    if state.get('date') != day.isoformat():
        raise RuntimeError('stale BOAT status')
    text = boat.FREEWIFI.read_text(encoding='utf-8-sig')
    ids = re.findall(r'^#EXTINF:.*?tvg-id="(boat\.[^"]+)"', text, re.M)
    if len(ids) != len(set(ids)):
        raise RuntimeError('duplicate BOAT playlist channel')
    if len(ids) != state.get('visible_count'):
        raise RuntimeError('BOAT playlist/status count mismatch')
    for tvg_id in ids:
        filename = next(filename for _jcd, (_name, cid, filename) in boat.VENUES.items() if cid == tvg_id)
        expected_logo = f'{BOAT_LOGO_BASE}/{filename}'
        line = next((line for line in text.splitlines() if line.startswith('#EXTINF:') and f'tvg-id="{tvg_id}"' in line), '')
        if f'tvg-logo="{expected_logo}"' not in line:
            raise RuntimeError(f'non-canonical BOAT logo: {tvg_id}')
    urls = boat.managed_playlist_urls()
    if set(urls) != set(ids):
        raise RuntimeError('missing BOAT playlist URL')
    live = {}
    for cid, url in urls.items():
        jcd = next(code for code, (_, venue_id, _) in boat.VENUES.items() if venue_id == cid)
        if url == boat.waiting_url(jcd):
            continue
        if not boat.current_day_stream(url, day):
            raise RuntimeError('previous-day or non-BOAT stream rejected')
        live[cid] = url
    if len(set(live.values())) != len(live):
        raise RuntimeError('same live stream assigned to multiple venues')
    if 'stream_ready_count' in state and len(live) != state['stream_ready_count']:
        raise RuntimeError('BOAT live/status count mismatch')
    for path in (boat.LOCAL_EPG, boat.GUIDES, Path('ganble/epg.xml')):
        if path == Path('ganble/epg.xml') and not path.exists():
            continue
        root = ET.parse(path).getroot()
        cancelled = {str(jcd).zfill(2) for jcd in (state.get('cancelled_jcd') or [])}
        for jcd, races in cards.items():
            cid = boat.VENUES[jcd][1]
            programmes = sorted((p for p in root.findall('programme')
                                 if p.get('channel') == cid and p.get('start', '').startswith(day.strftime('%Y%m%d'))),
                                key=lambda p: p.get('start'))
            titles = [p.findtext('title', '') for p in programmes]
            if boat.terminal_cancellation(races):
                confirmed = [r['race'] for r in races if r.get('official_status') in ('confirmed', 'closed_prior')]
                if not confirmed:
                    if titles != ['本日の開催は全12R中止']:
                        raise RuntimeError(f'{path}: full cancellation EPG missing: {cid}')
                    continue
                expected = max(confirmed)
                if sum(bool(re.search(r'【[０-９0-9]+Ｒ】', title)) for title in titles) != expected:
                    raise RuntimeError(f'{path}: partial cancellation race history missing: {cid}')
                if not any('中止' in title for title in titles):
                    raise RuntimeError(f'{path}: partial cancellation announcement missing: {cid}')
                if any(a.get('stop') > b.get('start') for a, b in zip(programmes, programmes[1:])):
                    raise RuntimeError(f'{path}: overlapping cancellation EPG: {cid}')
                continue
            if jcd in cancelled:
                if titles != ['本日の開催予定に変更があります']:
                    raise RuntimeError(f'{path}: cancellation EPG missing: {cid}')
                continue
            if sum(bool(re.search(r'【[０-９0-9]+Ｒ】', title)) for title in titles) != len(races):
                raise RuntimeError(f'{path}: missing/duplicate races: {cid}')
            if any("発走" in title for title in titles):
                raise RuntimeError(f'{path}: boat deadline mislabeled as race start: {cid}')
            if any(a.get('stop') > b.get('start') for a, b in zip(programmes, programmes[1:])):
                raise RuntimeError(f'{path}: overlapping EPG: {cid}')
    print(f'BOAT output validated: venues={len(cards)} visible={len(ids)}')


if __name__ == '__main__':
    import sys
    refresh_cx2()
    overlay_state(epg_only='--epg-only' in sys.argv)


