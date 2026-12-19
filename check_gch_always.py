#!/usr/bin/env python3
"""Reject FreeWiFi updates that drop an always-on Green Channel route."""
from pathlib import Path
import re
import json

PLAYLIST = Path("freewifi")
GROUP = "今日の開催場"
LOCAL_RAW = "https://raw.githubusercontent.com/ajiousama/himitsu/main"
REGIONAL = {
    "JRA EAST WEB3 HQ": ("jra.east.hq", "jra.east", "gch_east_master.m3u8"),
    "JRA WEST WEB4 HQ": ("jra.west.hq", "jra.west", "gch_west_master.m3u8"),
    "JRA LOCAL WEB5 HQ": ("jra.local.hq", "jra.hokkaido", "gch_hokkaido_master.m3u8"),
}
REQUIRED = {
    "GCH MAIN HQ": (
        "jra.gch.hq",
        "https://raw.githubusercontent.com/ajiousama/himitsu/main/gchmain_master.m3u8",
    ),
    "GCH（5002直）": (
        "jra.gch.hq",
        "http://cdns.jp-primehome.com:8000/zhongying/live/playlist.m3u8?cid=bs14&isp=5&bind=0&uin=159413&playseek=0&timestamp=1732380893&sign=ca849dc6608a1dc0afb2559343d13bf779f7a6542b2ec260d8e8887f8c2e03cf",
    ),
}


def main() -> None:
    text = PLAYLIST.read_text(encoding="utf-8-sig")
    start = text.find("# === TODAY_JRA_START ===")
    end = text.find("# === TODAY_JRA_END ===", start)
    if start < 0 or end < start:
        raise SystemExit("GCH always-on guard: TODAY_JRA block is missing")
    block = text[start:end]
    if ('earphone' + '1981') in block:
        raise SystemExit('GCH/JRA guard: retired external source returned')
    lines = text.splitlines()
    found = {}
    retired_regional = ["JRA EAST WEB3 LQ", "JRA WEST WEB4 LQ", "JRA LOCAL WEB5 LQ"]
    names = set(retired_regional) | set(REQUIRED) | set(REGIONAL) | {"グリーンチャンネル（sinori）", "グリーンチャンネル MAIN LQ"}
    for index, line in enumerate(lines):
        if not line.startswith("#EXTINF:"):
            continue
        name = line.rsplit(",", 1)[-1].strip()
        if name in retired_regional:
            raise SystemExit(f'JRA LQ route unexpectedly visible: {name}')
        if name not in names:
            continue
        if name in found:
            raise SystemExit(f"GCH always-on guard: duplicate entry: {name}")
        tvg_id = re.search(r'tvg-id="([^"]+)"', line)
        group = re.search(r'group-title="([^"]+)"', line)
        url = lines[index + 1].strip() if index + 1 < len(lines) else ""
        found[name] = (tvg_id.group(1) if tvg_id else "", url, group.group(1) if group else "")
        if not (start < text.find(line) < end):
            raise SystemExit(f"GCH always-on guard: source escaped TODAY_JRA block: {name}")

    for name, (expected_id, expected_url) in REQUIRED.items():
        expected = (expected_id, expected_url, GROUP)
        actual = found.get(name)
        if actual != expected:
            raise SystemExit(f"GCH always-on guard: {name} missing or changed: {actual!r}")
    expected_order = ["GCH MAIN HQ","GCH（5002直）",*REGIONAL]
    for retired in ("グリーンチャンネル（sinori）", "グリーンチャンネル MAIN LQ"):
        if retired in found:
            raise SystemExit(f"GCH guard: retired visible route: {retired}")
    if list(found) != [name for name in expected_order if name in found]:
        raise SystemExit("GCH/JRA guard: incorrect channel order")
    status_path = Path("today_jra_status.json")
    if status_path.is_file():
        status = json.loads(status_path.read_text(encoding="utf-8-sig"))
        active = set(status.get("active_ids") or [])
        race_active = set(status.get("race_active_ids") or [])
        regional = {"jra.east", "jra.west", "jra.hokkaido"}
        race_day = bool(race_active & regional)
        if not race_day and active & regional:
            raise SystemExit("JRA guard: regional feed on a non-race date")
        for name, (cid, family, filename) in REGIONAL.items():
            actual = found.get(name)
            required = family in active
            if required and actual != (cid, f"{LOCAL_RAW}/{filename}", GROUP):
                raise SystemExit(f"JRA race-date guard: {name} missing or changed: {actual!r}")
            if not required and actual is not None:
                raise SystemExit(f"JRA race-date guard: inactive source unexpectedly present: {name}")
            if not Path(filename).is_file():
                raise SystemExit(f"JRA race-date guard: local source missing: {filename}")
    for filename in ("gchmain_master.m3u8",):
        if not Path(filename).is_file():
            raise SystemExit(f"GCH guard: local source missing: {filename}")
    if "haruka" in text.lower():
        raise SystemExit("GCH guard: retired HARUKA route returned")
    print("GCH/JRA guard OK: MAIN HQ, 5002 always; regional HQ until race-day closing")


if __name__ == "__main__":
    main()
