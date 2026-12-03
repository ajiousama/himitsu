"""Read public YouTube watch metadata only. Never resolve media URLs."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import re
from urllib.request import Request, urlopen

YT = "https://www.youtube.com"
VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


def page(url):
    req = Request(url, headers={"Accept": "text/html", "Cache-Control": "no-cache"})
    with urlopen(req, timeout=9) as response:
        return response.read(5_000_000).decode("utf-8", errors="replace")


def page_object(html, name):
    marker = re.search(r"\b" + name + r"\s*=\s*", html)
    if marker:
        return json.JSONDecoder().raw_decode(html[marker.end():])[0]
    raise ValueError("missing public YouTube metadata")


def timestamp(value):
    try:
        if str(value).isdigit():
            return int(value)
        return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None


def watch_info(html, video_id, channel_id, now):
    data = page_object(html, "ytInitialPlayerResponse")
    player = data.get("playabilityStatus") or {}
    details = data.get("videoDetails") or {}
    micro = (data.get("microformat") or {}).get("playerMicroformatRenderer") or {}
    if (details.get("channelId") or micro.get("externalChannelId")) != channel_id:
        return None
    if (details.get("videoId") or video_id) != video_id:
        return None
    event = micro.get("liveBroadcastDetails") or {}
    slate = ((player.get("liveStreamability") or {}).get("liveStreamabilityRenderer") or {}).get("offlineSlate") or {}
    start = timestamp(event.get("startTimestamp") or
                      (slate.get("liveStreamOfflineSlateRenderer") or {}).get("scheduledStartTime"))
    end = timestamp(event.get("endTimestamp"))
    name = (details.get("title") or (micro.get("title") or {}).get("simpleText") or "").strip()
    if not name:
        return None
    if end and start and end > start and end <= now:
        status = "post_live"
    elif player.get("status") == "OK" and (event.get("isLiveNow") or details.get("isLive")):
        status = "is_live"
    elif start and start > now and (event or details.get("isUpcoming") or slate):
        status = "is_upcoming"
    else:
        return None
    return {"id": video_id, "title": name, "live_status": status,
            "timestamp": start, "release_timestamp": start, "end_timestamp": end}


def listing_ids(html):
    root = page_object(html, "ytInitialData")
    candidates = []

    def visit(node):
        if isinstance(node, list):
            for value in node:
                visit(value)
        elif isinstance(node, dict):
            video = node.get("videoRenderer") or node.get("gridVideoRenderer")
            lockup = node.get("lockupViewModel")
            if isinstance(video, dict):
                candidates.append(video.get("videoId"))
            if isinstance(lockup, dict) and lockup.get("contentType") == "LOCKUP_CONTENT_TYPE_VIDEO":
                candidates.append(lockup.get("contentId"))
            for value in node.values():
                if isinstance(value, (list, dict)):
                    visit(value)

    visit(root.get("contents", {}))
    return list(dict.fromkeys(v for v in candidates if isinstance(v, str) and VIDEO_ID.fullmatch(v)))


def detect(channel_id, known_ids, fetch=page, now=None):
    """One bounded pass; unverified or unavailable status is not a live signal."""
    now = int(datetime.now(timezone.utc).timestamp()) if now is None else now
    try:
        found = listing_ids(fetch(f"{YT}/channel/{channel_id}/streams"))
    except (OSError, ValueError):
        found = []
    candidates = list(dict.fromkeys(v for v in [*known_ids, *found[:6]]
                                   if isinstance(v, str) and VIDEO_ID.fullmatch(v)))[:9]

    def check(vid):
        try:
            return watch_info(fetch(f"{YT}/watch?v={vid}"), vid, channel_id, now)
        except (OSError, ValueError):
            return None

    with ThreadPoolExecutor(max_workers=6) as pool:
        return [row for row in pool.map(check, candidates) if row]


def vertical(row):
    title = row["title"].lower()
    return any(word in title for word in ("縦型", "縦配信", "vertical", "shorts"))


def select(rows, day, jst, current_id=None):
    if live := [r for r in rows if r["live_status"] == "is_live"]:
        return min(live, key=lambda r: (vertical(r), -(r["timestamp"] or 0)))
    if upcoming := [r for r in rows if r["live_status"] == "is_upcoming"]:
        return min(upcoming, key=lambda r: (vertical(r), r["timestamp"]))
    ended = [r for r in rows if r["live_status"] == "post_live"
             and (r["id"] == current_id or datetime.fromtimestamp(r["timestamp"], jst).date() == day)]
    return min(ended, key=lambda r: (vertical(r), -(r["end_timestamp"] or 0))) if ended else None
