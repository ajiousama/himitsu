#!/usr/bin/env python3
from __future__ import annotations
import sys
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from normalize_race_epg_switch import normalize_boat_labels

SPORTS_EPG = "https://raw.githubusercontent.com/ajiousama/himitsu/main/ganble/epg.xml"
LOCAL_EPG = Path("guides.xml")
OUT = Path("apps/iptvm3u/iptvm3u_epg.xml")


def load_xml_bytes(src):
    if isinstance(src, Path):
        return src.read_bytes()
    req = urllib.request.Request(src, headers={"User-Agent": "IPTVM3U-EPG/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def key_programme(el):
    return (
        el.get("channel", ""),
        el.get("start", ""),
        el.get("stop", ""),
        next((c.text or "" for c in el if c.tag == "title"), ""),
    )


def main():
    roots = [ET.fromstring(load_xml_bytes(LOCAL_EPG)), ET.fromstring(load_xml_bytes(SPORTS_EPG))]
    # The mirrors refresh independently: translate legacy BOAT titles before deduplication.
    for root in roots:
        normalize_boat_labels(root)
    out_root = ET.Element("tv", {"generator-info-name": "IPTVM3U merged EPG"})

    seen_channels = set()
    seen_programmes = set()

    for root in roots:
        for ch in root.findall("channel"):
            cid = ch.get("id", "")
            if not cid or cid in seen_channels:
                continue
            seen_channels.add(cid)
            out_root.append(ch)

    # guides.xml is the canonical source for all JRA Web3/4/5 programmes.
    # Legacy sports EPG uses independent race assignment and can publish
    # overlapping, contradictory titles for the same channel and time.
    canonical_jra_ids = {
        p.get("channel")
        for p in roots[0].findall("programme")
        if (p.get("channel") or "").startswith("jra.")
    }
    for source_index, root in enumerate(roots):
        for p in root.findall("programme"):
            if source_index > 0 and p.get("channel") in canonical_jra_ids:
                continue
            k = key_programme(p)
            if k in seen_programmes:
                continue
            seen_programmes.add(k)
            out_root.append(p)

    tree = ET.ElementTree(out_root)
    ET.indent(tree, space="  ")
    tree.write(OUT, encoding="utf-8", xml_declaration=True)
    print(f"wrote {OUT}: {len(seen_channels)} channels, {len(seen_programmes)} programmes")


if __name__ == "__main__":
    main()
