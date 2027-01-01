"""Race timestamps are independent of the XMLTV programme's lead-in start."""
from datetime import datetime, timedelta, timezone, time
import re
import unicodedata

JST = timezone(timedelta(hours=9))
FIRST_RACE_LEAD_MINUTES = 30
END_GRACE_MINUTES = 45
NORMALIZE = str.maketrans('０１２３４５６７８９：Ｒ', '0123456789:R')


BOAT_MODE_LABEL = {'morning': 'モーニング', 'day': 'デイ', 'night': 'ナイター', 'midnight': 'ミッドナイト'}

def boat_mode(first, last, meeting_title=''):
    """Use official meeting names first; late closing times are the fallback.

    Midnight BOAT starts before 19:00, unlike midnight keirin. Normal night
    races finish around 21:00; a complete late-night card through 22:00+
    is classified separately even when cached race titles omit the event.
    """
    title = unicodedata.normalize('NFKC', str(meeting_title or '')).upper()
    if re.search(r'ミッドナイト|(?<![A-Z])MN(?:BR|\s*ボートレース)', title):
        return 'midnight'
    def minutes(value):
        if isinstance(value, datetime):
            return value.hour * 60 + value.minute
        m = re.fullmatch(r'(\d{1,2}):([0-5]\d)', str(value or ''))
        return int(m[1])*60 + int(m[2]) if m else -1
    a, b = minutes(first), minutes(last)
    if a >= 16*60 and b >= 22*60:
        return 'midnight'
    if 0 <= a < 10*60:
        return 'morning'
    if b >= 20*60 or a >= 14*60:
        return 'night'
    return 'day'


def keirin_emergency_cancelled(cid, day):
    """One-day JKA nationwide cancellation (2026-12-24 JST)."""
    return cid.startswith('keirin.') and day.isoformat() == '2026-12-24'


def race_time(programme):
    raw_title = (programme.findtext('title') or '').strip()
    # Boat grids use the official closing clock, not the actual race start.
    suffix = r'(?:締切|発走)' if programme.get('channel', '').startswith('boat.') else '発走'
    # EPG guidance/waiting rows can mention the first race clock but are not the
    # race programme itself. Keep them out of race-boundary normalization.
    if (
        ('本日' in raw_title and '開催' in raw_title and re.search(rf'1\s*[ＲR].*{suffix}', raw_title))
        or '開催待ち' in raw_title
        or raw_title.startswith('⏳ 待機')
    ):
        return None
    title = raw_title.translate(NORMALIZE)
    number = re.search(r'(\d{1,2})\s*R', title, re.I)
    clock = re.search(rf'(\d{{1,2}}):([0-5]\d)\s*{suffix}', title)
    if not number or not clock:
        return None
    hour, minute = map(int, clock.groups())
    if hour > 47:
        return None
    try:
        anchor = datetime.strptime(programme.get('stop'), '%Y%m%d%H%M%S %z').astimezone(JST)
    except (ValueError, TypeError):
        return None
    # A programme ends shortly after its advertised race. Its start can be
    # hours earlier, even on the previous calendar day.
    candidates = [datetime.combine(anchor.date() + timedelta(days=d), time(hour % 24, minute), JST)
                  for d in (-1, 0, 1)]
    actual = min(candidates, key=lambda dt: abs((anchor - dt).total_seconds()))
    meeting_day = actual.date() - timedelta(days=hour // 24)
    return {'race': int(number.group(1)), 'dt': actual, 'day': meeting_day,
            'start': f'{hour:02d}:{minute:02d}', 'stop': max(anchor, actual + timedelta(minutes=3))}
