#!/usr/bin/env python3
import argparse
import datetime as dt
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import parse_qsl, urljoin, urlsplit

from http.cookiejar import CookieJar
from urllib.error import HTTPError, URLError
from urllib.request import Request, HTTPCookieProcessor, build_opener

FRONT = "https://channel.rakuten.co.jp"
API = "https://backendapi.channel.rakuten.co.jp/platform/content/channels"
PLAYLIST = Path("rakuten/playlist.m3u")
STATUS = Path("rakuten/live_refresh_status.json")
NEEDS_BROWSER = Path("rakuten/needs_browser_refresh")

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/154 Safari/537.36"
HEADERS = {
    "User-Agent": UA,
    "Accept": "application/vnd.apple.mpegurl,application/x-mpegURL,application/json,text/plain,*/*",
    "Origin": FRONT,
    "Referer": FRONT + "/",
}

TARGETS = {
    135: {"tvg_id": "rch_30",  "title": "鉄道・旅"},
    134: {"tvg_id": "rch_35",  "title": "パチンコ・パチスロ"},
    130: {"tvg_id": "rch_37",  "title": "エンタメ～テレDEEP"},
    137: {"tvg_id": "rch_86",  "title": "ワンニャンチャンネル"},
    136: {"tvg_id": "rch_46",  "title": "釣り"},
    125: {"tvg_id": "rch_125", "title": "セクシーエンタメチャンネル"},
    124: {"tvg_id": "rch_124", "title": "おとなの歓楽街 by MEN’S NECO"},
    121: {"tvg_id": "rch_41",  "title": "アイドル・グラビア"},
    123: {"tvg_id": "rch_123", "title": "刺激ストロング"},
    122: {"tvg_id": "rch_122", "title": "映画（年齢制限あり）"},
}

GENERAL_TARGETS = {135, 134, 130, 137, 136}
PUBLIC_QUERY_KEYS = {
    "ads.country", "ads.custom_device_type", "ads.language",
    "ads.rtv_channel_name", "ads.rtv_content_id", "ads.stream_type",
    "channel_id", "publishing_platform_id", "tenant_identifier",
}


def public_catalog_manifest(url):
    """Accept only the public master from the official catalogue.
    Do not persist a player session, signed URL, child playlist or token.
    """
    try:
        p = urlsplit(url)
        keys = [k for k, _ in parse_qsl(p.query, keep_blank_values=True)]
        return (p.scheme == "https" and p.hostname is not None
                and p.hostname.endswith(".fast.rakuten.tv")
                and p.port in (None, 443) and p.username is None and p.password is None
                and p.path.endswith("/master.m3u8") and "session" not in p.path.lower()
                and not p.fragment and len(keys) == len(set(keys))
                and set(keys) <= PUBLIC_QUERY_KEYS)
    except (TypeError, ValueError):
        return False


def first_media_uri(text):
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    for i, line in enumerate(lines):
        if line.startswith("#EXT-X-STREAM-INF"):
            for nxt in lines[i + 1:]:
                if not nxt.startswith("#"):
                    return nxt, "child"
    for line in lines:
        if not line.startswith("#"):
            return line, "segment"
    return None, None

def new_session():
    return build_opener(HTTPCookieProcessor(CookieJar()))


def get(session, url, max_bytes=131072):
    try:
        with session.open(Request(url, headers=HEADERS), timeout=20) as r:
            return r.status, r.geturl(), r.read(max_bytes), dict(r.headers)
    except HTTPError as e:
        return e.code, e.geturl(), b"", dict(e.headers)


def probe_hls(session, url, *, check_segment):
    """Require master + playable child manifest, and media for general channels.
    Age-rated channels are checked at the metadata level only.
    """
    try:
        code, final, data, _ = get(session, url)
        if code != 200:
            return False, f"master_http_{code}"
        text = data.decode("utf-8", "ignore")
        if not text.lstrip().startswith("#EXTM3U"):
            return False, "non_hls"
        media, kind = first_media_uri(text)
        if not media:
            return False, "manifest_without_media"
        if kind == "child":
            code, child_url, data, _ = get(session, urljoin(final, media))
            if code != 200:
                return False, f"child_http_{code}"
            child = data.decode("utf-8", "ignore")
            if not child.lstrip().startswith("#EXTM3U"):
                return False, "child_non_hls"
            media, kind = first_media_uri(child)
            if not media or kind != "segment" or "#EXTINF:" not in child:
                return False, "child_without_segments"
            final = child_url
        elif "#EXTINF:" not in text:
            return False, "media_without_segments"
        if not check_segment:
            return True, "live_playlist_metadata"
        code, _, data, _ = get(session, urljoin(final, media), 32768)
        if code != 200 or not data:
            return False, f"segment_http_{code}" if code != 200 else "empty_segment"
        return True, "segment"
    except (URLError, TimeoutError) as e:
        return False, type(e).__name__
    except Exception as e:
        return False, "error_" + type(e).__name__


def fetch_channels(session):
    code, _, data, _ = get(session, API + "?platform=WEB", 2 * 1024 * 1024)
    if code != 200:
        raise RuntimeError(f"R Channel API returned HTTP {code}")
    payload = json.loads(data)
    if payload.get("status") not in (None, 200) or not isinstance(payload.get("data"), list):
        raise RuntimeError("R Channel API returned no channel data")
    return {int(x["id"]): x for x in payload["data"] if isinstance(x, dict) and str(x.get("id", "")).isdigit()}


def current_url_by_tvg_id(text, tvg_id):
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("#EXTINF") and f'tvg-id="{tvg_id}"' in line:
            j = i + 1
            while j < len(lines) and (not lines[j].strip() or lines[j].startswith("#")):
                j += 1
            return lines[j].strip() if j < len(lines) else None
    return None

def replace_url_by_tvg_id(text, tvg_id, new_url):
    lines = text.splitlines()
    changed = False
    for i, line in enumerate(lines):
        if line.startswith("#EXTINF") and f'tvg-id="{tvg_id}"' in line:
            j = i + 1
            while j < len(lines) and (not lines[j].strip() or lines[j].startswith("#")):
                j += 1
            if j < len(lines) and lines[j].strip() != new_url:
                lines[j] = new_url
                changed = True
            break
    suffix = "\n" if text.endswith("\n") else ""
    return "\n".join(lines) + suffix, changed

def main():
    ap = argparse.ArgumentParser()
    # Legacy CLI flags are accepted for existing workflows, but no player
    # sessions are captured, replayed or published.
    ap.add_argument("--browser-json", default="", help=argparse.SUPPRESS)
    ap.add_argument("--api-only", action="store_true")
    args = ap.parse_args()

    now = dt.datetime.now(dt.timezone.utc)
    channels = fetch_channels(new_session())
    original = PLAYLIST.read_text(encoding="utf-8-sig")
    updated = original
    report = {
        "checked_at_utc": now.isoformat(),
        "source": API + "?platform=WEB",
        "channels": {},
        "all_resolved": True,
    }

    def check_item(pair):
        channel_id, meta = pair
        item = channels.get(channel_id) or {}
        entry = {
            **meta,
            "api_id": channel_id,
            "api_title": item.get("title"),
            "rating": item.get("rating"),
            "genre": item.get("genreName"),
            "changed": False,
        }
        base = str(item.get("manifestUrl") or "").strip()
        if not item:
            ok, reason = False, "missing_from_api"
        elif not public_catalog_manifest(base):
            ok, reason = False, "not_public_catalog_master"
        else:
            ok, reason = probe_hls(new_session(), base, check_segment=channel_id in GENERAL_TARGETS)
        entry.update(ok=ok, reason=reason, selected_source="official_catalog" if ok else None,
                     attempts=[{"source": "official_catalog", "ok": ok, "reason": reason}])
        return channel_id, entry, base if ok else None

    with ThreadPoolExecutor(max_workers=5) as workers:
        results = list(workers.map(check_item, TARGETS.items()))
    for channel_id, entry, base in results:
        current = current_url_by_tvg_id(updated, entry["tvg_id"])
        if not current:
            entry.update(ok=False, reason="missing_playlist_entry", selected_source=None)
        if entry["ok"]:
            updated, entry["changed"] = replace_url_by_tvg_id(updated, entry["tvg_id"], base)
        else:
            entry["kept_previous"] = bool(current)
            report["all_resolved"] = False
        report["channels"][str(channel_id)] = entry

    STATUS.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # Prevent the old browser-capture fallback from storing temporary sessions.
    NEEDS_BROWSER.unlink(missing_ok=True)
    if updated != original:
        PLAYLIST.write_text(updated, encoding="utf-8", newline="\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
