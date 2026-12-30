#!/usr/bin/env python3
"""Verify retired blogs and YoiTV stay out of FreeWiFi while backups stay in yovi."""
from pathlib import Path
import re
import json
import sys

ROOT = Path(__file__).resolve().parent.parent
REQUIRED_YOVI_SHINORI = 66
REQUIRED_FREEWIFI_YOITV = 0
REQUIRED_YOVI_YOITV = 75
PROTECTED_TV_GROUPS = {"地上波 5002直": 15, "BS 5002直": 20, "CS 5002直": 29}


def entries(path):
    lines = (ROOT / path).read_text(encoding="utf-8-sig").splitlines()
    result = []
    for i, line in enumerate(lines):
        if not line.startswith("#EXTINF:"):
            continue
        j = i + 1
        while j < len(lines) and not lines[j].strip():
            j += 1
        uri = lines[j].strip() if j < len(lines) else ""
        m = re.search(r'tvg-id="([^"]+)"', line)
        result.append((m.group(1) if m else "",line,uri))
    return result


def is_135_backup(tag, url):
    return (tag.endswith(" (5002予備 135)")
            and url.startswith("http://203.156.125.135:5002/"))


def check_protected_tv_routes(free, tv):
    """Protect the approved direct routes and retained PH channels.

    The canonical TV playlist owns the URLs; FreeWiFi must preserve every
    protected channel/group and its exact current route. Never print URLs.
    """
    partitions = {}
    for label, rows in (("freewifi", free), ("tv", tv)):
        protected = {}
        counts = dict.fromkeys(PROTECTED_TV_GROUPS, 0)
        for cid, tag, url in rows:
            match = re.search(r'group-title="([^"]+)"', tag)
            if not match or match[1] not in counts or is_135_backup(tag, url):
                continue
            group = match[1]
            counts[group] += 1
            if not cid or cid in protected or not re.match(r"https?://[^/\s]+/", url):
                raise SystemExit(f"{label}: invalid or duplicate protected TV channel")
            protected[cid] = (group, url)
        if counts != PROTECTED_TV_GROUPS or len({url for _, url in protected.values()}) != len(protected):
            raise SystemExit(f"{label}: protected TV groups missing or duplicate routes: {counts}")
        partitions[label] = protected
    if partitions["freewifi"] != partitions["tv"]:
        raise SystemExit("freewifi: protected TV routes differ from canonical TV playlist")


def check():
    free = entries("freewifi")
    tv = entries("tv/playlist.m3u")
    yovi = entries("yovi")
    rch = entries("rakuten/playlist.m3u")
    for label, rows in (("freewifi",free),("tv",tv),("rakuten",rch)):
        leaked = [cid for cid,tag,url in rows if ("（newblog系）" in tag
                  or 'tvg-id="newblog.vod.' in tag
                  or "0i4neux01.charandom.blog/stream/jp/" in url
                       or "haru-clip?src=" in url or 'tvg-id="haru.vod.' in tag)]
        if leaked:
            raise SystemExit(f"{label}: newblog sources returned: {len(leaked)}")
    for label, rows in (("freewifi",free),("tv",tv),("yovi",yovi),("rakuten",rch)):
        retired = [(cid,url) for cid,tag,url in rows
                   if ("（newblog系）" in tag or 'tvg-id="newblog.vod.' in tag
                       or "haru.charandom.blog/stream/jp/" in url
                       or "0i4neux01.charandom.blog/stream/jp/" in url)]
        if retired:
            raise SystemExit(f"{label}: retired blog returned: {len(retired)}")
    yovi_text = (ROOT / "yovi").read_text(encoding="utf-8-sig")
    trial_begin = "# === YOVI_HARUKA_TRIAL_BEGIN ==="
    trial_end = "# === YOVI_HARUKA_TRIAL_END ==="
    if yovi_text.count(trial_begin) != yovi_text.count(trial_end) or yovi_text.count(trial_begin) > 1:
        raise SystemExit("yovi: invalid HARUKA trial markers")
    if trial_begin in yovi_text:
        before, remainder = yovi_text.split(trial_begin, 1)
        trial, after = remainder.split(trial_end, 1)
        if ":9394/stream/" in before or ":9394/stream/" in after:
            raise SystemExit("yovi: HARUKA stream outside dedicated trial block")
        allowed = {4, 5, 7, 8, 12, 17, 18, 20, 21, 22, 28, 116, 35, 36, 37, 38, 39, 40, 41, 44}
        for line in trial.splitlines():
            if line.startswith("#EXTINF:") and 'group-title="HARUKA試験 ' not in line:
                raise SystemExit("yovi: non-trial channel inside HARUKA block")
            if ":9394/stream/" in line:
                match = re.fullmatch(r"http://[A-Za-z0-9.:-]+:9394/stream/(\d+)\.m3u8", line)
                if not match or int(match.group(1)) not in allowed:
                    raise SystemExit("yovi: unapproved HARUKA URL in trial block")
        if 'group-title="HARUKA試験 ' in before or 'group-title="HARUKA試験 ' in after:
            raise SystemExit("yovi: HARUKA trial group outside managed block")
    elif ":9394/stream/" in yovi_text:
        raise SystemExit("yovi: obsolete HARUKA URLs outside trial")
    if any("haru.charandom.blog" in x for x in yovi_text.splitlines() if x.startswith("#EXTM3U")):
        raise SystemExit("yovi: stale HARU EPG playlist header returned")
    if "# === NEWBLOG_VOD_START ===" in yovi_text or "# === NEWBLOG_VOD_END ===" in yovi_text:
        raise SystemExit("yovi: retired newblog VOD markers returned")
    def is_shinori(tag, url):
        return "sinori" in tag.casefold() or "ri.shinori.my.id/" in url.casefold()

    shinori = [(cid, tag, url) for cid, tag, url in yovi if is_shinori(tag, url)]
    if (len(shinori) != REQUIRED_YOVI_SHINORI
            or len({cid for cid, _, _ in shinori}) != REQUIRED_YOVI_SHINORI
            or len({url for _, _, url in shinori}) != REQUIRED_YOVI_SHINORI):
        raise SystemExit("yovi: 66 unique moved Shinori sources required")
    expected_groups = {"地上波 sinori": 15, "BS sinori": 20, "CS sinori": 31}
    for group, count in expected_groups.items():
        if sum(f'group-title="{group}"' in tag for _, tag, _ in shinori) != count:
            raise SystemExit(f"yovi: incorrect Shinori group count: {group}")
    for label,rows in (("freewifi",free),("tv",tv)):
        if any(is_shinori(tag, url) for _,tag,url in rows):
            raise SystemExit(f"{label}: Shinori moved to yovi; refusing reintroduction")
        yoitv_rows = [(cid, tag, url) for cid,tag,url in rows
                      if "/tv/yoitv.php" in url.casefold() or "yoitv" in tag.casefold()]
        if len(yoitv_rows) != REQUIRED_FREEWIFI_YOITV:
            raise SystemExit(f"{label}: retired YoiTV sources reappeared: {len(yoitv_rows)}")
    if sum("/tv/yoitv.php" in url for _,_,url in yovi) < REQUIRED_YOVI_YOITV:
        raise SystemExit("yovi: YoiTV minimum 75 violated")
    check_protected_tv_routes(free, tv)
    # Validate deployed hosts separately from the transport-independent overlay.
    for cid, tag, url in free:
        if "5002直" not in tag or is_135_backup(tag, url):
            continue
        host = "103.197.59.101" if 'group-title="地上波 5002直"' in tag else "203.156.125.132"
        if not url.startswith(f"http://{host}:5002/"):
            raise SystemExit(f"freewifi: unexpected 5002 source for {cid}")
    # TOKYO MX1 135 backup removed at the user's request (2026-12-30).
    backup_ids = ({f"hdgd{i:02d}" for i in range(1, 9)} - {"hdgd08"}) | {"cs11", "cs13", "cs18"}
    backup_partitions = {}
    for label, rows in (("freewifi", free), ("tv", tv)):
        backups = []
        for index, (cid, tag, url) in enumerate(rows):
            if not url.startswith("http://203.156.125.135:5002/"):
                continue
            if not is_135_backup(tag, url) or not index:
                raise SystemExit(f"{label}: invalid 135 backup label")
            parent_cid, parent_tag, parent_url = rows[index - 1]
            if cid != parent_cid or not parent_tag.endswith(" (5002直)") or is_135_backup(parent_tag, parent_url):
                raise SystemExit(f"{label}: 135 backup not adjacent to primary: {cid}")
            if re.search(r'group-title="([^"]+)"', tag).group(1) != re.search(r'group-title="([^"]+)"', parent_tag).group(1):
                raise SystemExit(f"{label}: 135 backup not in primary group: {cid}")
            backups.append((cid, tag, url))
        ids = [url.split("/")[-1].split(".")[0] for _, _, url in backups]
        if len(ids) != len(backup_ids) or set(ids) != backup_ids:
            raise SystemExit(f"{label}: missing or duplicate 135 backups")
        backup_partitions[label] = backups
    if backup_partitions["freewifi"] != backup_partitions["tv"]:
        raise SystemExit("freewifi: 135 backup routes differ from canonical TV playlist")
    if any(url.startswith("http://203.156.125.135:5002/") for _, _, url in yovi):
        raise SystemExit("yovi: moved 135 backups returned")
    # Preserve the original independent 5002 protection.
    if len({url for _, _, url in yovi if ":5002/" in url and "203.156.125.135:" not in url}) < 18:
        raise SystemExit("yovi: protected 5002 URLs missing")
    names = [tag.rsplit(",", 1)[-1].strip() for _, tag, _ in free]
    status = json.loads((ROOT / "today_jra_status.json").read_text(encoding="utf-8-sig"))
    if 'jra.gch' not in status.get('active_ids', []):
        raise SystemExit('freewifi: MAIN must be active every day')
    expected = 1
    for name in ("GCH MAIN HQ", "GCH（5002直）"):
        if names.count(name) != expected:
            raise SystemExit(f"freewifi: required GCH source missing or duplicated: {name}")
    if expected:
        # The GCH generator owns the approved direct route; compare the exact
        # configured URL without assuming its transport port or logging it.
        sys.path.insert(0, str(ROOT))
        from freewifi_today_jra import GCH_PROVIDER_BACKUPS
        configured = dict(GCH_PROVIDER_BACKUPS).get("GCH（5002直）")
        main = [url for _, tag, url in free if tag.rsplit(",", 1)[-1].strip() == "GCH MAIN HQ"]
        direct = [url for _, tag, url in free if tag.rsplit(",", 1)[-1].strip() == "GCH（5002直）"]
        if len(main) != 1 or "/gchmain_master.m3u8" not in main[0]:
            raise SystemExit("freewifi: incorrect GCH MAIN HQ route")
        if not configured or direct != [configured] or configured == main[0]:
            raise SystemExit("freewifi: incorrect configured GCH direct route")
    for name in ("グリーンチャンネル MAIN HQ", "グリーンチャンネル (5002直)", "グリーンチャンネル（coffee）", "GCH（coffee）", "グリーンチャンネル MAIN LQ", "グリーンチャンネル（sinori）"):
        if name in names:
            raise SystemExit(f"freewifi: retired GCH source returned: {name}")
    if any(cid.startswith("jra.") and cid.endswith(".lq") for cid, _, _ in free):
        raise SystemExit("freewifi: retired JRA LQ route returned")
    print("Source partition OK: retired HARU/newblog/YoiTV absent from FreeWiFi; canonical TV and GCH preserved; Shinori and other yovi backups preserved")


if __name__ == "__main__":
    check()
