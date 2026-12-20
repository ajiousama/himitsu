#!/usr/bin/env python3
from __future__ import annotations

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import requests

CONTENTS_API = "https://contents-api.tver.jp/contents/api"
PLAYBACK_RESOLVER = "https://himitsu-six.vercel.app/api/tver-special"
OUT = Path("tver/playlist.m3u")
STATUS = Path("tver/live_status.json")
TIMEOUT = 12
CATALOG_SOURCE = "tver_public_special_live_listing_v2"
TERRESTRIAL_GROUP = "地上波 TVer"
REALTIME_GROUP = "TVerﾘｱﾙﾀｲﾑ"

LOGOS = {
    "news24": "https://raw.githubusercontent.com/ajiousama/himitsu/main/logos/contrast/tver.news24_ecf50e0e.png",
    "tbs news": "https://raw.githubusercontent.com/ajiousama/himitsu/main/logos/contrast/tver.tbs_newsdig_65e73997.png",
    "politics": "https://raw.githubusercontent.com/ajiousama/himitsu/main/tver/logos/politics_live.jpg",
    "sports": "https://raw.githubusercontent.com/ajiousama/himitsu/main/tver/logos/sports_live.jpg",
}

# Keep the user-adopted politics/sports logos stable on every 10-minute refresh.
POLITICS_RE = re.compile(r"政治|国会|参議院|衆議院|首相|選挙|党首|内閣|政党|党大会")
SPORTS_RE = re.compile(
    r"スポーツ|野球|巨人|阪神|DeNA|中日|広島|ヤクルト|クライマックス|日本シリーズ|"
    r"サッカー|Jリーグ|駅伝|マラソン|競馬|GⅠ|GⅡ|GI|GII|"
    r"テニス|バスケ|バレー|ゴルフ|ラグビー|陸上|オリンピック|"
    r"競輪|競艇|ボートレース|オートレース|プロ野球|高校野球|スポーツスペシャル|"
    r"フィギュア|スケート|水泳|卓球|相撲|格闘技|柔道|"
    r"ソフトボール|スポーツ中継|トーナメント|ワールドカップ",
    re.I,
)


def safe_id(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("_") or "live"


def clean_title(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def useful_title(title: str) -> bool:
    if not title or title in {"配信休止", "配信準備中"}:
        return False
    return bool(re.search(r"[A-Za-z0-9一-龯ぁ-んァ-ヶ]", title))


def epoch_seconds(value) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def is_on_air(row: dict, now: int) -> bool:
    """Only publish actual broadcast windows; timestamps are Unix seconds."""
    start = epoch_seconds(row.get("start_at"))
    end = epoch_seconds(row.get("end_at"))
    return (not start or now >= start) and (not end or now < end)


def is_not_finished(row: dict, now: int) -> bool:
    end = epoch_seconds(row.get("end_at"))
    return not end or now < end


def cached_catalog() -> dict:
    """Allow deadline-based expiry cleanup even when TVer discovery fails."""
    previous = json.loads(STATUS.read_text(encoding="utf-8"))
    if not (previous.get("entries") or previous.get("schedule")):
        raise RuntimeError("no previous TVer catalog to filter")
    return {
        "special": previous.get("entries") or [],
        "schedule": previous.get("schedule") or [],
        "resolver": previous.get("resolver"),
        "region": previous.get("resolver_region"),
        "simul": previous.get("simul_on_air") or [],
    }


def logo_for(title: str, series_title: str = "") -> str:
    low = title.lower()
    if "news24" in low:
        return LOGOS["news24"]
    if "tbs" in low and "news" in low:
        return LOGOS["tbs news"]
    combined = title + " " + series_title
    if POLITICS_RE.search(combined):
        return LOGOS["politics"]
    if SPORTS_RE.search(combined):
        return LOGOS["sports"]
    return ""


def tvg_id_for(title: str, live_id: str) -> str:
    low = title.lower()
    if "news24" in low:
        return "tver.news24"
    if "tbs" in low and "news" in low:
        return "tver.tbs_newsdig"
    return "tver.special." + safe_id(live_id)


def group_for(tvg_id: str, genre_ids: list[str]) -> str:
    """Route non-sports special broadcasts to the existing terrestrial group.

    Continuous news, sports and unclassified cached rows keep their old group.
    All entries remain in the managed live block so expiry still applies.
    """
    if tvg_id.startswith("tver.special.") and genre_ids and "sports" not in genre_ids:
        return TERRESTRIAL_GROUP
    return REALTIME_GROUP


def public_json(path: str, params: dict | None = None) -> dict:
    r = requests.get(
        CONTENTS_API + path, params=params,
        headers={"x-tver-platform-type": "web", "Cache-Control": "no-cache"},
        timeout=TIMEOUT,
    )
    r.raise_for_status()
    return r.json()


def list_specials(kind: str) -> dict:
    items = {}
    cursor = ""
    seen = set()
    for _ in range(6):
        params = {"type": kind}
        if cursor:
            params["cursor"] = cursor
        floor = public_json("/v1/page/special_live/list", params)["floor"]
        for section in floor["sections"]:
            for item in section.get("items", []):
                live_id = item.get("id") or ""
                if item.get("item_type") == "special_live" and re.fullmatch(r"le[a-z0-9]{6,20}", live_id):
                    items[live_id] = item
        cursor = floor.get("cursor")
        if not cursor:
            return items
        if cursor in seen:
            break
        seen.add(cursor)
    raise RuntimeError(f"TVer {kind} listing pagination incomplete")


def timestamp(value) -> int:
    if not isinstance(value, str):
        return 0
    try:
        date = datetime.fromisoformat(value)
        return int(date.timestamp()) if date.tzinfo else 0
    except ValueError:
        return 0


def special_row(item: dict) -> dict:
    live_id = item["id"]
    doc = public_json("/v2/live_episodes/" + live_id)
    detail = doc["live_episode"]
    if detail.get("id") != live_id:
        raise ValueError("TVer detail does not match listed programme")
    # The listing already restricts candidates to official special_live items.
    # Variety, politics and other genres can have special live broadcasts too.
    start, end = timestamp(detail.get("start_at")), timestamp(detail.get("end_at"))
    title = clean_title(detail.get("title") or item.get("title"))
    if not (0 < start < end and useful_title(title)):
        raise ValueError("Missing official special live broadcast window or title")
    series = doc.get("series") or {}
    return {
        "id": live_id, "title": title,
        "seriesTitle": clean_title(series.get("title")),
        "broadcasterName": detail.get("broadcast_provider_id"),
        "startAt": start, "endAt": end,
        "genre_ids": sorted({g["id"] for g in detail.get("genres", []) or []
                             if isinstance(g, dict) and isinstance(g.get("id"), str) and g["id"]}),
    }


def fetch_catalog() -> dict:
    """Discover all official special live genres; leave playback untouched."""
    try:
        data = cached_catalog()
    except (FileNotFoundError, RuntimeError):
        data = {"special": [], "schedule": []}
    with ThreadPoolExecutor(max_workers=4) as pool:
        scheduled, onair = pool.map(list_specials, ("scheduled", "onair"))
        candidates = {**scheduled, **onair}

        def fetch(item):
            try:
                return special_row(item), None
            except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError) as exc:
                return None, f"{item['id']}: {exc}"

        results = list(pool.map(fetch, candidates.values()))

    fresh = {row["id"]: row for row, _ in results if row}
    errors = [err for _, err in results if err]
    # Retain previously known entries on a partial response or if the public
    # listing temporarily drops an item. The original deadline filter still runs.
    data["special"] = [row for row in data["special"] if row.get("id") not in fresh]
    data["schedule"] = [
        row for row in data["schedule"] if row.get("id") not in fresh
    ] + list(fresh.values())
    data.update(
        resolver=CONTENTS_API, region=None,
        discovery_source=CATALOG_SOURCE, discovery_count=len(fresh),
        discovery_error="; ".join(errors) if errors else None,
    )
    return data


def normalize(items: list[dict]) -> list[dict]:
    rows: list[dict] = []
    seen: set[str] = set()
    for item in items:
        live_id = str(item.get("id") or "").strip()
        title = clean_title(item.get("title"))
        if not re.fullmatch(r"le[a-z0-9]+", live_id, re.I):
            continue
        if not useful_title(title):
            continue
        if live_id in seen:
            continue
        seen.add(live_id)

        tvg_id = tvg_id_for(title, live_id)
        genre_ids = sorted({g for g in item.get("genre_ids", []) or [] if isinstance(g, str) and g})
        rows.append({
            "id": live_id,
            "title": title,
            "series_title": clean_title(item.get("seriesTitle") or item.get("series_title")),
            "broadcaster": clean_title(item.get("broadcasterName") or item.get("broadcaster")),
            "tvg_id": tvg_id,
            "genre_ids": genre_ids,
            "group_title": group_for(tvg_id, genre_ids),
            "logo": logo_for(title, clean_title(item.get("seriesTitle") or item.get("series_title"))),
            "url": PLAYBACK_RESOLVER + "?special=" + quote(live_id, safe=""),
            "start_at": item.get("startAt") if item.get("startAt") is not None else item.get("start_at"),
            "end_at": item.get("endAt") if item.get("endAt") is not None else item.get("end_at"),
        })
    return rows


def build() -> None:
    now = int(time.time())
    discovery_error = None
    try:
        data = fetch_catalog()
        if not (data.get("special") or data.get("schedule")):
            raise RuntimeError("TVer discovery and cache contain no live or scheduled programmes")
        discovery_error = data.get("discovery_error")
    except Exception as exc:
        discovery_error = str(exc)
        print(f"TVer discovery unavailable; pruning old catalog by end_at: {exc}")
        data = cached_catalog()

    # The resolver can continue listing a programme after its published endAt.
    # Never let old catalogue rows resurrect an already finished broadcast.
    # Some TVer event streams (notably sports) remain in "schedule" even
    # after their official start time. Promote them at startAt so FreeWiFi
    # does not miss a live event while the Special listing lags behind.
    special_rows = normalize(data.get("special") or [])
    schedule_rows = normalize(data.get("schedule") or [])
    active_by_id = {}
    for row in special_rows + schedule_rows:
        if is_on_air(row, now):
            active_by_id.setdefault(row["id"], row)
    active = list(active_by_id.values())
    schedule = [row for row in schedule_rows if is_not_finished(row, now)]

    active.sort(key=lambda x: x["title"])
    schedule.sort(key=lambda x: (int(x.get("start_at") or 0), x["title"]))

    lines = ["#EXTM3U", "", "### TVerﾘｱﾙﾀｲﾑ", ""]
    for row in active:
        attrs = [
            f'tvg-id="{row["tvg_id"]}"',
            f'tvg-name="{row["title"]}"',
            f'group-title="{row["group_title"]}"',
        ]
        if row["logo"]:
            attrs.insert(2, f'tvg-logo="{row["logo"]}"')
        lines.append(f'#EXTINF:-1 {" ".join(attrs)},{row["title"]}')
        lines.append(row["url"])
        lines.append("")

    OUT.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    STATUS.write_text(
        json.dumps(
            {
                "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "resolver": data.get("resolver"),
                "resolver_region": data.get("region"),
                "discovery_source": data.get("discovery_source", "cached"),
                "discovery_count": data.get("discovery_count", 0),
                "discovery_error": discovery_error,
                "expires_by_end_at": True,
                "special_count": len(active),
                "schedule_count": len(schedule),
                "simul_on_air": data.get("simul") or [],
                "entries": active,
                "schedule": schedule,
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    print(f"TVer Special Live synced: active={len(active)} scheduled={len(schedule)}")
    for row in active:
        print(f"  LIVE {row['id']} {row['title']}")
    for row in schedule:
        if row["id"] not in {x["id"] for x in active}:
            print(f"  NEXT {row['id']} {row['start_at']} {row['title']}")


if __name__ == "__main__":
    build()
