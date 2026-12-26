"""Canonical final public-sports projection. Run on latest main before committing.
Acquisition workers retain their own cadence; no worker publishes an independently
formatted race grid. Never change TV/VOD or BOAT playback availability.
"""
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timedelta, time
from pathlib import Path
import argparse
import json
import re
import xml.etree.ElementTree as ET
from normalize_race_epg_switch import normalize_root, validate_root, is_target, fmt, parse_xmltv, strip_mode_emoji
from sports_race_time import JST, race_time, keirin_emergency_cancelled

LOCAL = Path("public_sports_epg_local.xml")
GUIDES = Path("guides.xml")
VERIFIED = Path("verified_daily_status.json")
VENUES = ("keirin.", "chihou.", "auto.", "boat.")
NONBOAT = ("keirin.", "chihou.", "auto.")
CANCEL = ("中止", "開催予定に変更", "順延")
MODES = {"morning":"モーニング","day":"デイ","twilight":"薄暮","night":"ナイター",
         "midnight":"ミッドナイト","overnight":"オーバーミッドナイト"}

def cid_of(el):
    return el.get("id", "") if el.tag == "channel" else el.get("channel", "") if el.tag == "programme" else ""

def title(p):
    return p.findtext("title") or ""

def group_day(p):
    r = race_time(p)
    if r:
        return r["day"]
    start = parse_xmltv(p.get("start"))
    return start.date() if start else None

def race_keys(rows):
    return {(r["race"], r["dt"]) for p in rows if (r := race_time(p))}

def write(root, path):
    channels = [p for p in root if p.tag == "channel"]
    other = [p for p in root if p.tag not in ("programme", "channel")]
    progs = sorted(root.findall("programme"), key=lambda p: (p.get("start",""),p.get("channel","")))
    root[:] = channels + other + progs
    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    tree.write(path, encoding="utf-8", xml_declaration=True)

def groups(root, day):
    out = defaultdict(list)
    for p in root.findall("programme"):
        if group_day(p) == day:
            out[cid_of(p)].append(p)
    return out

def merge_fresh(old, fresh, day):
    """Retain same-day successful non-BOAT cards if new acquisition is partial.
    Explicit cancellation wins. Never promote yesterday's rows to today.
    BOAT worker is the authoritative source for its current-day rows.
    """
    old_groups, new_groups = groups(old, day), groups(fresh, day)
    old_channels = {cid_of(p):p for p in old.findall("channel")}
    fresh_channels = {cid_of(p) for p in fresh.findall("channel")}
    for cid, rows in old_groups.items():
        incoming = new_groups.get(cid, [])
        if cid.startswith("boat."):
            use_old = bool(rows)
        elif is_target(cid):
            use_old = (len(race_keys(rows)) > len(race_keys(incoming))
                       and not any(any(x in title(p) for x in CANCEL) for p in incoming))
        else:
            use_old = False
        if not use_old:
            continue
        for p in incoming:
            fresh.remove(p)
        for p in rows:
            fresh.append(deepcopy(p))
        if cid not in fresh_channels and cid in old_channels:
            fresh.insert(0, deepcopy(old_channels[cid]))
            fresh_channels.add(cid)
        print("Retained current-day card", cid, len(race_keys(rows)))
    return fresh

def load_status():
    return json.loads(VERIFIED.read_text(encoding="utf-8-sig"))

def apply_keirin_emergency_cancellation(root, day):
    """Replace today's known KEIRIN race grid with a factual cancellation notice."""
    start = datetime.combine(day, time(0), JST)
    stop = start + timedelta(days=1)
    cancelled = set()
    for row in list(root.findall("programme")):
        cid = cid_of(row)
        if keirin_emergency_cancelled(cid, day) and group_day(row) == day:
            root.remove(row)
            cancelled.add(cid)
    for cid in sorted(cancelled):
        row = ET.SubElement(root, "programme", channel=cid, start=fmt(start), stop=fmt(stop))
        ET.SubElement(row, "title", lang="ja").text = "本日の競輪開催は中止"
        ET.SubElement(row, "desc", lang="ja").text = "2026年12月24日の全場開催中止（JKA発表）。"
    return root


# Temporary same-day fallback: 12/25 only. Both meetings announced and
# confirmed on sale by the licensed services; published race cards supply clocks.
# Do not extrapolate to tomorrow or add any of the canceled venues.
def apply_keirin_reopening(root, day):
    if day.isoformat() != "2026-12-25":
        return {}
    cards = {
        "keirin.seibuen": ("西武園", ("20:41","21:05","21:29","21:53","22:18","22:45","23:12")),
        "keirin.beppu": ("別府", ("20:57","21:21","21:45","22:09","22:36","23:03","23:30")),
    }
    verified = {}
    by_cid = groups(root, day)
    for cid, (name, times) in cards.items():
        rows = by_cid.get(cid, [])
        # Keep newer explicit cancellation or a complete real card.
        if any(any(x in title(p) for x in CANCEL) for p in rows):
            continue
        if len(race_keys(rows)) == len(times):
            verified[name] = "midnight"
            continue
        for p in rows:
            root.remove(p)
        if not any(cid_of(c) == cid for c in root.findall("channel")):
            c = ET.Element("channel", id=cid)
            ET.SubElement(c, "display-name").text = name + "けいりん"
            root.insert(0, c)
        clocks = [datetime.combine(day, time(*map(int, t.split(":"))), JST) for t in times]
        start = datetime.combine(day, time(0), JST)
        first = clocks[0] - timedelta(minutes=30)
        def add(a, b, name_text, desc):
            p = ET.SubElement(root, "programme", channel=cid, start=fmt(a), stop=fmt(b))
            ET.SubElement(p, "title", lang="ja").text = name_text
            ET.SubElement(p, "desc", lang="ja").text = desc
        add(start, first, f"本日{name}開催　1R{times[0]}発走　ミッドナイト",
            "12月25日開催再開確認済み・FⅡ初日。ミッドナイト。")
        for i, dt in enumerate(clocks):
            a = first if i == 0 else clocks[i-1] + timedelta(minutes=3)
            b = dt + timedelta(minutes=3)
            kind = "チャレンジ予選" if cid == "keirin.seibuen" else ("A級初日特選" if i == 6 else "A級予選")
            add(a, b, f"【{i+1}R】 {times[i]}発走　{kind}",
                f"{name} FⅡ 初日・ミッドナイト。12月25日確認済み発走予定。")
        verified[name] = "midnight"
    return verified

# Same-day schedule fallback while KEIRIN.JP is unavailable. Only these six
# 2026-12-26 meetings were confirmed by published day-of race cards.
def apply_keirin_dec26(root, day):
    if day.isoformat() != "2026-12-26":
        return {}
    cards = {
        "keirin.toride": ("取手", "day", ("11:05", "11:30", "11:56", "12:22", "12:48", "13:14", "13:40", "14:06", "14:33", "15:01", "15:30", "16:00")),
        "keirin.hiratsuka": ("平塚", "night", ("15:53", "16:17", "16:41", "17:05", "17:29", "17:54", "18:19", "18:44", "19:09", "19:35", "20:01", "20:30")),
        "keirin.sasebo": ("佐世保", "morning", ("08:50", "09:10", "09:31", "09:52", "10:13", "10:34", "10:55")),
        "keirin.seibuen": ("西武園", "midnight", ("20:41", "21:05", "21:29", "21:53", "22:18", "22:45", "23:12")),
        "keirin.matsusaka": ("松阪", "midnight", ("20:49", "21:13", "21:37", "22:01", "22:27", "22:54", "23:21")),
        "keirin.beppu": ("別府", "midnight", ("20:57", "21:21", "21:45", "22:09", "22:36", "23:03", "23:30")),
    }
    verified = {}
    by_cid = groups(root, day)
    for cid, (name, mode, times) in cards.items():
        rows = by_cid.get(cid, [])
        if any(any(x in title(p) for x in CANCEL) for p in rows):
            continue
        if len(race_keys(rows)) == len(times):
            verified[name] = mode
            continue
        for p in rows:
            root.remove(p)
        if not any(cid_of(c) == cid for c in root.findall("channel")):
            c = ET.Element("channel", id=cid)
            ET.SubElement(c, "display-name").text = name + "けいりん"
            root.insert(0, c)
        clocks = [datetime.combine(day, time(*map(int, t.split(":"))), JST) for t in times]
        first = clocks[0] - timedelta(minutes=30)
        label = MODES[mode]
        def add(a, b, name_text):
            p = ET.SubElement(root, "programme", channel=cid, start=fmt(a), stop=fmt(b))
            ET.SubElement(p, "title", lang="ja").text = name_text
            ET.SubElement(p, "desc", lang="ja").text = f"{name}・{label}。12月26日確認済み発走予定。配信可否は未確認。"
        add(datetime.combine(day, time(0), JST), first, f"本日{name}開催　1R{times[0]}発走　{label}")
        for i, dt in enumerate(clocks):
            add(first if i == 0 else clocks[i-1] + timedelta(minutes=3),
                dt + timedelta(minutes=3), f"【{i+1}R】 {times[i]}発走")
        verified[name] = mode
    return verified


# 12/27 day-of cards: K-Dreams and Odds Park published schedule, post times
# cross-checked with netkeirin / K-Dreams race details. Never extend to 12/28.
def apply_keirin_dec27(root, day):
    if day.isoformat() != "2026-12-27":
        return {}
    cards = {
        "keirin.sasebo": ("佐世保", "morning", ("08:50", "09:10", "09:31", "09:52", "10:13", "10:34", "10:55")),
        "keirin.toride": ("取手", "day", ("11:05", "11:30", "11:56", "12:22", "12:48", "13:14", "13:40", "14:06", "14:33", "15:01", "15:30", "16:00")),
        "keirin.hiratsuka": ("平塚", "night", ("15:53", "16:19", "16:43", "17:07", "17:31", "17:55", "18:19", "18:43", "19:08", "19:34", "20:01", "20:30")),
        "keirin.maebashi": ("前橋", "night", ("16:07", "16:31", "16:55", "17:19", "17:43", "18:07", "18:31", "18:55", "19:21", "19:47", "20:15")),
        "keirin.seibuen": ("西武園", "midnight", ("20:35", "20:55", "21:15", "21:35", "21:55", "22:15", "22:35")),
        "keirin.gifu": ("岐阜", "midnight", ("20:40", "21:00", "21:20", "21:40", "22:00", "22:20", "22:40", "23:00", "23:20")),
        "keirin.matsusaka": ("松阪", "midnight", ("20:43", "21:03", "21:23", "21:43", "22:03", "22:23", "22:43")),
        "keirin.beppu": ("別府", "midnight", ("20:46", "21:06", "21:26", "21:46", "22:06", "22:26", "22:46")),
        "keirin.matsudo": ("松戸", "midnight", ("20:50", "21:10", "21:30", "21:50", "22:10", "22:30", "22:50", "23:10", "23:30")),
    }
    verified = {}
    by_cid = groups(root, day)
    for cid, (name, mode, times) in cards.items():
        rows = by_cid.get(cid, [])
        if any(any(x in title(p) for x in CANCEL) for p in rows):
            continue
        if len(race_keys(rows)) == len(times):
            verified[name] = mode
            continue
        for p in rows:
            root.remove(p)
        if not any(cid_of(c) == cid for c in root.findall("channel")):
            c = ET.Element("channel", id=cid)
            ET.SubElement(c, "display-name").text = name + "けいりん"
            root.insert(0, c)
        clocks = [datetime.combine(day, time(*map(int, t.split(":"))), JST) for t in times]
        first = clocks[0] - timedelta(minutes=30)
        label = MODES[mode]
        def add(a, b, name_text):
            p = ET.SubElement(root, "programme", channel=cid, start=fmt(a), stop=fmt(b))
            ET.SubElement(p, "title", lang="ja").text = name_text
            ET.SubElement(p, "desc", lang="ja").text = f"{name}・{label}。12月27日確認済み発走予定。配信可否は未確認。"
        add(datetime.combine(day, time(0), JST), first, f"本日{name}開催　1R{times[0]}発走　{label}")
        for i, dt in enumerate(clocks):
            add(first if i == 0 else clocks[i-1] + timedelta(minutes=3),
                dt + timedelta(minutes=3), f"【{i+1}R】 {times[i]}発走")
        verified[name] = mode
    return verified


def merge_files(fresh_path, verified_path):
    now = datetime.now(JST)
    new_status = json.loads(verified_path.read_text(encoding="utf-8-sig"))
    if new_status.get("date") != now.date().isoformat():
        raise RuntimeError("stale acquisition snapshot")
    old_status = load_status() if VERIFIED.exists() else {}
    fresh = ET.parse(fresh_path).getroot()
    if LOCAL.exists() and LOCAL.stat().st_size:
        old = ET.parse(LOCAL).getroot()
        fresh = merge_fresh(old, fresh, now.date())
    # Recover verified venue metadata only for retained actual current-day cards.
    if old_status.get("date") == now.date().isoformat():
        from epg.keirin_epg_direct import KEIRIN_IDS
        from epg.keiba_epg_direct import TVG_IDS
        from epg.autorace_epg_direct import AUTO
        mappings = {"競輪": KEIRIN_IDS, "地方競馬": TVG_IDS,
                    "オートレース": {k:v[0] for k,v in AUTO.items()}}
        by_cid = groups(fresh, now.date())
        for sport, mapping in mappings.items():
            for name in old_status.get("public_sports", {}).get(sport, []):
                rows = by_cid.get(mapping.get(name), [])
                if not race_keys(rows) or any(any(x in title(p) for x in CANCEL) for p in rows):
                    continue
                dest = new_status.setdefault("public_sports", {}).setdefault(sport, [])
                if name not in dest:
                    dest.append(name)
                mode = old_status.get("public_sports_modes", {}).get(sport, {}).get(name)
                if mode:
                    new_status.setdefault("public_sports_modes", {}).setdefault(sport, {}).setdefault(name,mode)
        for cid in old_status.get("jra_active_ids", []):
            if race_keys(by_cid.get(cid, [])) and cid not in new_status.setdefault("jra_active_ids", []):
                new_status["jra_active_ids"].append(cid)
    if keirin_emergency_cancelled("keirin.all", now.date()):
        apply_keirin_emergency_cancellation(fresh, now.date())
        new_status.setdefault("public_sports", {})["競輪"] = []
        new_status.setdefault("public_sports_modes", {})["競輪"] = {}
    reopened = apply_keirin_reopening(fresh, now.date())
    reopened.update(apply_keirin_dec26(fresh, now.date()))
    reopened.update(apply_keirin_dec27(fresh, now.date()))
    if reopened:
        names = new_status.setdefault("public_sports", {}).setdefault("競輪", [])
        for name in reopened:
            if name not in names:
                names.append(name)
        new_status.setdefault("public_sports_modes", {}).setdefault("競輪", {}).update(reopened)
    write(fresh, LOCAL)
    VERIFIED.write_text(json.dumps(new_status, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")

def prepare(root, day):
    """Turn confirmed provisional schedules into honest all-day waiting guides."""
    start = datetime.combine(day, time(0), JST)
    end = start + timedelta(days=1)
    apply_keirin_emergency_cancellation(root, day)
    apply_keirin_reopening(root, day)
    apply_keirin_dec26(root, day)
    apply_keirin_dec27(root, day)
    by_cid = groups(root, day)
    for cid, rows in by_cid.items():
        if not cid.startswith(VENUES):
            continue
        if race_keys(rows) or any(any(x in title(p) for x in CANCEL) for p in rows):
            continue
        official = [p for p in rows if "開催予定" in title(p) and
                    any(x in (p.findtext("desc") or "") for x in ("公式開催表", "公式出走表"))]
        if not official:
            continue
        name = next((c.findtext("display-name") for c in root.findall("channel") if cid_of(c)==cid), cid)
        for p in rows:
            root.remove(p)
        p = ET.SubElement(root,"programme",channel=cid,start=fmt(start),stop=fmt(end))
        ET.SubElement(p,"title",lang="ja").text = f"本日{name}開催　発走時刻取得待ち"
        ET.SubElement(p,"desc",lang="ja").text = "公式開催日程で開催確認済み。発走時刻は未取得です。"
    normalize_root(root)
    validate_root(root,"canonical public sports")
    return root

def project(local, guides, prefixes=VENUES):
    """Replace only race venue channels. Preserve all other guide entries."""
    # Keep previous days in guides; replace today/future using canonical source.
    today = datetime.now(JST).date()
    authoritative = {cid_of(p) for p in local.findall("channel") if cid_of(p).startswith(prefixes)}
    existing = {cid_of(p) for p in guides.findall("channel")}
    for p in list(guides.findall("programme")):
        if cid_of(p).startswith(prefixes) and (d := group_day(p)) is not None and d >= today:
            guides.remove(p)
    for p in local.findall("channel"):
        cid = cid_of(p)
        if cid in authoritative and cid not in existing:
            guides.insert(0,deepcopy(p))
            existing.add(cid)
    for p in local.findall("programme"):
        if cid_of(p) in authoritative and (d := group_day(p)) is not None and d >= today:
            guides.append(deepcopy(p))

def validate_visible(local, guides, playlist, day, prefixes=VENUES):
    ids = []
    for line in playlist.splitlines():
        if not line.startswith("#EXTINF:") or 'group-title="今日の開催場"' not in line:
            continue
        m = re.search(r'tvg-id="([^"]+)"',line)
        if m and m.group(1).startswith(prefixes):
            ids.append(m.group(1))
    if len(ids) != len(set(ids)):
        raise RuntimeError("duplicate sports playlist IDs")
    lg, gg = groups(local, day), groups(guides, day)
    errors = []
    for cid in ids:
        a, b = lg.get(cid,[]),gg.get(cid,[])
        sig = lambda rows: sorted((p.get("start"),p.get("stop"),title(p)) for p in rows)
        if not a or sig(a) != sig(b):
            errors.append(cid)
    if errors:
        raise RuntimeError("playlist/EPG mismatch: "+", ".join(errors))
    print("Canonical public sports consistency OK", day, "visible venues",len(ids))

MODE_ICONS = {
    "モーニング": "🌅", "デイ": "☀️", "薄暮": "🌆", "ナイター": "🌙",
    "ミッドナイト": "⭐️", "オーバーミッドナイト": "⭐️",
}
MODE_SUFFIX = re.compile(
    r"\s+(" + "|".join(map(re.escape, sorted(MODE_ICONS, key=len, reverse=True))) + r")\s*$"
)


def label_public_guide(root, earliest_day):
    """Decorate confirmed meeting titles only; never alter race times or sources."""
    meetings = defaultdict(list)
    for row in root.findall("programme"):
        channel = cid_of(row)
        if is_target(channel) and (day := group_day(row)) is not None and day >= earliest_day:
            meetings[channel, day].append(row)

    for (channel, _day), rows in meetings.items():
        # Use a published meeting's explicit mode, not the hour of a race.
        # Central JRA meeting feeds are day sessions; GCH TV isn't a target.
        icon = ""
        for row in rows:
            name = title(row)
            plain = strip_mode_emoji(name)
            if not (plain.startswith("本日") and "開催" in plain):
                continue
            if suffix := MODE_SUFFIX.search(plain):
                icon = MODE_ICONS[suffix[1]]
                break
            if plain != name:
                icon = name.split()[0]
        if not icon:
            icon = next((name.split()[0] for row in rows
                         if (name := title(row)) != strip_mode_emoji(name)), "")
        if not icon and channel.startswith("jra.") and race_keys(rows):
            icon = MODE_ICONS["デイ"]
        if not icon:
            continue
        for row in rows:
            name = strip_mode_emoji(title(row))
            if not (race_time(row) or (name.startswith("本日") and "開催" in name)):
                continue
            if name.startswith("本日"):
                name = MODE_SUFFIX.sub("", name)
            row.find("title").text = f"{icon} {name}"


def publish(prefixes=VENUES):
    local = prepare(ET.parse(LOCAL).getroot(),datetime.now(JST).date())
    guides = ET.parse(GUIDES).getroot()
    project(local,guides,prefixes)
    # JRA regional HQ/LQ projection is made by jra_epg_merge before this gate;
    # its race boundaries are normalized here without touching normal GCH TV.
    normalize_root(guides)
    validate_root(guides,"canonical guides")
    validate_visible(local,guides,Path("freewifi").read_text(encoding="utf-8-sig"),datetime.now(JST).date(),prefixes)
    label_public_guide(guides,datetime.now(JST).date())
    write(local,LOCAL)
    write(guides,GUIDES)

if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--merge-fresh",nargs=2,type=Path)
    args=p.parse_args()
    if args.merge_fresh:
        merge_files(*args.merge_fresh)
    else:
        publish()
