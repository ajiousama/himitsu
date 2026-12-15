#!/usr/bin/env python3
"""Normalize FreeWiFi after independent provider refreshes.

Preserves stream URLs and archive metadata. Provider-owned generation runs first.
"""
from __future__ import annotations
from pathlib import Path
import re

PATH = Path("freewifi")
JRA_START = "# === TODAY_JRA_START ==="
JRA_END = "# === TODAY_JRA_END ==="
GCH_ALLOWED = {"GCH MAIN HQ", "GCH（5002直）"}
GCH_RETIRED = {"グリーンチャンネル（sinori）", "グリーンチャンネル MAIN LQ"}
MOVES = {"日本映画専門チャンネル": "CS", "時代劇専門チャンネル": "BS"}
COFFEE_ALLOWED_IDS = {"coffee.bs14", "coffee.fuji_tv_two"}

def group(line):
    match = re.search(r'group-title="([^"]+)"', line)
    return match.group(1) if match else ""

def channel_id(line):
    match = re.search(r'tvg-id="([^"]+)"', line)
    return match.group(1) if match else ""

def name(line):
    return line.rsplit(",", 1)[-1].strip()

def read_entries(text):
    lines = text.splitlines(keepends=True)
    entries = []
    i = 0
    while i < len(lines):
        if not lines[i].startswith("#EXTINF:"):
            entries.append({"kind": "other", "text": lines[i]})
            i += 1
            continue
        begin = i
        i += 1
        while i < len(lines) and (not lines[i].strip() or lines[i].startswith(("#EXTVLCOPT:", "#KODIPROP:", "#EXTHTTP:"))):
            i += 1
        if i >= len(lines) or lines[i].lstrip().startswith("#"):
            raise ValueError(f"Malformed M3U entry at line {begin+1}")
        entries.append({"kind": "channel", "inf": lines[begin], "between": "".join(lines[begin+1:i]), "url": lines[i], "removed": False})
        i += 1
    return entries

def normalize(text):
    items = read_entries(text)
    seen_gch = set()
    for item in items:
        if item["kind"] != "channel":
            continue
        inf = item["inf"]
        title = name(inf)
        coffee_row = (
            "coffee" in title.lower()
            or "coffee" in group(inf).lower()
            or re.search(
                r"^https?://(?:coffee[.]linxei[.]biz[.]id|freewifi-coffee-production[.]up[.]railway[.]app)/",
                item["url"],
                re.I,
            )
        )
        if coffee_row and channel_id(inf) not in COFFEE_ALLOWED_IDS:
            item["removed"] = True
            continue
        # Channel band migration does not modify the IPTV stream endpoint.
        for target, band in MOVES.items():
            if target in title and group(inf).startswith(("BS ", "CS ")):
                inf = re.sub(r'group-title="(?:BS|CS) ', f'group-title="{band} ', inf, count=1)
        item["inf"] = inf
        if title in GCH_RETIRED or (channel_id(inf).startswith("jra.") and channel_id(inf).endswith(".lq")):
            item["removed"] = True
            continue
        if title in GCH_ALLOWED:
            if title in seen_gch:
                item["removed"] = True
            seen_gch.add(title)
    rendered = "".join(
        item["text"] if item["kind"] == "other" else
        (item["inf"] + item["between"] + item["url"] if not item["removed"] else "")
        for item in items
    )
    return rendered

def main():
    current = PATH.read_text(encoding="utf-8-sig")
    updated = normalize(current)
    # No silent deletion of the section markers or scheduled-event rows.
    for marker in (JRA_START, JRA_END, "# === TODAY_PUBLIC_SPORTS_START ===", "# === TODAY_PUBLIC_SPORTS_END ==="):
        if current.count(marker) != 1 or updated.count(marker) != 1:
            raise SystemExit(f"Required section marker missing or duplicated: {marker}")
    if updated != current:
        PATH.write_text(updated, encoding="utf-8")
        print("FreeWiFi: post-refresh cleanup applied")
    else:
        print("FreeWiFi: post-refresh cleanup already current")

if __name__ == "__main__":
    main()
