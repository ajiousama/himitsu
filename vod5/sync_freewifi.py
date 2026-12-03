#!/usr/bin/env python3
from pathlib import Path
import re
FREEWIFI = Path("freewifi")
LIVE = Path("vod5/freewifi_live.m3u")
SPECIALS = Path("vod5/freewifi_specials.m3u")
PLAYLIST = Path("vod5/playlist.m3u")
LIVE_START = "# === KICK_MANAGED_START ==="
LIVE_END = "# === KICK_MANAGED_END ==="
SP_START = "# === GMCX_LONG_VOD_START ==="
SP_END = "# === GMCX_LONG_VOD_END ==="
VOD5_START = "# === VOD5_CATALOG_START ==="
VOD5_END = "# === VOD5_CATALOG_END ==="

def managed(path: Path, start: str, end: str) -> str:
    if not path.exists():
        return ""
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    m = re.search(re.escape(start) + r".*?" + re.escape(end), text, re.S)
    return (m.group(0).strip() + "\n") if m else ""

def playlist_block(path: Path, start: str, end: str) -> str:
    """Only unsplit Nogizaka replay VODs belong in the FreeWiFi view."""
    if not path.exists():
        return ""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from kick_replay_freewifi import freewifi_nogizaka_vod_block
    return freewifi_nogizaka_vod_block(
        path.read_text(encoding="utf-8-sig", errors="replace")
    )

def replace(text: str, start: str, end: str, payload: str) -> str:
    pat = re.compile(re.escape(start) + r".*?" + re.escape(end), re.S)
    if pat.search(text):
        return pat.sub(payload.strip(), text, count=1)
    if payload:
        return text.rstrip() + "\n\n" + payload.strip() + "\n"
    return text

def main():
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from kick_replay_freewifi import require_unchanged_kick_live

    original = FREEWIFI.read_text(encoding="utf-8-sig", errors="replace")
    text = original
    # LIVE is independently managed in FreeWiFi. vod5/freewifi_live.m3u
    # is a partial view without managed markers and MUST NOT erase the
    # existing GCCX2 / Nogizaka LIVE slots.
    text = replace(text, VOD5_START, VOD5_END, playlist_block(PLAYLIST, VOD5_START, VOD5_END))
    # GCCX recordings and specials now belong to VOD5 alone.
    # Remove legacy FreeWiFi specials to prevent accidental reappearance.
    text = replace(text, SP_START, SP_END, "")
    text = text.rstrip() + "\n"
    require_unchanged_kick_live(original, text)
    FREEWIFI.write_text(text, encoding="utf-8")
    print("vod5 replays: retain existing LIVE unchanged, project unsplit Nogizaka only")

if __name__ == "__main__":
    main()
