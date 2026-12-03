import json
import unittest
import xml.etree.ElementTree as ET
from unittest.mock import Mock, patch

from ganble import overlay_active_keirin_epg as epg


class OverlayTests(unittest.TestCase):
    def test_full_day_venue_list_keeps_finished_tachikawa(self):
        status = Mock()
        status.read_text.return_value = json.dumps({
            "date": "20261203",
            "categories": {
                "keirin": {
                    "verified": True,
                    "unknown": [],
                    "active": ["keirin.tachikawa", "keirin.yokkaichi"],
                },
            },
        })
        self.assertEqual(
            epg.read_status("20261203", status),
            ["keirin.tachikawa", "keirin.yokkaichi"],
        )

    def test_stale_unverified_and_unmapped_status_is_rejected(self):
        status = Mock()
        for data in (
            {"date": "20261202", "public_sports": {"競輪": ["立川"]}},
            {"date": "20261203", "public_sports": {"競輪": ["未登録"]}},
            {"date": "20261203", "categories": {"keirin": {
                "verified": False, "active": [],
            }}},
        ):
            status.read_text.return_value = json.dumps(data)
            with self.assertRaises(RuntimeError):
                epg.read_status("20261203", status)

    def test_only_same_day_real_numbered_rows_are_candidates(self):
        root = ET.Element("tv")
        channel = ET.SubElement(root, "channel", id="keirin.tachikawa")
        for date, title in (
            ("20261203", "🌅 【１Ｒ】 08:50発走"),
            ("20261203", "🌅 【２Ｒ】 09:10発走"),
            ("20261204", "☀️ 【１Ｒ】 11:05発走"),
        ):
            programme = ET.SubElement(root, "programme", channel=channel.get("id"), start=date)
            ET.SubElement(programme, "title").text = title
        source = Mock()
        source.stat.return_value.st_size = 100
        with patch.object(epg.ET, "parse", return_value=ET.ElementTree(root)):
            rows = epg.source_rows(source, "20261203", [channel.get("id")])
            self.assertEqual(len(rows[channel.get("id")][1]), 2)
            root[2].find("title").text = "🌅 【３Ｒ】 09:10発走"
            self.assertEqual(epg.source_rows(source, "20261203", [channel.get("id")]), {})
            root[2].find("title").text = "開催予定（仮時間）"
            self.assertEqual(epg.source_rows(source, "20261203", [channel.get("id")]), {})


if __name__ == "__main__":
    unittest.main()
