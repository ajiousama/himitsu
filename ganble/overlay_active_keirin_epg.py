#!/usr/bin/env python3
"""Overlay today's verified KEIRIN race-by-race XMLTV onto ganble/epg.xml.

The ganble three-day generator can fall back to broad "開催予定（仮時間）"
blocks even when FreeWiFi has today's real race-card schedule. Do not publish
those fallback blocks for active venues when a complete local guide exists.
This script deliberately leaves other sports and future dates untouched.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = Path(__file__).resolve().parent / "epg.xml"
SOURCES = (ROOT / "guides.xml", ROOT / "public_sports_epg_local.xml")
VERIFIED = ROOT / "verified_daily_status.json"
try:
    from .main_epg_3days import KEIRIN_MAP
except ImportError:  # Direct CLI invocation from the workflow.
    from main_epg_3days import KEIRIN_MAP

JST = timezone(timedelta(hours=9))
RACE_RE = re.compile(r"^(?:[🌅☀🌆🌙⭐]\ufe0f?\s*)?【([０-９0-9]{1,2})[ＲR]】")


def read_status(today: str, path: Path) -> list[str]:
    """Read full-day venue identities; do not use the expiring IPTV list."""
    verified = json.loads(path.read_text(encoding="utf-8-sig"))
    if (verified.get("date") or "").replace("-", "") != today:
        raise RuntimeError("Verified sports status is not for today")
    if "categories" in verified:
        category = (verified.get("categories") or {}).get("keirin") or {}
        if category.get("verified") is not True or category.get("unknown"):
            raise RuntimeError("Today's KEIRIN venue schedule could not be fully verified")
        active = category.get("active")
        if not isinstance(active, list):
            raise RuntimeError("Verified KEIRIN venue list is missing")
        unknown = set(active) - set(KEIRIN_MAP.values())
    else:
        names = (verified.get("public_sports") or {}).get("競輪")
        if not isinstance(names, list):
            raise RuntimeError("Verified KEIRIN venue list is missing")
        unknown = set(names) - set(KEIRIN_MAP)
        active = [KEIRIN_MAP[name] for name in names if name in KEIRIN_MAP]
    if unknown:
        raise RuntimeError(f"Unknown verified KEIRIN venues: {sorted(unknown)}")
    return sorted(set(active))


def race_numbers(rows):
    numbers = []
    for row in rows:
        match = RACE_RE.match((row.findtext("title") or "").strip())
        if match:
            numbers.append(int(match[1]))
    return numbers


def source_rows(source: Path, today: str, active: list[str]):
    if not source.is_file() or not source.stat().st_size:
        return {}
    root = ET.parse(source).getroot()
    channel_nodes = {c.get("id"): c for c in root.findall("channel")}
    programmes = root.findall("programme")
    selected = {}
    for cid in active:
        rows = [
            p for p in programmes
            if p.get("channel") == cid
            and (p.get("start") or "").startswith(today)
        ]
        nums = sorted(race_numbers(rows))
        if (
            cid in channel_nodes
            and len(nums) >= 2
            and nums == list(range(1, nums[-1] + 1))
            and not any("仮時間" in (row.findtext("title") or "") for row in rows)
        ):
            selected[cid] = (channel_nodes[cid], rows)
    return selected


def overlay(today: str, active: list[str], destination: Path, sources) -> None:
    if not active:
        print(f"GANBLE KEIRIN: no active venues for {today}")
        return

    selected = {}
    used_sources = set()
    # At the early morning runs the public guide may not yet contain today's
    # races. Accept the freshly generated same-day card only if it passes the
    # same race-by-race checks (never accept broad provisional rows).
    for source in (*sources, destination):
        missing = [cid for cid in active if cid not in selected]
        if not missing:
            break
        try:
            rows = source_rows(source, today, missing)
        except ET.ParseError as exc:
            print(f"GANBLE KEIRIN: ignored invalid XML {source.name}: {exc}")
            continue
        if rows:
            selected.update(rows)
            used_sources.add(source.name)
    missing = sorted(set(active) - selected.keys())
    if missing:
        raise RuntimeError(f"No verified race-by-race KEIRIN card for: {', '.join(missing)}")

    src_channels = {cid: data[0] for cid, data in selected.items()}
    src_rows = {cid: data[1] for cid, data in selected.items()}
    tree = ET.parse(destination)
    root = tree.getroot()
    active_set = set(active)
    for p in list(root.findall("programme")):
        if (
            p.get("channel") in active_set and
            (p.get("start") or "").startswith(today)
        ):
            root.remove(p)
    existing_ids = {ch.get("id") for ch in root.findall("channel")}
    for cid in active:
        if cid not in existing_ids:
            root.append(ET.fromstring(ET.tostring(src_channels[cid], encoding="utf-8")))
        for p in src_rows[cid]:
            root.append(ET.fromstring(ET.tostring(p, encoding="utf-8")))

    # Sort programmes; preserve channel definition nodes and all other sport data.
    programmes = list(root.findall("programme"))
    for p in programmes:
        root.remove(p)
    programmes.sort(key=lambda p: (p.get("start") or "", p.get("channel") or ""))
    root.extend(programmes)

    # Post-write guard: race-by-race titles must remain in today's ganble EPG.
    for cid in active:
        titles = [
            (p.findtext("title") or "").strip() for p in root.findall("programme")
            if p.get("channel") == cid and (p.get("start") or "").startswith(today)
        ]
        if sum(bool(RACE_RE.match(t)) for t in titles) < 2:
            raise RuntimeError(f"KEIRIN race titles disappeared: {cid}")
        if any("開催予定（仮時間）" in t for t in titles):
            raise RuntimeError(f"Provisional KEIRIN EPG still present: {cid}")

    ET.indent(tree, space="    ")
    with tempfile.NamedTemporaryFile(mode="wb", dir=destination.parent, suffix=".xml", delete=False) as f:
        tmp_path = Path(f.name)
    try:
        tree.write(tmp_path, encoding="utf-8", xml_declaration=True)
        os.replace(tmp_path, destination)
    finally:
        tmp_path.unlink(missing_ok=True)
    print(
        f"GANBLE KEIRIN LIVE RACES OK: date={today} "
        f"venues={len(active)} race_programmes={sum(len(v) for v in src_rows.values())} "
        f"sources={','.join(sorted(used_sources))}"
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--verified-status", type=Path, default=VERIFIED)
    args = parser.parse_args()
    today = datetime.now(JST).strftime("%Y%m%d")
    overlay(today, read_status(today, args.verified_status), DEST, SOURCES)


if __name__ == "__main__":
    main()
