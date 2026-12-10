#!/usr/bin/env python3
"""Reject FreeWiFi updates that drop an always-on Green Channel route."""
from pathlib import Path
import re
import json
from freewifi_today_jra import GCH_SINORI_LOGO, GCH_COFFEE_NAME, GCH_COFFEE_ID, gch_coffee_url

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
        "http://67.215.237.218:5002/bs14.m3u8?gid=bs14&token=guoziyun&channel=zhongying&uin=159413&ts=0&sign=&playseek=0",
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
    names = set(retired_regional) | set(REQUIRED) | set(REGIONAL) | {GCH_COFFEE_NAME, "グリーンチャンネル（sinori）", "グリーンチャンネル MAIN LQ"}
    coffee_entries = []
    for index, line in enumerate(lines):
        if not line.startswith("#EXTINF:"):
            continue
        name = line.rsplit(",", 1)[-1].strip()
        candidate_url = lines[index + 1].strip() if index + 1 < len(lines) else ""
        if "freewifi-coffee-production.up.railway.app/coffee?" in candidate_url:
            coffee_entries.append(name)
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

    # Coffee duplicates are normalized separately; only the GCH Coffee
    # archive is required in the JRA-managed group.
    if coffee_entries.count(GCH_COFFEE_NAME) != 1:
        raise SystemExit("GCH Coffee archive missing or duplicated")
    for line in lines:
        if not line.startswith("#EXTINF:"):
            continue
        title = line.rsplit(",", 1)[-1].strip()
        if title != GCH_COFFEE_NAME:
            continue
        if f'group-title="{GROUP}"' not in line:
            raise SystemExit("GCH Coffee group changed")
        if not all(re.search(pattern, line) for pattern in (
            r'\bcatchup="[^"]+"', r'\bcatchup-days="[0-9]+"', r'\bcatchup-source="[^"]+"'
        )):
            raise SystemExit("GCH Coffee catchup metadata missing")
    required = dict(REQUIRED)
    required[GCH_COFFEE_NAME] = (GCH_COFFEE_ID, gch_coffee_url())
    for name, (expected_id, expected_url) in required.items():
        expected = (expected_id, expected_url, GROUP)
        actual = found.get(name)
        if actual != expected:
            raise SystemExit(f"GCH always-on guard: {name} missing or changed: {actual!r}")
    expected_order = ["GCH MAIN HQ","GCH（5002直）","GCH（coffee）",*REGIONAL]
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
    print("GCH/JRA guard OK: MAIN HQ, 5002, Coffee always; regional HQ until race-day closing")


if __name__ == "__main__":
    main()
