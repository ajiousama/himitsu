from __future__ import annotations

import base64
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

import boat_auto_system as boat


def fake_stream(day: date) -> str:
    start = int(datetime(day.year, day.month, day.day, 6, 0, tzinfo=boat.JST).timestamp())
    payload = {"start": start, "exp": start + 36 * 60 * 60}
    encoded = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    return f"https://manifest.streaks.jp/test/hls/v3/manifest.m3u8?token=x.{encoded}.x"


def card(day: date, first_hour: int, first_minute: int = 0):
    first = datetime(day.year, day.month, day.day, first_hour, first_minute, tzinfo=boat.JST)
    return [
        {"race": number, "start": first + timedelta(minutes=(number - 1) * 30), "name": "テスト競走"}
        for number in range(1, 13)
    ]


class BoatAutoSystemTests(unittest.TestCase):
    def test_midnight_provider_404_is_schedule_pending(self):
        self.assertTrue(boat.schedule_not_published_error(RuntimeError("HTTPError: HTTP Error 404: Not Found")))
        self.assertFalse(boat.schedule_not_published_error(RuntimeError("HTTP Error 500: Server Error")))

    def test_only_verified_venues_publish_as_soon_as_ready(self):
        day = date(2026, 9, 8)
        cards = {"10": card(day, 8, 30), "02": card(day, 10), "24": card(day, 15)}
        ready_url = fake_stream(day)
        streams = {"boat.mikuni": {"url": ready_url, "playback_verified": True}}
        from unittest.mock import patch
        with patch.object(boat, "token_expired", return_value=False):
            prev, early_rows, _ = boat.build_venue_state(
                cards, {}, datetime(2026, 9, 8, 7, 55, tzinfo=boat.JST))
            venues, rows, phases = boat.build_venue_state(
                cards, streams, datetime(2026, 9, 8, 7, 59, tzinfo=boat.JST))
            later, later_rows, _ = boat.build_venue_state(
                cards, streams, datetime(2026, 9, 8, 14, tzinfo=boat.JST))
        self.assertEqual(early_rows, [])
        self.assertTrue(prev["boat.mikuni"]["retain_stream_cache"])
        self.assertTrue(all(not venue["visible"] for venue in prev.values()))
        self.assertTrue(venues["boat.mikuni"]["visible"])
        self.assertFalse(venues["boat.toda"]["visible"])
        self.assertFalse(venues["boat.omura"]["visible"])
        self.assertFalse(later["boat.omura"]["visible"])
        self.assertEqual([row["name"] for row in rows], ["三国"])
        self.assertEqual(rows[0]["block"][1], ready_url)
        self.assertEqual(phases["morning"]["acquired"], 1)
        self.assertNotIn("放送開始待ち", str(later_rows))

    def test_started_venue_can_stay_visible_during_recovery(self):
        day = date(2026, 9, 8)
        now = datetime(2026, 9, 8, 10, tzinfo=boat.JST)
        stream = {"url": fake_stream(day), "playback_verified": False,
                  "first_verified_at": "2026-09-08T07:55:00+09:00"}
        venues, rows, _ = boat.build_venue_state({"10": card(day, 8, 30)},
            {"boat.mikuni": stream}, now)
        self.assertTrue(venues["boat.mikuni"]["visible"])
        self.assertTrue(venues["boat.mikuni"]["waiting"])
        self.assertIn("配信復旧待ち", rows[0]["block"][0])

    def test_verified_stream_replaces_waiting_without_changing_id(self):
        from unittest.mock import patch
        day = date(2026, 9, 8)
        now = datetime(2026, 9, 8, 8, tzinfo=boat.JST)
        url = fake_stream(day)
        with patch.object(boat, "token_expired", return_value=False):
            venues, rows, phases = boat.build_venue_state(
                {"10": card(day, 8)}, {"boat.mikuni": {"url":url,"playback_verified":True}},now)
        self.assertTrue(venues["boat.mikuni"]["stream_ready"])
        self.assertFalse(venues["boat.mikuni"]["waiting"])
        self.assertIn('tvg-id="boat.mikuni"', rows[0]["block"][0])
        self.assertNotIn("待ち", rows[0]["block"][0])
        self.assertEqual(rows[0]["block"][1],url)
        self.assertEqual(phases["morning"]["acquired"],1)

    def test_yesterday_url_never_used_for_waiting_venue(self):
        day = date(2026, 9, 8)
        now = datetime(2026, 9, 8, 8, tzinfo=boat.JST)
        url = fake_stream(day - timedelta(days=1))
        venues, rows, _ = boat.build_venue_state({"10":card(day,8)},
            {"boat.mikuni":{"url":url,"playback_verified":True}},now)
        self.assertFalse(venues["boat.mikuni"]["waiting"])
        self.assertEqual(rows, [])

    def test_playlist_hides_at_final_epg_stop_with_no_grace(self):
        day = date(2026, 9, 8)
        for start_hour in (8, 11, 15):
            races = card(day, start_hour, 30)
            finish = races[-1]["start"] + timedelta(minutes=3)
            for offset in (-1, 0, 1, 2700):
                with self.subTest(start_hour=start_hour, offset=offset):
                    now = finish + timedelta(seconds=offset)
                    venues, rows, _ = boat.build_venue_state({"10": races}, {"boat.mikuni": {"url": fake_stream(day), "first_verified_at": f"{day}T07:55:00+09:00"}}, now)
                    item = venues["boat.mikuni"]
                    self.assertEqual(item["remove_at"], finish.isoformat())
                    self.assertEqual(item["visible"], offset < 0)
                    self.assertEqual(bool(rows), offset < 0)
                    self.assertEqual(item["ended"], offset >= 0)
                    self.assertFalse(item["stream_ready"])
                    if offset >= 0:
                        self.assertFalse(item["waiting"])
                        self.assertFalse(item["retain_stream_cache"])
                        self.assertEqual(item["stream_window"], "ended_hidden")

    def test_finished_venue_is_hidden_from_freewifi(self):
        day = date(2026, 9, 8)
        races = card(day, 8, 30)
        now = datetime(2026, 9, 8, 20, 0, tzinfo=boat.JST)
        url = fake_stream(day)
        venues, rows, phases = boat.build_venue_state(
            {"10": races},
            {"boat.mikuni": {"url": url, "source": "test"}},
            now,
        )
        item = venues["boat.mikuni"]
        self.assertTrue(item["ended"])
        self.assertFalse(item["visible"])
        self.assertEqual(item["stream_window"], "ended_hidden")
        self.assertEqual(len(rows), 0)
        self.assertEqual(phases["morning"]["ended"], 1)

    def test_schedule_change_keeps_existing_stream_visible(self):
        day = date(2026, 9, 21)
        races = card(day, 10, 47)
        now = datetime(2026, 9, 21, 8, 30, tzinfo=boat.JST)
        url = fake_stream(day)
        venues, rows, phases = boat.build_venue_state(
            {"02": races},
            {"boat.toda": {"url": url, "source": "test", "playback_verified": True, "first_verified_at": f"{day}T08:00:00+09:00"}},
            now,
            {"02"},
        )
        item = venues["boat.toda"]
        self.assertTrue(item["cancelled"])
        self.assertTrue(item["visible"])
        self.assertFalse(item["active"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(phases["day"]["cancelled"], 1)

    def test_schedule_change_epg_uses_generic_guidance(self):
        day = date(2026, 9, 21)
        races = card(day, 11, 14)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "epg.xml"
            count = boat.overlay_epg_file(path, {"03": races}, day, {"03"})
            root = ET.parse(path).getroot()
            programmes = [p for p in root.findall("programme") if p.get("channel") == "boat.edogawa"]
            self.assertEqual(count, 1)
            self.assertEqual(programmes[0].findtext("title"), "本日の開催予定に変更があります")
            self.assertIn("中止・順延・延期", programmes[0].findtext("desc") or "")

    def test_seed_alert_starts_only_when_venue_is_due(self):
        day = date(2026, 9, 8)
        races = card(day, 15, 0)
        early = datetime(2026, 9, 8, 10, 0, tzinfo=boat.JST)
        due = datetime(2026, 9, 8, 14, 30, tzinfo=boat.JST)
        early_item = boat.build_venue_state({"07": races}, {}, early)[0]["boat.gamagori"]
        due_item = boat.build_venue_state({"07": races}, {}, due)[0]["boat.gamagori"]
        self.assertFalse(early_item["seed_required"])
        self.assertTrue(due_item["seed_required"])

    def test_mid_card_intermission_is_not_a_seed_error(self):
        day = date(2026, 9, 21)
        races = [
            {"race": 8, "start": datetime(2026, 9, 21, 13, 38, tzinfo=boat.JST), "name": "予選"},
            {"race": 9, "start": datetime(2026, 9, 21, 13, 44, tzinfo=boat.JST), "name": "予選特賞"},
            {"race": 10, "start": datetime(2026, 9, 21, 15, 7, tzinfo=boat.JST), "name": "予選特賞"},
            {"race": 11, "start": datetime(2026, 9, 21, 15, 42, tzinfo=boat.JST), "name": "予選特選"},
            {"race": 12, "start": datetime(2026, 9, 21, 16, 20, tzinfo=boat.JST), "name": "ドリーム"},
        ]
        now = datetime(2026, 9, 21, 14, 11, tzinfo=boat.JST)
        item = boat.build_venue_state({"09": races}, {}, now)[0]["boat.tsu"]
        self.assertFalse(item["active"])
        self.assertFalse(item["seed_required"])
        self.assertEqual(item["stream_window"], "intermission")
        self.assertEqual(item["intermission"]["after_race"], 9)
        self.assertEqual(item["intermission"]["next_race"], 10)

    def test_previously_verified_stream_warns_only_inside_15_minutes_of_next_race(self):
        day = date(2026, 9, 21)
        races = [
            {"race": 11, "start": datetime(2026, 9, 21, 14, 7, tzinfo=boat.JST), "name": "記者特選"},
            {"race": 12, "start": datetime(2026, 9, 21, 14, 45, tzinfo=boat.JST), "name": "カニ坊選抜"},
        ]
        stream = {
            "url": fake_stream(day),
            "playback_verified": False,
            "first_verified_at": "2026-09-21T07:57:38+09:00",
        }
        early = datetime(2026, 9, 21, 14, 17, tzinfo=boat.JST)
        late = datetime(2026, 9, 21, 14, 31, tzinfo=boat.JST)
        early_item = boat.build_venue_state({"10": races}, {"boat.mikuni": stream}, early)[0]["boat.mikuni"]
        late_item = boat.build_venue_state({"10": races}, {"boat.mikuni": stream}, late)[0]["boat.mikuni"]
        self.assertFalse(early_item["seed_required"])
        self.assertFalse(early_item["reverify_due"])
        self.assertTrue(late_item["seed_required"])
        self.assertTrue(late_item["reverify_due"])

    def test_intermission_monitoring_resumes_30_minutes_before_next_race(self):
        races = [
            {"race": 9, "start": datetime(2026, 9, 21, 13, 44, tzinfo=boat.JST), "name": "予選特賞"},
            {"race": 10, "start": datetime(2026, 9, 21, 15, 7, tzinfo=boat.JST), "name": "予選特賞"},
            {"race": 11, "start": datetime(2026, 9, 21, 15, 42, tzinfo=boat.JST), "name": "予選特選"},
            {"race": 12, "start": datetime(2026, 9, 21, 16, 20, tzinfo=boat.JST), "name": "ドリーム"},
        ]
        now = datetime(2026, 9, 21, 14, 38, tzinfo=boat.JST)
        item = boat.build_venue_state({"09": races}, {}, now)[0]["boat.tsu"]
        self.assertTrue(item["active"])
        self.assertTrue(item["seed_required"])
        self.assertEqual(item["stream_window"], "live_or_prestart")

    def test_epg_switches_to_tomorrow_guidance_after_45_minutes(self):
        day = date(2026, 9, 8)
        races = card(day, 10, 5)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "epg.xml"
            root = ET.Element("tv")
            future = ET.SubElement(root, "programme", {
                "channel": "boat.heiwajima",
                "start": "20260909100000 +0900",
                "stop": "20260909180000 +0900",
            })
            ET.SubElement(future, "title", {"lang": "ja"}).text = "BOATRACE平和島 開催予定（仮時間）"
            ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
            boat.overlay_epg_file(path, {"04": races}, day)
            root = ET.parse(path).getroot()
            today_titles = [
                (p.findtext("title") or "")
                for p in root.findall("programme")
                if p.get("channel") == "boat.heiwajima" and (p.get("start") or "").startswith("20260908")
            ]
            self.assertIn("本日の開催は終了しました", today_titles)
            self.assertIn("翌日開催予定（仮時間）", today_titles)

    def test_epg_contains_every_race_and_exact_finished_message(self):
        day = date(2026, 9, 8)
        races = card(day, 10, 5)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "epg.xml"
            count = boat.overlay_epg_file(path, {"04": races}, day)
            root = ET.parse(path).getroot()
            programmes = [p for p in root.findall("programme") if p.get("channel") == "boat.heiwajima"]
            titles = [p.findtext("title") for p in programmes]
            self.assertEqual(count, 14)
            self.assertEqual(len(programmes), 14)
            self.assertIn("本日平和島開催　1R10:05締切　デイ", titles)
            self.assertIn("【１Ｒ】 10:05締切  🚤【BOATRACE平和島 🚤】", titles)
            self.assertEqual(titles[-1], "本日の開催は終了しました")
            self.assertEqual(programmes[0].get("start"), "20260908000000 +0900")
            self.assertEqual(programmes[0].get("stop"), "20260908093500 +0900")
            self.assertEqual(programmes[1].get("start"), "20260908093500 +0900")
            self.assertEqual(programmes[1].get("stop"), "20260908100800 +0900")


if __name__ == "__main__":
    unittest.main()
