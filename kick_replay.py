#!/usr/bin/env python3
from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from html.parser import HTMLParser
from pathlib import Path

CONFIG = Path("vod5/kick_channels.json")
OUT_JSON = Path("kick_replay.json")
OUT_M3U = Path("kick_replay.m3u")
JST = timezone(timedelta(hours=9))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/140 Safari/537.36"
REPLAY_BASE = "https://kick-resolver-production.up.railway.app/kick?vod="
MAX_VODS_PER_CHANNEL = 12


def get_json(url: str):
    headers = {"User-Agent": UA, "Accept": "application/json, text/plain, */*", "Referer": "https://kick.com/", "Cache-Control": "no-cache", "Pragma": "no-cache"}
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=25) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as exc:
            print(f"GET failed {url} attempt={attempt + 1}: {exc}")
            if attempt < 2: time.sleep(2 * (attempt + 1))
    return None


class _KickVodMetaParser(HTMLParser):
    """Read the official VOD HLS URL from KICK's page metadata."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hls_url: str | None = None

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "meta" or self.hls_url:
            return
        values = {str(key).lower(): value for key, value in attrs}
        if str(values.get("property") or "").lower() != "og:video":
            return
        content = values.get("content")
        if (
            isinstance(content, str)
            and content.startswith("https://")
            and ".m3u8" in content
        ):
            self.hls_url = content


def get_vod_page_hls(vod_id: str, channel: dict) -> str | None:
    """Resolve a recording from its official page after the v1 API removal."""
    slug = str(channel.get("slug") or "").strip()
    if not slug:
        return None
    page_url = (
        "https://kick.com/"
        + urllib.parse.quote(slug, safe="")
        + "/videos/"
        + urllib.parse.quote(vod_id, safe="")
    )
    headers = {
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml",
        "Referer": f"https://kick.com/{urllib.parse.quote(slug, safe='')}",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
    }
    for attempt in range(3):
        try:
            req = urllib.request.Request(page_url, headers=headers)
            with urllib.request.urlopen(req, timeout=25) as response:
                body = response.read(4 * 1024 * 1024 + 1)
            if len(body) > 4 * 1024 * 1024:
                raise RuntimeError("KICK VOD page exceeded 4 MiB")
            parser = _KickVodMetaParser()
            parser.feed(body.decode("utf-8", "replace"))
            if parser.hls_url:
                return parser.hls_url
            raise RuntimeError("og:video HLS metadata not found")
        except Exception as exc:
            print(f"GET failed {page_url} attempt={attempt + 1}: {exc}")
            if attempt < 2:
                time.sleep(2 * (attempt + 1))
    return None

def hls_alive(url: str | None) -> bool:
    """Verify that the HLS is actually playable, not just that the master playlist exists."""
    if not url:
        return False
    headers = {
        "User-Agent": UA,
        "Accept": "application/vnd.apple.mpegurl, application/x-mpegURL, text/plain, */*",
        "Referer": "https://kick.com/",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
    }

    def fetch_text(target: str, timeout: int = 20) -> str:
        req = urllib.request.Request(target, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(262144).decode("utf-8", "replace")

    for attempt in range(2):
        try:
            master = fetch_text(url)
            if not master.lstrip().startswith("#EXTM3U"):
                raise RuntimeError("master_not_m3u8")

            media_url = url
            if "#EXT-X-STREAM-INF" in master:
                lines = [x.strip() for x in master.splitlines()]
                variants = []
                for i, line in enumerate(lines):
                    if not line.startswith("#EXT-X-STREAM-INF:"):
                        continue
                    m = re.search(r"(?:AVERAGE-)?BANDWIDTH=(\d+)", line)
                    bw = int(m.group(1)) if m else 10**12
                    j = i + 1
                    while j < len(lines) and (not lines[j] or lines[j].startswith("#")):
                        j += 1
                    if j < len(lines):
                        variants.append((bw, urllib.parse.urljoin(url, lines[j])))
                if not variants:
                    raise RuntimeError("master_has_no_variant")
                variants.sort(key=lambda x: x[0])
                media_url = variants[0][1]

            media = fetch_text(media_url)
            if not media.lstrip().startswith("#EXTM3U"):
                raise RuntimeError("media_not_m3u8")
            segments = [
                urllib.parse.urljoin(media_url, line.strip())
                for line in media.splitlines()
                if line.strip() and not line.lstrip().startswith("#")
            ]
            if not segments:
                raise RuntimeError("media_has_no_segments")

            # A stale KICK archive can still return both playlists while the
            # actual media objects are already unavailable. Probe real bytes.
            probe_targets = [segments[0]]
            if len(segments) > 2:
                probe_targets.append(segments[len(segments) // 2])
            for segment_url in probe_targets:
                seg_headers = dict(headers)
                seg_headers["Range"] = "bytes=0-1023"
                req = urllib.request.Request(segment_url, headers=seg_headers)
                with urllib.request.urlopen(req, timeout=20) as r:
                    chunk = r.read(1024)
                    if not chunk:
                        raise RuntimeError("empty_media_segment")
            return True
        except Exception as exc:
            print(f"HLS playable probe failed {url} attempt={attempt + 1}: {exc}")
            if attempt == 0:
                time.sleep(1)
    return False


def hls_completed_vod_duration(url: str | None) -> int | None:
    """Recover an archived VOD's duration when KICK API reports 0 seconds.

    Read actual EXTINF segment durations from a complete ENDLIST media
    playlist, NOT a guessed 58-minute schedule or live playlist duration.
    Bounded at 8 MiB so malformed streams cannot exhaust a GitHub runner.
    Returns None for live/incomplete/unreachable HLS or implausible lengths.
    """
    if not url or not url.startswith("https://") or ".m3u8" not in url:
        return None
    headers = {
        "User-Agent": UA,
        "Accept": "application/vnd.apple.mpegurl, application/x-mpegURL, text/plain, */*",
        "Referer": "https://kick.com/",
    }
    def download(target: str, cap: int) -> str | None:
        req = urllib.request.Request(target, headers=headers)
        with urllib.request.urlopen(req, timeout=18) as response:
            body = response.read(cap + 1)
        if len(body) > cap:
            return None
        return body.decode("utf-8", "replace")
    try:
        master = download(url, 512 * 1024)
        if not master or not master.lstrip().startswith("#EXTM3U"):
            return None
        media_url = url
        if "#EXT-X-STREAM-INF" in master:
            variants = []
            lines = [line.strip() for line in master.splitlines()]
            for i, line in enumerate(lines):
                if not line.startswith("#EXT-X-STREAM-INF:"):
                    continue
                match = re.search(r"(?:AVERAGE-)?BANDWIDTH=(\d+)", line)
                bandwidth = int(match.group(1)) if match else 10**12
                j = i + 1
                while j < len(lines) and (not lines[j] or lines[j].startswith("#")):
                    j += 1
                if j < len(lines):
                    variants.append((bandwidth,urllib.parse.urljoin(url,lines[j])))
            if not variants:
                return None
            media_url = min(variants,key=lambda x:x[0])[1]
        media = download(media_url, 8 * 1024 * 1024)
        if not media or not media.lstrip().startswith("#EXTM3U"):
            return None
        if not any(line.strip()=="#EXT-X-ENDLIST" for line in media.splitlines()):
            return None
        lengths = []
        for line in media.splitlines():
            if line.startswith("#EXTINF:"):
                token = line.split(":",1)[1].split(",",1)[0].strip()
                length = float(token)
                if not 0 < length <= 120:
                    return None
                lengths.append(length)
        if not lengths or len(lengths) > 200000:
            return None
        duration = int(round(sum(lengths)))
        if not 60 <= duration <= 7 * 24 * 3600:
            return None
        return duration
    except (OSError, ValueError, OverflowError) as exc:
        print("GCCX completed HLS duration not available:",str(exc)[:140])
        return None


def walk(value):
    if isinstance(value, dict):
        yield value
        for v in value.values(): yield from walk(v)
    elif isinstance(value, list):
        for v in value: yield from walk(v)


def first_str(obj, keys):
    for key in keys:
        value = obj.get(key)
        if isinstance(value, str) and value.strip(): return value.strip()
    return None


def looks_like_vod_id(value): return bool(value and re.fullmatch(r"[A-Za-z0-9_-]{6,120}", value))


def extract_candidates(payload):
    found, seen = [], set()
    for obj in walk(payload):
        vod_id = first_str(obj, ("uuid", "video_uuid", "videoUuid"))
        # The current channel endpoint stores the UUID under ``video`` while
        # title, duration and live state remain on the parent livestream row.
        # Keep that parent as ``raw`` so normalization does not lose metadata.
        nested_video = obj.get("video")
        if not vod_id and isinstance(nested_video, dict):
            vod_id = first_str(nested_video, ("uuid", "video_uuid", "videoUuid"))
        if not vod_id:
            candidate = obj.get("id")
            if isinstance(candidate, str) and looks_like_vod_id(candidate): vod_id = candidate
        if not looks_like_vod_id(vod_id) or vod_id in seen: continue
        blob = json.dumps(obj, ensure_ascii=False).lower()
        if not any(k in blob for k in ("video", "livestream", "duration", "thumbnail", "source", "created_at", "start")): continue
        seen.add(vod_id); found.append({"vod_id": vod_id, "raw": obj})
    return found


def iso_to_dt(text):
    if not text: return None
    try: return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except Exception: return None


def find_in_tree(value, keys):
    for obj in walk(value):
        for key in keys:
            v = obj.get(key)
            if v not in (None, ""): return v
    return None


def clean_title(value, fallback): return re.sub(r"\s+", " ", (value or fallback).replace("\n", " ").replace("\r", " ").strip())[:180]


def normalize_duration(value):
    try: raw = int(value) if isinstance(value, (int, float)) or (isinstance(value, str) and value.strip().isdigit()) else None
    except Exception: return None
    if raw is None: return None
    if raw > 7 * 24 * 60 * 60: return max(0, int(round(raw / 1000)))
    return max(0, raw)


def parse_gmcx_range(title):
    m = re.search(r"[＃#]\s*(\d+)\s*[-‐‑‒–—―〜~～]\s*(\d+)", title)
    if not m: return {}
    start, end = int(m.group(1)), int(m.group(2))
    if end < start or end - start > 100: return {}
    return {"episode_start": start, "episode_end": end, "episode_count": end-start+1}


def normalize_vod(vod_id, listed_obj, channel):
    detail = listed_obj
    listed_source = find_in_tree(
        detail,
        ("source", "playback_url", "playbackUrl", "hls_url", "hlsUrl"),
    )
    page_source = None
    if not (
        isinstance(listed_source, str)
        and listed_source.startswith(("http://", "https://"))
        and ".m3u8" in listed_source
    ):
        page_source = get_vod_page_hls(vod_id, channel)
    if not page_source and not listed_source:
        # Compatibility fallback for any channel still served by the legacy
        # endpoint. KICK's current pages are the primary source as of Dec 2026.
        detail = (
            get_json(
                f"https://kick.com/api/v1/video/{urllib.parse.quote(vod_id)}"
            )
            or listed_obj
        )
    title = find_in_tree(detail, ("session_title", "title", "name"))
    created = find_in_tree(detail, ("created_at", "start_time", "started_at", "startTime"))
    end = find_in_tree(detail, ("ended_at", "end_time", "stopped_at", "endTime"))
    duration = find_in_tree(detail, ("duration", "duration_seconds", "length"))
    thumbnail = find_in_tree(detail, ("thumbnail", "thumbnail_url", "thumbnailUrl", "preview", "preview_url"))
    source = page_source or find_in_tree(
        detail,
        ("source", "playback_url", "playbackUrl", "hls_url", "hlsUrl"),
    )
    is_live = find_in_tree(detail, ("is_live", "isLive"))

    created_dt, end_dt = iso_to_dt(created if isinstance(created, str) else None), iso_to_dt(end if isinstance(end, str) else None)
    if created_dt and not created_dt.tzinfo:
        created_dt = created_dt.replace(tzinfo=timezone.utc)
    if end_dt and not end_dt.tzinfo:
        end_dt = end_dt.replace(tzinfo=timezone.utc)

    duration_s = normalize_duration(duration)
    if duration_s is None and created_dt and end_dt:
        duration_s = max(0, int((end_dt - created_dt).total_seconds()))

    source_url = source.strip() if isinstance(source, str) else None
    source_ok = bool(
        source_url
        and source_url.startswith(("http://", "https://"))
        and ".m3u8" in source_url
    )
    source_alive = hls_alive(source_url) if source_ok else False
    if (str(channel.get("tvg_id") or "").startswith("kick.gccx")
        and source_alive and (duration_s is None or duration_s < 60)):
        # KICK sometimes retains is_live=True and duration=0 for a recording
        # that has already finished. HLS ENDLIST is stronger evidence than
        # a stale API flag. Without ENDLIST, do not publish an ongoing live VOD.
        measured = hls_completed_vod_duration(source_url)
        if measured is not None:
            print("GCCX_DURATION_FROM_COMPLETED_HLS",str(vod_id)[:12],measured)
            duration_s = measured
            is_live = False
    # A duration of zero, live item, or dead HLS source is not publishable.
    # Dead archives disappear cleanly instead of poisoning the whole VOD block.
    ready_for_publish = bool(
        source_alive
        and int(duration_s or 0) >= 60
        and is_live is not True
    )

    mode = "gmcx-ai" if str(channel.get("tvg_id") or "").startswith("kick.gccx") else "generic-vod"
    clean = clean_title(title if isinstance(title, str) else None, channel.get("name") or "KICK VOD")
    resolver_url = REPLAY_BASE + urllib.parse.quote(vod_id)
    item = {
        "tvg_id": channel.get("tvg_id"),
        "channel_name": channel.get("name"),
        "slug": channel.get("slug"),
        "vod_id": vod_id,
        "title": clean,
        "created_at": created_dt.astimezone(JST).isoformat() if created_dt else None,
        "ended_at": end_dt.astimezone(JST).isoformat() if end_dt else None,
        "duration_seconds": duration_s,
        # KICK thumbnail query strings are short-lived AWS signatures. Store
        # only the stable object URL so hourly refreshes don't create no-op commits.
        "thumbnail": thumbnail.split("?", 1)[0] if isinstance(thumbnail, str) else None,
        "is_live": is_live if isinstance(is_live, bool) else None,
        "source_url": source_url if source_ok else None,
        "playable": source_alive,
        "ready_for_publish": ready_for_publish,
        # Whole VODs can go directly to KICK HLS. The stable Railway resolver is kept
        # only as a fallback and for chapter/clip slicing.
        "replay_url": source_url if ready_for_publish else resolver_url,
        "resolver_url": resolver_url,
        "analysis_mode": mode,
        "chapter_status": "pending" if mode == "gmcx-ai" else "not_required",
    }
    item.update(parse_gmcx_range(clean) if mode == "gmcx-ai" else {})
    return item


def fetch_channel_vods(channel):
    slug=str(channel.get("slug") or "").strip()
    if not slug: return []
    candidates=[]
    for url in (f"https://kick.com/api/v2/channels/{urllib.parse.quote(slug)}/videos/latest", f"https://kick.com/api/v2/channels/{urllib.parse.quote(slug)}/videos"):
        payload=get_json(url)
        if payload is not None:
            candidates=extract_candidates(payload)
            if candidates: break
    out=[]
    for item in candidates[:MAX_VODS_PER_CHANNEL]:
        try: out.append(normalize_vod(item["vod_id"],item["raw"],channel))
        except Exception as exc: print(f"normalize failed {slug} {item.get('vod_id')}: {exc}")
    return out


def build_m3u(vods, config_by_id):
    lines = ["#EXTM3U"]
    for item in vods:
        if not item.get("ready_for_publish"):
            continue
        cfg = config_by_id.get(str(item.get("tvg_id"))) or {}
        created = item.get("created_at") or "日時不明"
        try:
            created_label = datetime.fromisoformat(created).strftime("%m/%d %H:%M")
        except Exception:
            created_label = created
        title = item.get("title") or item.get("channel_name") or "KICK VOD"
        display = f"📼 {title}（{created_label}）"
        logo = cfg.get("logo") or item.get("thumbnail") or ""
        vod_id = item.get("vod_id")
        tvg = f"{item.get('tvg_id')}.replay.{str(vod_id)[:12]}"
        lines.append(f'#EXTINF:-1 group-title="VOD" tvg-id="{tvg}" tvg-logo="{logo}",{display}')
        lines.append(str(item.get("replay_url")))
    return "\n".join(lines) + "\n"


def main():
    config = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    channels = [x for x in config if isinstance(x, dict) and x.get("tvg_id")]
    all_vods = []
    status = []
    for channel in channels:
        vods = fetch_channel_vods(channel)
        all_vods.extend(vods)
        status.append({
            "tvg_id": channel.get("tvg_id"),
            "name": channel.get("name"),
            "slug": channel.get("slug"),
            "vod_count": len(vods),
        })
        print(channel.get("name"), "VODs:", len(vods))

    all_vods.sort(key=lambda x: x.get("created_at") or "", reverse=True)
    core = {"resolver": REPLAY_BASE, "channels": status, "vods": all_vods}
    generated_at = datetime.now(JST).isoformat()

    # Preserve generated_at when nothing meaningful changed. This keeps the
    # hourly watcher from committing and redeploying Railway for timestamp-only
    # refreshes.
    if OUT_JSON.exists():
        try:
            previous = json.loads(OUT_JSON.read_text(encoding="utf-8"))
            previous_core = {k: v for k, v in previous.items() if k != "generated_at"}
            if previous_core == core and previous.get("generated_at"):
                generated_at = previous["generated_at"]
        except Exception:
            pass

    payload = {"generated_at": generated_at, **core}
    OUT_JSON.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    OUT_M3U.write_text(
        build_m3u(all_vods, {str(x.get("tvg_id")): x for x in channels}),
        encoding="utf-8",
    )
    print(f"KICK VOD catalog: {len(all_vods)} VODs")
    return 0

if __name__ == "__main__": raise SystemExit(main())
