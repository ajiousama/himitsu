#!/usr/bin/env python3
"""EPG-driven, opt-in video catalog for keirin and local horse racing.

Never mistake a scheduled race for a playable video. Videos are exposed only
when a separately checked, explicitly approved HTTPS media URL is supplied.
This module does not copy, scrape, download or proxy source videos.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

JST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
KINDS = {"keirin.": ("keirin", "競輪", "TIPSTAR", "https://tipstar.com/"),
         "chihou.": ("nar", "地方競馬", "楽天競馬", "https://keiba.rakuten.co.jp/archivemovie/searchDate")}
RACE = re.compile(r"^\s*【\s*(\d{1,2})\s*R\s*】")
CLOCK = re.compile(r"(\d{1,2}):([0-5]\d)\s*発走")


def normalized(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "").strip()


def timestamp(value: str) -> datetime:
    return datetime.strptime(value, "%Y%m%d%H%M%S %z").astimezone(JST)


def race_start(programme: ET.Element, title: str) -> tuple[datetime, str] | None:
    """Use advertised race time, not XMLTV's programme lead-in time."""
    match = CLOCK.search(title)
    if not match:
        return None
    hour, minute = map(int, match.groups())
    if hour > 47:
        return None
    try:
        anchor = timestamp(programme.attrib["start"])
    except (ValueError, KeyError):
        return None
    candidates = [anchor.replace(hour=hour % 24, minute=minute, second=0)
                  + timedelta(days=day) for day in (-1, 0, 1)]
    actual = min(candidates, key=lambda d: abs((d - anchor).total_seconds()))
    meeting_day = actual.date() - timedelta(days=hour // 24)
    return actual, meeting_day.isoformat()


def extract(xml_path: Path) -> list[dict]:
    root = ET.parse(xml_path).getroot()
    names = {e.attrib["id"]: e.findtext("display-name") or e.attrib["id"]
             for e in root.findall("channel") if "id" in e.attrib}
    races: dict[str, dict] = {}
    for item in root.iter("programme"):
        channel = item.get("channel", "")
        matching = next((kind for prefix, kind in KINDS.items()
                         if channel.startswith(prefix)), None)
        if matching is None:
            continue
        title = normalized(item.findtext("title") or "")
        match = RACE.match(title)
        if not match:
            continue
        number = int(match.group(1))
        if not 1 <= number <= 12:
            continue
        start = race_start(item, title)
        if start is None:
            continue
        dt, day = start
        kind, kind_name, provider, page = matching
        name = normalized(names.get(channel, channel))
        desc = normalized(item.findtext("desc") or "")
        ident = f"{kind}:{day.replace('-', '')}:{channel}:{number:02d}"
        races[ident] = {
            "id": ident, "sport": kind, "sport_name": kind_name,
            "channel_id": channel, "venue": name, "date": day,
            "race": number, "scheduled_at": dt.isoformat(timespec="seconds"),
            "title": title, "description": desc,
            "provider": provider, "archive_search_url": page,
            "video_status": "not_verified", "video_url": None,
        }
    return sorted(races.values(), key=lambda x: (x["date"], x["sport"], x["venue"], x["race"]))


def safe_video_url(value: str) -> bool:
    """Only explicit HTTPS direct media URLs; no fabricated/catchup links."""
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    return (parsed.scheme == "https" and bool(parsed.hostname)
            and not parsed.username and not parsed.password
            and parsed.path.lower().endswith((".m3u8", ".mp4")))


def assemble(epg: list[dict], previous: list[dict], approved: dict,
             now: datetime, keep_days: int = 45) -> list[dict]:
    now = now.astimezone(JST)
    minimum = (now.date() - timedelta(days=keep_days)).isoformat()
    history = {rec["id"]: rec for rec in previous
               if rec.get("sport") in {"keirin", "nar"}
               and isinstance(rec.get("date"), str) and rec["date"] >= minimum}
    for rec in epg:
        history[rec["id"]] = rec
    result = []
    for ident, record in history.items():
        row = dict(record)
        row["video_status"] = "not_verified"
        row["video_url"] = None
        source = approved.get(ident)
        if isinstance(source, dict) and source.get("playback_verified") is True:
            value = source.get("url")
            if isinstance(value, str) and safe_video_url(value):
                row["video_status"] = "verified"
                row["video_url"] = value
        try:
            when = datetime.fromisoformat(row["scheduled_at"])
        except (ValueError, KeyError):
            continue
        row["race_status"] = "scheduled" if when > now else "finished_or_started"
        if row["date"] >= minimum:
            result.append(row)
    return sorted(result, key=lambda x: (x["date"], x["sport"], x["venue"], x["race"]), reverse=True)


def read_json(path: Path, default):
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def m3u(rows: list[dict]) -> str:
    lines = ["#EXTM3U"]
    for row in rows:
        if row["video_status"] != "verified" or not row["video_url"]:
            continue
        label = f'📼 {row["sport_name"]} {row["date"]} {row["venue"]} {row["race"]}R'
        lines.append(f'#EXTINF:-1 group-title="公営競技VOD" tvg-id="{row["id"]}",{label}')
        lines.append(row["video_url"])
    return "\n".join(lines) + "\n"



# Public viewing pages only. Never publish page links as direct media.
from html.parser import HTMLParser
from urllib.parse import urljoin, urlencode
from urllib.request import Request, urlopen
from concurrent.futures import ThreadPoolExecutor

NAR_COURSES = {"urawa":"urawa","mizusawa":"mizusawa","nagoya_keiba":"nagoya",
               "kochi_keiba":"kouchi","obihiro":"obihiro","saga":"saga",
               "kasamatsu":"kasamatsu","kawasaki_keiba":"kawasaki","sonoda":"sonoda",
               "kanazawa":"kanazawa","funabashi":"funabashi","oi":"ooi",
               "monbetsu":"monbetsu","morioka":"morioka","himeji":"himeji"}

def archive_list_url(row):
    day = row["date"]
    if row["sport"] == "nar":
        course = NAR_COURSES.get(row["channel_id"].split(".")[-1])
        if course:
            return "https://keiba.rakuten.co.jp/archivemovie/searchDate?" + urlencode({"course":course,"date":day.replace("-","")})
        return "https://keiba.rakuten.co.jp/archivemovie"
    return "https://keirin.kdreams.jp/kaisai/" + day.replace("-", "/") + "/"

class ArchiveLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href)

def find_archive_links(page, html, rows):
    parser = ArchiveLinks()
    parser.feed(html)
    found = {}
    for href in parser.links:
        url = urljoin(page, href)
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.username or parsed.password:
            continue
        if parsed.hostname == "keiba.rakuten.co.jp" and "course=" in urlsplit(page).query:
            match = re.fullmatch(r"/archivemovie/RACEID/(\d{18})/?", parsed.path, re.I)
            if match:
                ident = match.group(1)
                for row in rows:
                    if row["sport"] == "nar" and row["date"].replace("-","") == ident[:8] and NAR_CODES.get(row["channel_id"].split(".")[-1]) == ident[8:10] and row["race"] == int(ident[-2:]):
                        found[row["id"]] = url
        elif parsed.hostname == "keirin.kdreams.jp":
            match = re.fullmatch(r"/([a-z0-9_-]+)/racedetail/(\d{16})/?", parsed.path, re.I)
            if match and parsed.query == "pageType=showResult":
                slug, ident = match.groups()
                try:
                    meeting = datetime.strptime(ident[2:10], "%Y%m%d").date()
                    race_day = (meeting + timedelta(days=int(ident[10:12])-1)).isoformat()
                except ValueError:
                    continue
                for row in rows:
                    if row["sport"] == "keirin" and row["channel_id"].split(".")[-1] == slug and row["date"] == race_day and row["race"] == int(ident[-2:]):
                        found[row["id"]] = url
    return found


NAR_CODES = {"obihiro":"03","monbetsu":"06","morioka":"10","mizusawa":"11",
             "urawa":"18","funabashi":"19","oi":"20","kawasaki_keiba":"21",
             "kanazawa":"22","kasamatsu":"23","nagoya_keiba":"24","sonoda":"27",
             "himeji":"28","kochi_keiba":"31","saga":"32"}

def meeting_links(page, html, rows):
    """Use public meeting identifiers, not predicted video filenames."""
    parser = ArchiveLinks()
    parser.feed(html)
    found = {}
    for href in parser.links:
        u = urlsplit(urljoin(page, href))
        if u.scheme != "https" or u.username or u.password:
            continue
        if u.hostname == "keiba.rakuten.co.jp":
            m = re.fullmatch(r"/(?:race_card/list|race_dividend/list|archivemovie)/RACEID/(\d{18})/?", u.path, re.I)
            if not m:
                continue
            ident = m.group(1)
            # Zero-filled meeting metadata is not an actual archive identifier.
            if ident[10:16] == "000000":
                continue
            for row in rows:
                if row["sport"] == "nar" and row["date"].replace("-","") == ident[:8] and NAR_CODES.get(row["channel_id"].split(".")[-1]) == ident[8:10]:
                    found[row["id"]] = "https://keiba.rakuten.co.jp/archivemovie/RACEID/" + ident[:16] + f'{row["race"]:02d}'
        elif u.hostname == "keirin.kdreams.jp":
            m = re.fullmatch(r"/([a-z0-9_-]+)/(?:raceresult|racedetail|racelist)/(\d{14}(?:\d{2})?)/?", u.path, re.I)
            if not m:
                continue
            slug, ident = m.groups()
            try:
                day = (datetime.strptime(ident[2:10], "%Y%m%d").date() + timedelta(days=int(ident[10:12])-1)).isoformat()
            except ValueError:
                continue
            for row in rows:
                if row["sport"] == "keirin" and row["channel_id"].split(".")[-1] == slug and row["date"] == day:
                    found[row["id"]] = f'https://keirin.kdreams.jp/{slug}/racedetail/{ident[:14]}{row["race"]:02d}/?pageType=showResult'
    return found


def refresh_archive_pages(rows, previous, now):
    old = {r["id"]:r.get("archive_page_url") for r in previous if r.get("archive_page_url")}
    groups = {}
    seeded = read_json(OUT / "official_links.json", {})
    for row in rows:
        page = archive_list_url(row)
        row["archive_search_url"] = page
        row["archive_page_url"] = old.get(row["id"]) or seeded.get(row["id"])
        if (now.date()-timedelta(days=1)).isoformat() <= row["date"] <= now.date().isoformat():
            groups.setdefault(page, []).append(row)
            if row["sport"] == "nar" and row["date"] == now.date().isoformat():
                groups.setdefault("https://keiba.rakuten.co.jp/race_card/list/", []).append(row)
    def fetch(item):
        page, requested = item
        try:
            with urlopen(Request(page), timeout=8) as response:
                html = response.read(2500000).decode("utf-8", "replace")
            return {**meeting_links(page, html, requested), **find_archive_links(page, html, requested)}
        except Exception as exc:
            print("Archive page unavailable:", page, type(exc).__name__)
            return {}
    found = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for result in pool.map(fetch, groups.items()):
            found.update(result)
    for row in rows:
        if row["id"] in found:
            row["archive_page_url"] = found[row["id"]]
    print("Official archive page links:", sum(bool(r.get("archive_page_url")) for r in rows))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--epg", type=Path, default=ROOT / "public_sports_epg_local.xml")
    parser.add_argument("--catalog", type=Path, default=OUT / "catalog.json")
    parser.add_argument("--sources", type=Path, default=OUT / "verified_sources.json")
    parser.add_argument("--playlist", type=Path, default=OUT / "playlist.m3u")
    parser.add_argument("--now", help="ISO-8601 override for tests")
    args = parser.parse_args()
    now = datetime.fromisoformat(args.now) if args.now else datetime.now(JST)
    previous = read_json(args.catalog, {"races": []}).get("races", [])
    sources = read_json(args.sources, {})
    epg_rows = extract(args.epg)
    current_ids = {r["id"] for r in epg_rows}
    supplements = read_json(OUT / "schedule_supplement.json", [])
    epg_rows += [r for r in supplements if r.get("id") not in current_ids]
    rows = assemble(epg_rows, previous, sources, now)
    refresh_archive_pages(rows, previous, now.astimezone(JST))
    args.catalog.parent.mkdir(parents=True, exist_ok=True)
    payload = {"schema_version": 1, "sources": ["TIPSTAR", "楽天競馬"], "races": rows,
               "warning": "No video is playable until its direct URL has been independently verified."}
    args.catalog.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    args.playlist.write_text(m3u(rows), encoding="utf-8")
    print(f"EPG races: {len(rows)}; verified playable sources: "
          f"{sum(r['video_status'] == 'verified' for r in rows)}")


if __name__ == "__main__":
    main()
