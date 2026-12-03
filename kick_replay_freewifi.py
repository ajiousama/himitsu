#!/usr/bin/env python3
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import quote

from gmcx_long_nav import build_time_navigation_entries, build_video_observed_opening_entries

FREEWIFI = Path("freewifi")
VOD5 = Path("vod5/playlist.m3u")
VOD5_COMPAT = Path("VOD5")
FREEWIFI_SPECIALS = Path("vod5/freewifi_specials.m3u")
REPLAY_M3U = Path("kick_replay.m3u")
REPLAY_JSON = Path("kick_replay.json")
GMCX_M3U = Path("kick_gmcx_chapters.m3u")
GMCX_JSON = Path("kick_gmcx_chapters.json")
CONTRAST_DB = Path("logos/contrast_sources.json")
RAW_BASE = "https://raw.githubusercontent.com/ajiousama/himitsu/main"

START = "# === KICK_REPLAY_START ==="
END = "# === KICK_REPLAY_END ==="
LONG_START = "# === GMCX_LONG_VOD_START ==="
LONG_END = "# === GMCX_LONG_VOD_END ==="
VOD5_START = "# === VOD5_CATALOG_START ==="
VOD5_END = "# === VOD5_CATALOG_END ==="
FREEWIFI_SPECIAL_IDS = {
    "kick.gmcx.special.2013-paris",
    "kick.gmcx.special.2013-budokan",
    "kick.gmcx.special.2013-famicom30-live",
    "kick.gmcx.special.2013-terrestrial-live",
    "kick.gmcx.special.2012-in-asia",
    "kick.gmcx.special.2012-last30s-live",
    "kick.gmcx.special.2011-usa",
    "kick.gmcx.special.2015-niconico-chokaigi",
    "kick.gmcx.special.2015-vietnam",
}


def reuse_known_contrast_logos(text: str) -> tuple[str, int]:
    """Keep VOD logos on local white cards after every hourly KICK refresh."""
    if not CONTRAST_DB.exists():
        return text, 0
    try:
        db = json.loads(CONTRAST_DB.read_text(encoding="utf-8"))
    except Exception:
        return text, 0
    replaced = 0
    for source, meta in db.items():
        if not isinstance(source, str) or not isinstance(meta, dict):
            continue
        relpath = meta.get("path")
        if not isinstance(relpath, str) or not relpath or not Path(relpath).is_file():
            continue
        count = text.count(source)
        if not count:
            continue
        text = text.replace(source, f"{RAW_BASE}/{quote(relpath, safe='/._-')}")
        replaced += count
    return text, replaced


def assert_recent_gmcx_generation() -> None:
    """Reject only stale detector metadata for VODs that are alive right now."""
    if not GMCX_JSON.exists() or not REPLAY_JSON.exists():
        raise RuntimeError("GMCX/KICK metadata missing")

    replay = json.loads(REPLAY_JSON.read_text(encoding="utf-8"))
    live_ids = {
        str(item.get("vod_id"))
        for item in replay.get("vods", [])
        if item.get("vod_id")
        and str(item.get("tvg_id") or "").startswith("kick.gccx")
        and item.get("ready_for_publish") is True
        and item.get("playable") is True
    }

    payload = json.loads(GMCX_JSON.read_text(encoding="utf-8"))
    for item in payload.get("results", []):
        if str(item.get("vod_id") or "") not in live_ids:
            continue
        refinement = item.get("titlecard_refinement") or {}
        version = int(refinement.get("boundary_version") or 0)
        if version and version < 8:
            start_ep = int(item.get("episode_start") or 0)
            raise RuntimeError(
                f"Refusing stale GMCX detector v{version} for live bundle #{start_ep}+; v8+ required"
            )

def remove_old(text: str) -> str:
    text = re.sub(
        r"\n?" + re.escape(START) + r".*?" + re.escape(END) + r"\n?",
        "\n",
        text,
        flags=re.S,
    )
    text = re.sub(
        r"\n?" + re.escape(LONG_START) + r".*?" + re.escape(LONG_END) + r"\n?",
        "\n",
        text,
        flags=re.S,
    )
    return re.sub(
        r"\n?" + re.escape(VOD5_START) + r".*?" + re.escape(VOD5_END) + r"\n?",
        "\n",
        text,
        flags=re.S,
    )


def read_entries(path: Path) -> list[tuple[str, str]]:
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    out: list[tuple[str, str]] = []
    for i, line in enumerate(lines):
        if not line.startswith("#EXTINF:"):
            continue
        if i + 1 >= len(lines):
            continue
        url = lines[i + 1].strip()
        if not url or url.startswith("#"):
            continue
        out.append((line, url))
    return out


def reliable_chapter_vods() -> set[str]:
    """Publish splits only for VODs that are both boundary-ready and alive now."""
    if not GMCX_JSON.exists() or not REPLAY_JSON.exists():
        return set()

    replay = json.loads(REPLAY_JSON.read_text(encoding="utf-8"))
    live_vods = {
        str(item.get("vod_id"))
        for item in replay.get("vods", [])
        if item.get("vod_id")
        and str(item.get("tvg_id") or "").startswith("kick.gccx")
        and item.get("ready_for_publish") is True
        and item.get("playable") is True
    }

    payload = json.loads(GMCX_JSON.read_text(encoding="utf-8"))
    reliable = set()
    for item in payload.get("results", []):
        vod_id = str(item.get("vod_id") or "")
        if vod_id not in live_vods:
            continue
        chapters = item.get("chapters") or []
        if item.get("status") != "ready" or not chapters:
            continue
        refinement = item.get("titlecard_refinement") or {}
        all_high = all(
            ch.get("kind") != "episode"
            or ch.get("confidence") in {"high", "provisional"}
            for ch in chapters
        )
        if refinement.get("status") in {"applied", "partial", "no_consensus", "skipped"} or all_high:
            reliable.add(vod_id)
    return reliable


def replay_vod_ids() -> dict[str, str]:
    if not REPLAY_JSON.exists():
        return {}
    payload = json.loads(REPLAY_JSON.read_text(encoding="utf-8"))
    return {
        str(item.get("tvg_id")) + ".replay." + str(item.get("vod_id"))[:12]: str(item.get("vod_id"))
        for item in payload.get("vods", [])
        if item.get("vod_id") and item.get("tvg_id")
    }


def tvg_id(extinf: str) -> str:
    m = re.search(r'tvg-id="([^"]+)"', extinf)
    return m.group(1) if m else ""


def build_vod5() -> str:
    chapter_vods = reliable_chapter_vods()
    id_to_vod = replay_vod_ids()

    # Time-navigation chunks already cover these long, unresolved GCCX VODs.
    # Do not also publish their raw 8-48h recording as an unsplit menu item.
    navigation = build_time_navigation_entries(REPLAY_JSON, GMCX_JSON)
    nav_vods = {
        match.group(1)
        for _, url in navigation
        if (match := re.search(r"[?&]vod=([A-Za-z0-9_-]+)", url))
    }

    # Rebuild from the current live catalog only. Expired/dead VODs are
    # intentionally NOT preserved from the previous VOD5/FreeWiFi output.
    # This prevents stale split entries from surviving after KICK HLS expiry.
    whole: list[tuple[str, str]] = []
    for extinf, url in read_entries(REPLAY_M3U):
        vod_id = id_to_vod.get(tvg_id(extinf))
        if vod_id and (vod_id in chapter_vods or vod_id in nav_vods):
            continue
        whole.append((extinf, url))

    chapters = [
        (extinf, url)
        for extinf, url in read_entries(GMCX_M3U)
        if any(f"vod={vod_id}" in url for vod_id in chapter_vods)
        # A long, unidentified tail is published via navigable ~58m chunks.
        # Retain short validated/provisional episodes and special previews.
        and not (
            (match := re.search(r"[?&]vod=([A-Za-z0-9_-]+)", url))
            and match.group(1) in nav_vods
            and (duration := re.search(r"[?&]duration=(\d+)", url))
            and int(duration.group(1)) >= 2 * 3600
        )
    ]

    # Preserve detected cuts and publish short navigation items for unknown
    # spans, without duplicating the original multi-hour source in the UI.
    video_openings = build_video_observed_opening_entries(REPLAY_JSON, GMCX_JSON)
    # When a frame-confirmed programme start is already the beginning of a
    # regular short navigation clip, do not publish a second, duplicate preview.
    nav_start_keys = {
        (vod.group(1), int(start.group(1)))
        for _, url in navigation
        if (vod := re.search(r"[?&]vod=([A-Za-z0-9_-]+)", url))
        and (start := re.search(r"[?&]start=(\d+)", url))
    }
    video_openings = [
        (extinf, url) for extinf, url in video_openings
        if not (
            (vod := re.search(r"[?&]vod=([A-Za-z0-9_-]+)", url))
            and (start := re.search(r"[?&]start=(\d+)", url))
            and (vod.group(1), int(start.group(1))) in nav_start_keys
        )
    ]

    lines = ["#EXTM3U"]
    for extinf, url in whole:
        lines.extend([extinf.replace('group-title="VOD"', 'group-title="KICK系VOD"'), url])
    for extinf, url in chapters:
        lines.extend([extinf.replace('group-title="GMCX Replay"', 'group-title="KICK系VOD"'), url])
    for extinf, url in video_openings:
        lines.extend([extinf, url])
    for extinf, url in navigation:
        lines.extend([extinf, url])
    return "\n".join(lines) + "\n"


def freewifi_nogizaka_vod_block(vod5: str) -> str:
    """Project only unsplit Nogizaka recordings; complete VOD5 stays separate.

    The LIVE channels belong to their existing KICK-managed / その他 slots.
    Never copy GCCX chapters, navigation clips, or other VOD5 entries to
    FreeWiFi even when its recording catalogue is regenerated.
    """
    lines = vod5.splitlines()
    selected = []
    seen = set()
    for index, line in enumerate(lines):
        if not line.startswith("#EXTINF:"):
            continue
        cid = tvg_id(line)
        if not cid.startswith("kick.nogizaka.replay."):
            continue
        if 'group-title="KICK系VOD"' not in line:
            raise RuntimeError(f"Unexpected Nogizaka VOD group: {cid}")
        if cid in seen:
            raise RuntimeError(f"Duplicate Nogizaka recording: {cid}")
        if index + 1 >= len(lines) or not lines[index + 1].strip() or lines[index + 1].startswith("#"):
            raise RuntimeError(f"Missing Nogizaka recording URL: {cid}")
        seen.add(cid)
        selected.extend([line, lines[index + 1]])
    if not selected:
        return ""
    return VOD5_START + "\n" + "\n".join(selected) + "\n" + VOD5_END + "\n"

KICK_LIVE_START = "# === KICK_MANAGED_START ==="
KICK_LIVE_END = "# === KICK_MANAGED_END ==="


def kick_live_block(text: str) -> str:
    """Return the independently managed LIVE block, even when no channel is live."""
    lines = text.splitlines(keepends=True)
    starts = [i for i, line in enumerate(lines) if line.rstrip("\r\n") == KICK_LIVE_START]
    ends = [i for i, line in enumerate(lines) if line.rstrip("\r\n") == KICK_LIVE_END]
    if not starts and not ends:
        return ""
    if len(starts) != 1 or len(ends) != 1 or starts[0] >= ends[0]:
        raise RuntimeError("Invalid FreeWiFi KICK LIVE block")
    return "".join(lines[starts[0]:ends[0] + 1]).rstrip("\r\n")


def require_unchanged_kick_live(before: str, after: str) -> None:
    if kick_live_block(before) != kick_live_block(after):
        raise RuntimeError("Replay refresh tried to change the KICK LIVE block")


def main() -> int:
    if not FREEWIFI.exists():
        raise RuntimeError("FreeWiFi input missing")
    if not REPLAY_M3U.exists() or not REPLAY_JSON.exists():
        raise RuntimeError("KICK replay outputs missing")
    if not GMCX_M3U.exists() or not GMCX_JSON.exists():
        raise RuntimeError("GMCX chapter outputs missing")

    assert_recent_gmcx_generation()

    original_text = FREEWIFI.read_text(encoding="utf-8-sig", errors="replace")
    cleaned = remove_old(original_text).rstrip() + "\n"

    vod5 = build_vod5()
    vod5, reused_logos = reuse_known_contrast_logos(vod5)

    # Keep only unsplit Nogizaka recordings in FreeWiFi. GCCX chapters and
    # every other recording remain available exclusively in VOD5; live KICK
    # channels are owned by independent LIVE entries and are untouched.
    nogizaka_block = freewifi_nogizaka_vod_block(vod5)
    if nogizaka_block:
        cleaned += "\n" + nogizaka_block

    long_entries = [
        (extinf, url)
        for extinf, url in read_entries(GMCX_M3U)
        if tvg_id(extinf) in FREEWIFI_SPECIAL_IDS
    ]
    block = []
    if long_entries:
        block = [LONG_START]
        for extinf, url in long_entries:
            block.extend([
                extinf.replace('group-title="GMCX Replay"', 'group-title="KICK系VOD"'),
                url,
            ])
        block.append(LONG_END)
        # Never append GCCX specials to FreeWiFi: they belong to VOD5.
        # Keep freewifi_specials.m3u as a standalone optional view.

    require_unchanged_kick_live(original_text, cleaned)
    VOD5.parent.mkdir(parents=True, exist_ok=True)
    VOD5.write_text(vod5, encoding="utf-8")
    VOD5_COMPAT.write_text(vod5, encoding="utf-8")

    if cleaned != original_text:
        FREEWIFI.write_text(cleaned, encoding="utf-8")

    FREEWIFI_SPECIALS.write_text(
        "#EXTM3U\n\n" + ("\n".join(block) + "\n" if long_entries else ""),
        encoding="utf-8",
    )
    vod_count = vod5.count('group-title="KICK系VOD"')
    print(f"KICK VOD published to VOD5: {vod_count} entries; reused white-card logos={reused_logos}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
