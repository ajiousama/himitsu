#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

STATUS = Path("tver/live_status.json")
OVERLAY = Path("tver/tver_epg.xml")
GUIDES = Path("guides.xml")
JST = timezone(timedelta(hours=9))

STATIC_TVER_IDS = {
    "tver.news24",
    "tver.tbs_newsdig",
}
DYNAMIC_PREFIX = "tver.special."
UPCOMING_PREFIX = "tver.upcoming."
UPCOMING_GROUP = "TVerスポーツ配信予定"


def parse_iso(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return datetime.now(timezone.utc)


def epoch_dt(value) -> datetime | None:
    try:
        n = int(value or 0)
    except (TypeError, ValueError):
        return None
    if n <= 0:
        return None
    return datetime.fromtimestamp(n, timezone.utc).astimezone(JST)


def xmltv(dt: datetime) -> str:
    return dt.astimezone(JST).strftime("%Y%m%d%H%M%S +0900")


def clean_title(value: str, fallback: str) -> str:
    title = re.sub(r"\s+", " ", str(value or "")).strip()
    return title or fallback


def upcoming_sports(data, at):
    """Expose official scheduled sports through tomorrow (JST)."""
    at = at.astimezone(JST)
    cutoff = at.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=2)
    seen = set()
    for row in data.get("schedule") or []:
        if "sports" not in (row.get("genre_ids") or []):
            continue
        live_id = str(row.get("id") or "")
        if not re.fullmatch(r"le[a-z0-9]+", live_id, re.I) or live_id in seen:
            continue
        start, stop = epoch_dt(row.get("start_at")), epoch_dt(row.get("end_at"))
        if start is None or stop is None or not (at < start < stop and start < cutoff):
            continue
        title = clean_title(row.get("title"), "")
        if not title:
            continue
        series = clean_title(row.get("series_title"), "")
        if series and series not in title:
            title = f"{series}｜{title}"
        seen.add(live_id)
        yield (UPCOMING_PREFIX + live_id, live_id, title, start, stop, row.get("logo") or "")


def upcoming_label(title, start):
    return f"配信予定 {start.month}/{start.day} {start:%H:%M} {title}"


def news_windows(start, stop, generated):
    """Use bounded programme slots for continuous news, not a months-long row."""
    day = generated.astimezone(JST).replace(hour=0, minute=0, second=0, microsecond=0)
    lower = max(start or day, day)
    upper = min(stop or day + timedelta(days=3), day + timedelta(days=3))
    cursor = day
    while cursor < upper:
        following = cursor + timedelta(hours=6)
        a, b = max(cursor, lower), min(following, upper)
        if a < b:
            yield a, b
        cursor = following


def build_overlay() -> None:
    data = json.loads(STATUS.read_text(encoding="utf-8"))
    generated = parse_iso(data.get("generated_at")).astimezone(JST)
    root = ET.Element("tv", {
        "generator-info-name": "TVer live EPG overlay",
        "generator-info-url": "https://github.com/ajiousama/himitsu",
    })

    count = 0
    rows = data.get("schedule") or data.get("entries") or []
    for row in rows:
        cid = str(row.get("tvg_id") or "").strip()
        title = clean_title(row.get("title"), cid)
        if not cid or not title or title in {"配信休止", "配信準備中"}:
            continue

        start = epoch_dt(row.get("start_at"))
        stop = epoch_dt(row.get("end_at"))
        # Do not resurrect completed live events in a cached EPG overlay.
        if stop is not None and stop <= datetime.now(JST):
            continue
        if cid in STATIC_TVER_IDS:
            windows = list(news_windows(start, stop, generated))
        elif start is None:
            # Continuous/always-on live feeds without explicit wall-clock times
            # get a rolling slot that refreshes every 10 minutes.
            minute = (generated.minute // 10) * 10
            start = generated.replace(minute=minute, second=0, microsecond=0)
            stop = start + timedelta(minutes=30)
        elif stop is None or stop <= start:
            # TVer's public Special Live page often publishes an exact start
            # before it publishes a firm end time. Keep the real start time and
            # use a conservative four-hour placeholder until endAt appears.
            stop = start + timedelta(hours=4)

        if cid not in STATIC_TVER_IDS:
            windows = [(start, stop)]
        if not windows:
            continue

        ch = ET.SubElement(root, "channel", {"id": cid})
        ET.SubElement(ch, "display-name", {"lang": "ja"}).text = title
        logo = str(row.get("logo") or "").strip()
        if logo.startswith("https://"):
            ET.SubElement(ch, "icon", {"src": logo})

        for slot_start, slot_stop in windows:
            p = ET.SubElement(root, "programme", {
                "start": xmltv(slot_start),
                "stop": xmltv(slot_stop),
                "channel": cid,
            })
            ET.SubElement(p, "title", {"lang": "ja"}).text = title
            state = "ニュースライブ" if cid in STATIC_TVER_IDS else ("配信予定" if slot_start > generated else "配信中")
            ET.SubElement(p, "desc", {"lang": "ja"}).text = (
                f"TVer Special Live｜{state}。TVer公開ページを10分ごとに確認し、"
                "配信時は再生時に最新ストリームへ解決します。"
            )
            ET.SubElement(p, "category", {"lang": "ja"}).text = "TVer LIVE"
        count += 1

    # Stable schedule-only IDs allow IPTV clients to show future broadcasts.
    # At start the existing tver.special.* live entry takes over; pending IDs disappear.
    now = datetime.now(JST)
    for cid, live_id, title, start, stop, logo in upcoming_sports(data, now):
        ch = ET.SubElement(root, "channel", {"id": cid})
        ET.SubElement(ch, "display-name", {"lang": "ja"}).text = upcoming_label(title, start)
        if str(logo).startswith("https://"):
            ET.SubElement(ch, "icon", {"src": str(logo)})
        day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        for a, b, label in [(day, start, upcoming_label(title, start)), (start, stop, title)]:
            p = ET.SubElement(root, "programme", {"start": xmltv(a), "stop": xmltv(b), "channel": cid})
            ET.SubElement(p, "title", {"lang": "ja"}).text = label
            ET.SubElement(p, "desc", {"lang": "ja"}).text = (
                f"TVer公式の配信予定。開始まで視聴できません。開始 {start:%m/%d %H:%M}。"
                f" https://tver.jp/live/special/{live_id}"
            )
            ET.SubElement(p, "category", {"lang": "ja"}).text = UPCOMING_GROUP
        count += 1

    ET.indent(root, space="  ")
    OVERLAY.write_bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True))
    print(f"TVer EPG overlay built: channels={count}")


def managed_id(cid: str) -> bool:
    return cid in STATIC_TVER_IDS or cid.startswith((DYNAMIC_PREFIX, UPCOMING_PREFIX))


def merge_guides() -> None:
    if not GUIDES.is_file() or GUIDES.stat().st_size < 100_000:
        raise SystemExit(
            f"guides.xml missing or suspiciously small: "
            f"{GUIDES.stat().st_size if GUIDES.exists() else 0}"
        )
    if not OVERLAY.is_file():
        raise SystemExit("TVer EPG overlay missing")

    root = ET.parse(GUIDES).getroot()
    overlay = ET.parse(OVERLAY).getroot()

    # Remove the previous TVer-live overlay, including streams that have ended.
    for node in list(root.findall("programme")):
        if managed_id(str(node.get("channel") or "")):
            root.remove(node)
    for node in list(root.findall("channel")):
        if managed_id(str(node.get("id") or "")):
            root.remove(node)

    for node in overlay.findall("channel"):
        root.append(ET.fromstring(ET.tostring(node, encoding="unicode")))
    for node in overlay.findall("programme"):
        root.append(ET.fromstring(ET.tostring(node, encoding="unicode")))

    ET.ElementTree(root).write(GUIDES, encoding="utf-8", xml_declaration=True)
    channels = len(overlay.findall("channel"))
    programmes = len(overlay.findall("programme"))
    print(f"TVer EPG merged: channels={channels} programmes={programmes} guides_bytes={GUIDES.stat().st_size}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-only", action="store_true")
    parser.add_argument("--merge-only", action="store_true")
    args = parser.parse_args()

    if args.merge_only:
        merge_guides()
        return
    build_overlay()
    if not args.build_only:
        merge_guides()


if __name__ == "__main__":
    main()
