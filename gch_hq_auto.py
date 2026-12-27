#!/usr/bin/env python3
"""Refresh the three regional HQ wrappers using HLS and video dimensions.

Candidate slots 3–8 are the existing regional diagnostic's same-channel quality
slots. Never change authentication parameters, channel IDs, audio URLs, MAIN,
5002, LQ, or the FreeWiFi catalogue. Only inspect video dimensions; never sample or output audio/media.
"""
import json
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse, urljoin
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, HTTPRedirectHandler
from zoneinfo import ZoneInfo

HOST = "variants.streaks.jp"
MAX_MANIFEST = 128 * 1024
MAX_INIT = 512 * 1024
REGIONS = {
    "EAST": ("jra.east", "gch_east_master.m3u8", "gch_east_LQ.m3u8", "gch_east_1080p_test.m3u8"),
    "WEST": ("jra.west", "gch_west_master.m3u8", "gch_west_LQ.m3u8", "gch_west_1080p_test.m3u8"),
    "LOCAL": ("jra.hokkaido", "gch_hokkaido_master.m3u8", "gch_hokkaido_LQ.m3u8", "gch_local_1080p_test.m3u8"),
}
SLOT = re.compile(r"/manifest_([3-8])\.m3u8(?=\?|$)")


def allowed(url):
    p = urlparse(url)
    return (p.scheme == "https" and p.hostname == HOST and not p.username
            and not p.password and p.port in (None, 443))


def candidate_key(url):
    if not allowed(url) or not SLOT.search(url):
        raise ValueError("unrecognized regional video reference")
    # Preserve every other path component and every query parameter verbatim.
    return SLOT.sub("/manifest_SLOT.m3u8", url, count=1)


def get_video(text):
    lines = text.splitlines()
    if sum(line.startswith("#EXT-X-STREAM-INF:") for line in lines) != 1:
        raise ValueError("expected one variant")
    if sum(line.startswith("#EXT-X-MEDIA:") and "TYPE=AUDIO" in line for line in lines) != 1:
        raise ValueError("expected existing separate audio reference")
    urls = [line.strip() for line in lines if line.strip() and not line.startswith("#")]
    if len(urls) != 1:
        raise ValueError("expected one configured video reference")
    candidate_key(urls[0])
    return urls[0]


def candidates(current, additional):
    key = candidate_key(current)
    found = [current]
    for value in additional:
        if candidate_key(value) == key and value not in found:
            found.append(value)
    # These are the already documented same-channel diagnostic quality slots.
    # Do not alter the upstream token, host, channel or other path components.
    for number in range(3, 9):
        value = SLOT.sub(f"/manifest_{number}.m3u8", current, count=1)
        if value not in found:
            found.append(value)
    return found


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(url, limit, byte_range=None, manifest=False):
    if not allowed(url):
        raise ValueError("outside configured origin")
    if manifest and not urlparse(url).path.endswith(".m3u8"):
        raise ValueError("not an HLS manifest")
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/vnd.apple.mpegurl" if manifest else "application/octet-stream"}
    if byte_range:
        headers["Range"] = f"bytes={byte_range[0]}-{byte_range[1]}"
    with build_opener(NoRedirect).open(Request(url, headers=headers), timeout=8) as response:
        if byte_range and (response.status != 206 or not response.headers.get("Content-Range", "").startswith(f"bytes {byte_range[0]}-{byte_range[1]}/")):
            raise ValueError("initialization byte range not honored")
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("metadata exceeds bound")
        return data


def init_reference(manifest, url):
    if not manifest.startswith("#EXTM3U") or "#EXT-X-ENDLIST" in manifest:
        raise ValueError("not current live HLS")
    if not re.search(r"(?m)^#EXTINF:|^#EXT-X-PART:", manifest):
        raise ValueError("no live media listed")
    # The last initialization map applies to the newest media. Never request any media segment.
    maps = [line for line in manifest.splitlines() if line.startswith("#EXT-X-MAP:")]
    if not maps:
        raise ValueError("no fMP4 initialization metadata")
    line = maps[-1]
    match = re.search(r'URI="([^"]+)"', line)
    if not match:
        raise ValueError("missing initialization URI")
    uri = urljoin(url, match.group(1))
    if not allowed(uri):
        raise ValueError("different initialization origin")
    span = re.search(r'BYTERANGE="(\d+)@(\d+)"', line)
    if "BYTERANGE=" in line and not span:
        raise ValueError("unknown initialization range")
    if span:
        length, start = int(span.group(1)), int(span.group(2))
        if not 0 < length <= MAX_INIT:
            raise ValueError("initialization range too large")
        return uri, (start, start + length - 1)
    return uri, None


def initialization_only(data):
    """Reject playable media boxes; the ISO-BMFF input must contain metadata only."""
    pos, seen = 0, set()
    while pos + 8 <= len(data):
        size = int.from_bytes(data[pos:pos+4], "big")
        box = data[pos+4:pos+8]
        if size == 1:
            if pos + 16 > len(data):
                return False
            size = int.from_bytes(data[pos+8:pos+16], "big")
            if size < 16:
                return False
        if size < 8 or pos + size > len(data) or box in (b"mdat", b"moof"):
            return False
        if box not in (b"ftyp", b"moov", b"free", b"skip", b"wide", b"uuid", b"sidx"):
            return False
        seen.add(box)
        pos += size
    return pos == len(data) and b"moov" in seen


def probe_init(data):
    if not initialization_only(data):
        return None
    with tempfile.NamedTemporaryFile(suffix=".mp4") as f:
        f.write(data)
        f.flush()
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries",
             "stream=codec_type,codec_name,width,height", "-of", "json", f.name],
            capture_output=True, text=True, timeout=8)
        if result.returncode:
            return None
        streams = json.loads(result.stdout).get("streams") or []
        video = [x for x in streams if x.get("codec_type") == "video"]
        if len(video) != 1 or any(x.get("codec_type") == "audio" for x in streams):
            return None
        v = video[0]
        if v.get("codec_name") != "h264":
            return None  # keep the existing H264/AAC master pairing
        return (int(v.get("width") or 0), int(v.get("height") or 0))


def probe_transport_video(url, manifest):
    """Inspect video dimensions on the existing regional sports video variant.
    No audio stream is selected, decoded, sampled, saved, or output."""
    if not manifest.startswith("#EXTM3U") or "#EXT-X-ENDLIST" in manifest:
        print("GCH HQ transport: not current live media playlist", flush=True)
        return None
    if any(not re.search(r"METHOD=NONE(?:,|$)",line) for line in manifest.splitlines() if line.startswith("#EXT-X-KEY:")):
        print("GCH HQ transport: encrypted media not probed", flush=True)
        return None
    if not re.search(r"(?m)^#EXTINF:", manifest):
        print("GCH HQ transport: no media segment entries", flush=True)
        return None
    segments = [line.strip() for line in manifest.splitlines()
                if line.strip() and not line.startswith("#")]
    if not segments:
        print("GCH HQ transport: no media URI", flush=True)
        return None
    # Only provider-owned video CDN origins, never arbitrary third-party hosts.
    for line in segments:
        parsed = urlparse(urljoin(url, line))
        if (parsed.scheme != "https" or not parsed.hostname or
            not parsed.hostname.endswith(".streaks.jp") or parsed.username or parsed.password):
            print("GCH HQ transport: external media CDN metadata:", parsed.hostname if parsed.hostname and re.fullmatch(r"[a-zA-Z0-9.-]+",parsed.hostname) else "invalid", flush=True)
            return None
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-rw_timeout", "6000000",
         "-analyzeduration", "1500000", "-probesize", "524288",
         "-select_streams", "v:0", "-show_entries", "stream=codec_type,codec_name,width,height",
         "-of", "json", url], capture_output=True, text=True, timeout=15)
    if result.returncode:
        print("GCH HQ transport: video metadata probe returned nonzero", flush=True)
        return None
    streams = json.loads(result.stdout).get("streams") or []
    video = [s for s in streams if s.get("codec_type") == "video" and s.get("codec_name") == "h264"]
    if len(video) != 1:
        print("GCH HQ transport: no validated H264 video track", flush=True)
        return None
    return (int(video[0].get("width") or 0), int(video[0].get("height") or 0))


def measure(url):
    slot = SLOT.search(url)
    slot_label = slot.group(1) if slot else "configured"
    stage = "manifest"
    try:
        manifest = fetch(url, MAX_MANIFEST, manifest=True).decode("utf-8-sig")
        if "#EXT-X-MAP:" not in manifest:
            stage = "video dimensions"
            value = probe_transport_video(url, manifest)
            print(f"GCH HQ metadata: slot={slot_label} transport video dimensions={value}", flush=True)
            return value
        stage = "initialization reference"
        uri, span = init_reference(manifest, url)
        stage = "initialization metadata"
        data = fetch(uri, MAX_INIT, byte_range=span)
        stage = "video dimensions"
        value = probe_init(data)
        if value is None:
            print(f"GCH HQ metadata: slot={slot_label} no verified separate H264 dimensions", flush=True)
        return value
    except HTTPError as error:
        print(f"GCH HQ metadata: slot={slot_label} {stage} HTTP {error.code}", flush=True)
    except URLError:
        print(f"GCH HQ metadata: slot={slot_label} {stage} network error", flush=True)
    except Exception as error:
        print(f"GCH HQ metadata: slot={slot_label} {stage} {type(error).__name__}", flush=True)
    return None  # no URLs, credentials or media bytes in logs


def choose(current, choices, measure_fn=measure):
    actual = measure_fn(current)
    if actual == (1920, 1080):
        return current, actual, "current HQ verified"
    others = [x for x in choices if x != current]
    # Keep bounded concurrent checks; none can read time-sequenced media.
    with ThreadPoolExecutor(max_workers=2) as pool:
        matches = list(pool.map(measure_fn, others))
    for value, resolution in zip(others, matches):
        if resolution == (1920, 1080):
            # Require an independent second fresh metadata read before switching.
            if measure_fn(value) == (1920, 1080):
                return value, resolution, "verified 1080p alternate"
    return current, actual, "no verified 1080p alternate; unchanged"


def active_regions(status, now):
    if not status.get("jra_race_day"):
        return []
    try:
        generated = datetime.fromisoformat(status["generated_at"])
        if generated.tzinfo is None or generated.astimezone(now.tzinfo).date() != now.date():
            return []
        if not 9 <= now.hour <= 17:
            return []
        out = []
        for label, (cid, *_rest) in REGIONS.items():
            if cid not in status.get("active_ids", []):
                continue
            end = datetime.fromisoformat(status["regional_end_at"][cid])
            if end.tzinfo is not None and now < end:
                out.append(label)
        return out
    except (ValueError, KeyError, TypeError):
        return []


def refresh_region(label, root=Path("."), measure_fn=measure):
    _, hq, lq, test = REGIONS[label]
    path = root / hq
    text = path.read_text(encoding="utf-8")
    current = get_video(text)
    additional = []
    for fname in (lq, test):
        try:
            additional.append(get_video((root / fname).read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    choices = candidates(current, additional)
    # The separate existing audio slot is never a video quality candidate.
    audio_line = next(line for line in text.splitlines() if line.startswith("#EXT-X-MEDIA:") and "TYPE=AUDIO" in line)
    audio_uri = re.search(r'URI="([^"]+)"', audio_line)
    audio_slot = SLOT.search(audio_uri.group(1)) if audio_uri else None
    if audio_slot:
        choices = [u for u in choices if SLOT.search(u).group(1) != audio_slot.group(1)]
    if current not in choices:
        raise ValueError("configured video collides with separate audio slot")
    value, resolution, reason = choose(current, choices, measure_fn)
    if value != current:
        # Replace only the exact video line. Keep the original audio and every other byte.
        lines = text.splitlines(keepends=True)
        indices = [i for i,line in enumerate(lines) if line.strip() == current and not line.startswith("#")]
        if len(indices) != 1:
            raise ValueError("ambiguous configured video")
        i = indices[0]
        lines[i] = lines[i].replace(current, value, 1)
        updated = "".join(lines)
        if get_video(updated) != value:
            raise ValueError("updated master failed integrity check")
        path.write_text(updated, encoding="utf-8")
    return {"channel":label, "resolution":list(resolution) if resolution else None,
            "action":"updated" if value != current else "unchanged","reason":reason}


def main():
    now = datetime.now(ZoneInfo("Asia/Tokyo"))
    status = json.loads(Path("today_jra_status.json").read_text(encoding="utf-8-sig"))
    labels = active_regions(status, now)
    if not labels:
        print("GCH HQ: no current active race-day regional channels; no changes")
        return
    for label in labels:
        try:
            result = refresh_region(label)
        except (OSError, ValueError):
            result = {"channel":label,"action":"unchanged","reason":"invalid or missing verified metadata"}
        print("GCH HQ:", json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()

