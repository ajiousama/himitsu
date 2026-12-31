"""Apply official TVer schedule and explicit off-air gaps to terrestrial IDs."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone, time
from pathlib import Path
import os
import xml.etree.ElementTree as ET

IDS = ("ntv", "ex", "tbs", "tx", "cx")
JST = timezone(timedelta(hours=9))
FMT = "%Y%m%d%H%M%S %z"
OFF_AIR = {"配信休止", "配信休止中", "配信準備中"}
NOTICE = {"配信番組のお知らせ"}

def stamp(p, name):
    return datetime.strptime(p.attrib[name], FMT)

def title(p):
    return (p.findtext("title") or "").strip()

def is_off_air(p):
    return title(p) in OFF_AIR

def next_programme(rows, start):
    return next((p for p in rows if stamp(p, "start") >= start
                 and title(p) not in NOTICE and not is_off_air(p)), None)

def label(next_p):
    if next_p is None:
        return "配信休止中｜次回未発表"
    dt = stamp(next_p, "start").astimezone(JST)
    return f"配信休止中｜次回 {dt.month}/{dt.day} {dt:%H:%M} {title(next_p)}"

def pause(start, stop, cid, next_p):
    p = ET.Element("programme", start=start.strftime(FMT), stop=stop.strftime(FMT), channel=cid)
    ET.SubElement(p, "title", lang="ja").text = label(next_p)
    ET.SubElement(p, "desc", lang="ja").text = (
        "TVer公式リアルタイム配信予定に番組がない時間帯です。次回は公式掲載予定に基づきます。"
        if next_p is not None else "TVer公式リアルタイム配信の次回日時は未発表です。"
    )
    return p

def display_rows(entries, cid, now):
    """Only fresh, validated listings can imply off-air gaps. Never overlap real slots."""
    rows = sorted(entries, key=lambda p: stamp(p, "start"))
    if not rows:
        return []
    for i, p in enumerate(rows):
        if not title(p) or stamp(p, "stop") <= stamp(p, "start"):
            raise ValueError(f"invalid official slot: {cid}")
        if i and stamp(p, "start") < stamp(rows[i-1], "stop"):
            raise ValueError(f"overlapping official slots: {cid}")
    floor = datetime.combine(now.astimezone(JST).date(), time(), JST)
    result = []
    cursor = min(floor, stamp(rows[0], "start"))
    for p in rows:
        start, stop = stamp(p, "start"), stamp(p, "stop")
        left = max(cursor, floor)
        if start > left:
            result.append(pause(left, start, cid, next_programme(rows, start)))
        if is_off_air(p) and stop > floor:
            node = deepcopy(p)
            node.find("title").text = label(next_programme(rows, stop))
            result.append(node)
        else:
            result.append(deepcopy(p))
        cursor = stop
    return result

def apply(source, destination, now=None):
    official = ET.parse(source).getroot()
    tree = ET.parse(destination)
    root = tree.getroot()
    now = now or datetime.now(timezone.utc)
    rows = {}
    for cid in IDS:
        src = official.find(f"channel[@id='{cid}']")
        entries = official.findall(f"programme[@channel='{cid}']")
        try:
            if src is None or not entries or not any(stamp(p, "stop") > now for p in entries):
                raise ValueError("missing current/future rows")
            if src.get("schedule-status") == "fresh":
                entries = display_rows(entries, cid, now)
            # Stale cached or older-format schedules are copied without inferring new off-air gaps.
            rows[cid] = entries
        except (ValueError, KeyError) as exc:
            print(f"::warning::TVer {cid}: {exc}; retaining existing guide entries")
    if not rows:
        raise ValueError("No usable TVer official channels")
    managed = {"tver_" + cid for cid in rows}
    existing = {}
    for ch in root.findall("channel"):
        if ch.get("id") in managed:
            existing.setdefault(ch.get("id"), ch)
    for node in list(root):
        if node.tag == "channel" and node.get("id") in managed:
            root.remove(node)
        elif node.tag == "programme" and node.get("channel") in managed:
            root.remove(node)
    for cid, entries in rows.items():
        target = "tver_" + cid
        ch = existing.get(target)
        if ch is None:
            ch = deepcopy(official.find(f"channel[@id='{cid}']"))
            ch.set("id", target)
            ch.attrib.pop("schedule-status", None)
        root.insert(0, ch)
        for p in entries:
            q = deepcopy(p)
            q.set("channel", target)
            root.append(q)
        assert len(root.findall(f"channel[@id='{target}']")) == 1
        assert len(root.findall(f"programme[@channel='{target}']")) == len(entries)
    tmp = destination.with_suffix(".tver.tmp")
    ET.indent(tree, space="  ")
    tree.write(tmp, encoding="utf-8", xml_declaration=True)
    ET.parse(tmp)
    os.replace(tmp, destination)
    print("TVer official final overlay:", {cid: len(val) for cid, val in rows.items()})

if __name__ == "__main__":
    apply(Path("tver/official_schedule.xml"), Path("guides.xml"))
