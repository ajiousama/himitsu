from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

from rakuten.rakuten_epg_backup import (
    GUIDES,
    RAKUTEN_CHANNELS,
    current_real_programmes,
    parse_xmltv_time,
    JST,
    fetch_karenda_root,
    replace_with_external,
    fetch_official,
    previous_guides_root,
    replace_with_official,
    update_report,
)

# Keep the authoritative Rakuten pass aligned with every Rch entry currently
# published in freewifi. Mutating the imported mapping also updates the mapping
# used internally by rakuten_epg_backup.fetch_official()/parse_official_html().
RAKUTEN_CHANNELS.update({
    "rch_35": "パチンコ・パチスロ",
    "rch_37": "エンタメ～テレDEEP",
    "rch_86": "ワンニャンチャンネル",
    "rch_113": "ぷれいば！ ～ゲーム専門チャンネル～",
    "rch_46": "釣り",
})


def main() -> int:
    if not GUIDES.exists():
        print("RAKUTEN FIX: guides.xml missing; skipped")
        return 0

    root = ET.parse(GUIDES).getroot()
    official, errors = fetch_official()
    previous = previous_guides_root()
    karenda = None
    karenda_checked = False
    applied: dict[str, tuple[str, int]] = {}

    # Merge real intervals in source priority order, not by programme count.
    # A partial successful response must never erase later valid programmes.
    now = datetime.now(JST)
    for cid in RAKUTEN_CHANNELS:
        existing = current_real_programmes(root, cid)
        rows = official.get(cid) or []
        selected = []
        def add(start, stop, title, source):
            if not start or not stop or stop <= start or not title:
                return
            if stop <= now - timedelta(hours=2) or start >= now + timedelta(days=3):
                return
            if any(start < b and stop > a for a, b, _, _ in selected):
                return
            selected.append((start, stop, title, source))
        def add_xml(programmes, source):
            for p in programmes:
                add(parse_xmltv_time(p.get("start")), parse_xmltv_time(p.get("stop")),
                    p.findtext("title"), source)
        for start, stop, title in sorted(rows):
            add(start, stop, title, "rakuten-official")
        add_xml(existing, "existing-real")
        # Retry Karenda if the current slot or next day is still missing.
        covers_now = any(a <= now < b for a, b, _, _ in selected)
        covers_next = any(b >= now + timedelta(hours=24) for _, b, _, _ in selected)
        if not (covers_now and covers_next):
            if not karenda_checked:
                karenda, error = fetch_karenda_root()
                karenda_checked = True
                if error:
                    errors.append(error)
            if karenda is not None:
                scratch = ET.Element("tv")
                if replace_with_external(scratch, karenda, cid):
                    add_xml(current_real_programmes(scratch, cid), "karenda-jp")
            if previous is not None:
                add_xml(current_real_programmes(previous, cid), "previous-good-cache")
        if not selected:
            errors.append(f"{cid}: no real programme data from available sources")
            continue
        # Avoid removing rich existing metadata unless a new source adds data.
        if all(source == "existing-real" for _, _, _, source in selected):
            continue
        selected.sort(key=lambda row: row[0])
        count = replace_with_official(root, cid, [(a, b, t) for a, b, t, _ in selected])
        sources = "+".join(sorted({source for _, _, _, source in selected}))
        applied[cid] = (sources, count)
        if not any(a <= now < b for a, b, _, _ in selected):
            errors.append(f"{cid}: no real programme covers current time")

    ET.ElementTree(root).write(GUIDES, encoding="utf-8", xml_declaration=True)
    update_report(applied, errors)

    remaining = [cid for cid in RAKUTEN_CHANNELS if not current_real_programmes(root, cid)]
    print(f"RAKUTEN FIX: applied={applied} remaining={remaining}")
    if errors:
        print("RAKUTEN FIX: official diagnostics:")
        for line in errors[-5:]:
            print("  " + line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
