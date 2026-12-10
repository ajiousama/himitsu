#!/usr/bin/env python3
"""Normalize FreeWiFi after independent provider refreshes.

Preserves stream URLs and archive metadata. Provider-owned generation runs first.
"""
from __future__ import annotations
from pathlib import Path
import re
from coffee_channel_ids import replace_legacy_coffee_urls

PATH = Path("freewifi")
JRA_START = "# === TODAY_JRA_START ==="
JRA_END = "# === TODAY_JRA_END ==="
GCH_ALLOWED = {"GCH MAIN HQ", "GCH（5002直）", "GCH（coffee）"}
GCH_RETIRED = {"グリーンチャンネル（sinori）", "グリーンチャンネル MAIN LQ"}
MOVES = {"日本映画専門チャンネル": "CS", "時代劇専門チャンネル": "BS"}

def group(line):
    match = re.search(r'group-title="([^"]+)"', line)
    return match.group(1) if match else ""

def channel_id(line):
    match = re.search(r'tvg-id="([^"]+)"', line)
    return match.group(1) if match else ""

def name(line):
    return line.rsplit(",", 1)[-1].strip()

def is_coffee(line):
    return "coffee" in name(line).lower()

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
    text = replace_legacy_coffee_urls(text)
    items = read_entries(text)
    seen_coffee = {}
    seen_gch = set()
    for item in items:
        if item["kind"] != "channel":
            continue
        inf = item["inf"]
        title = name(inf)
        url = item["url"].strip()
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
        if is_coffee(inf):
            if not all(re.search(p, inf) for p in (r'catchup="[^"]+"', r'catchup-source="[^"]+"')):
                raise ValueError(f"Coffee archive metadata missing: {title}")
            if url in seen_coffee:
                old = seen_coffee[url]
                # Prefer the existing broadcaster-area row rather than
                # a generic Coffee group or a JRA-injected trailing copy.
                oldgroup = group(old["inf"])
                newgroup = group(inf)
                if oldgroup == "Coffee" and newgroup != "Coffee":
                    old["removed"] = True
                    seen_coffee[url] = item
                else:
                    item["removed"] = True
            else:
                seen_coffee[url] = item

    # Relocate Coffee immediately after the corresponding existing channel.
    # Preserve independent Coffee-only stations in their own original section.
    for coffee in list(items):
        if coffee["kind"] != "channel" or coffee["removed"] or not is_coffee(coffee["inf"]):
            continue
        cid = channel_id(coffee["inf"])
        if not cid:
            continue
        matches = [x for x in items if x["kind"] == "channel" and not x["removed"]
                   and not is_coffee(x["inf"]) and channel_id(x["inf"]) == cid]
        if not matches:
            continue
        anchor = matches[-1]
        if coffee is anchor:
            continue
        idx = items.index(anchor)
        old_idx = items.index(coffee)
        if old_idx == idx + 1:
            continue
        items.pop(old_idx)
        idx = items.index(anchor)
        items.insert(idx+1, coffee)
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
