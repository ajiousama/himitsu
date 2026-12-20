"""Deadline regression tests for ephemeral TVer real-time programmes."""
import unittest
import tempfile
from pathlib import Path
from tver import update_live
from unittest.mock import patch
from tver.update_live import is_on_air, is_not_finished, normalize


class TVerExpiryTests(unittest.TestCase):
    def test_finished_programme_removed_at_exact_end(self):
        row = {"start_at": 100, "end_at": 200}
        self.assertTrue(is_on_air(row, 199))
        self.assertFalse(is_on_air(row, 200))
        self.assertFalse(is_not_finished(row, 200))

    def test_upcoming_not_published_but_stays_on_schedule(self):
        row = {"start_at": 300, "end_at": 400}
        self.assertFalse(is_on_air(row, 200))
        self.assertTrue(is_not_finished(row, 200))

    def test_always_on_feed_without_end_is_preserved(self):
        self.assertTrue(is_on_air({"start_at": 1, "end_at": None}, 500))

    def test_live_catalog_uses_current_playback_resolver(self):
        rows = normalize([{"id": "le123abc", "title": "TVer test", "startAt": 100, "endAt": 200}])
        self.assertEqual(rows[0]["url"], "https://himitsu-six.vercel.app/api/tver-special?special=le123abc")

    def test_live_catalog_accepts_prior_cached_entries(self):
        rows = normalize([{"id": "le123abc", "title": "TVer test", "start_at": 100, "end_at": 200}])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["end_at"], 200)
        self.assertFalse(is_on_air(rows[0], 200))


class TVerPublicCatalogTests(unittest.TestCase):
    def test_lists_only_special_live_and_reads_next_page(self):
        with patch.object(update_live, "public_json", side_effect=[
            {"floor": {"cursor": "page2", "sections": [{"items": [
                {"id": "levalid123", "item_type": "special_live"},
                {"id": "lesimul123", "item_type": "realtime_episode"},
            ]}]}},
            {"floor": {"sections": [{"items": [
                {"id": "levalid456", "item_type": "special_live"},
            ]}]}},
        ]) as get:
            self.assertEqual(set(update_live.list_specials("scheduled")), {"levalid123", "levalid456"})
            self.assertEqual(get.call_args.args[1], {"type": "scheduled", "cursor": "page2"})

    def test_uses_official_end_not_dvr_close_for_all_genres(self):
        item = {"id": "levalid123", "title": "Test"}
        detail = {"id": item["id"], "genres": [{"id": "sports"}],
                  "start_at": "2026-12-13T06:00:00Z", "end_at": "2026-12-13T08:30:00Z",
                  "close_at": "2026-12-14T00:00:00Z"}
        with patch.object(update_live, "public_json", return_value={"live_episode": detail}):
            row = update_live.special_row(item)
            self.assertEqual(row["endAt"] - row["startAt"], 9000)
            for genre in ("variety", "news_documentary", "music"):
                detail["genres"] = [{"id": genre}]
                self.assertEqual(update_live.special_row(item), {**row, "genre_ids": [genre]})
            detail["genres"] = []
            self.assertEqual(update_live.special_row(item), {**row, "genre_ids": []})
            detail["end_at"] = "2026-12-13T06:00:00Z"
            with self.assertRaises(ValueError):
                update_live.special_row(item)

    def test_adds_new_special_without_changing_news_on_partial_result(self):
        news = {"id": "le7gtytdy0", "title": "日テレNEWS24", "start_at": 10, "end_at": 99}
        item = {"id": "levalid123"}
        item2 = {"id": "levalid456"}
        fresh = {"id": item["id"], "title": "M-1グランプリ2026 決勝戦", "startAt": 100, "endAt": 200}
        with patch.object(update_live, "cached_catalog", return_value={"special": [news], "schedule": [news]}), \
             patch.object(update_live, "list_specials", return_value={item["id"]: item, item2["id"]: item2}), \
             patch.object(update_live, "special_row", side_effect=lambda row: fresh if row == item else {}["bad"]):
            data = update_live.fetch_catalog()
            self.assertEqual(data["schedule"], [news, fresh])
            self.assertEqual(data["special"], [news])
            self.assertIn(item2["id"], data["discovery_error"])

    def test_m1_variety_live_and_upcoming_are_separated_by_official_windows(self):
        m1 = {"id": "letestm1abc", "title": "M-1グランプリ2026 決勝戦", "startAt": 100, "endAt": 200}
        later = {"id": "letestm1xyz", "title": "M-1打ち上げ", "startAt": 200, "endAt": 300}
        live, upcoming = normalize([m1, later])
        self.assertTrue(is_on_air(live, 150))
        self.assertFalse(is_on_air(upcoming, 150))
        self.assertTrue(is_not_finished(upcoming, 150))
        self.assertFalse(is_on_air(live, 200))
        self.assertTrue(is_on_air(upcoming, 200))

    def test_cached_catalog_preserves_series_title_and_broadcaster(self):
        row = normalize([{"id": "levalid123", "title": "決勝", "series_title": "全国高校サッカー", "broadcaster": "ntvsp"}])[0]
        self.assertEqual(row["series_title"], "全国高校サッカー")
        self.assertEqual(row["broadcaster"], "ntvsp")
        self.assertEqual(row["logo"], update_live.LOGOS["sports"])


    def test_non_sports_specials_use_terrestrial_group_and_cache_round_trip(self):
        for genre in ("variety", "music", "news_documentary"):
            row = normalize([{"id": "levalid123", "title": "特別番組", "genre_ids": [genre]}])[0]
            self.assertEqual(row["group_title"], "地上波 TVer")
            self.assertEqual(normalize([row])[0]["group_title"], "地上波 TVer")

    def test_sports_unknown_and_continuous_news_stay_in_realtime_group(self):
        for genres in (["sports"], ["sports", "variety"], []):
            row = normalize([{"id": "levalid123", "title": "ライブ", "genre_ids": genres}])[0]
            self.assertEqual(row["group_title"], "TVerﾘｱﾙﾀｲﾑ")
        for title in ("日テレNEWS24", "TBS NEWS DIG"):
            row = normalize([{"id": "levalid123", "title": title, "genre_ids": ["news_documentary"]}])[0]
            self.assertEqual(row["group_title"], "TVerﾘｱﾙﾀｲﾑ")

    def test_generated_m3u_routes_live_variety_only_and_preserves_expiry(self):
        rows = [
            {"id": "levariety1", "title": "M-1グランプリ", "genre_ids": ["variety"], "startAt": 100, "endAt": 200},
            {"id": "lesports12", "title": "スポーツ", "genre_ids": ["sports"], "startAt": 100, "endAt": 200},
            {"id": "lefuture12", "title": "打ち上げ", "genre_ids": ["variety"], "startAt": 200, "endAt": 300},
            {"id": "leexpired1", "title": "終了済み", "genre_ids": ["variety"], "startAt": 50, "endAt": 150},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "playlist.m3u"
            status = Path(tmp) / "live_status.json"
            with patch.object(update_live, "OUT", out), patch.object(update_live, "STATUS", status), \
                 patch.object(update_live, "fetch_catalog", return_value={"special": [], "schedule": rows}), \
                 patch.object(update_live.time, "time", return_value=150):
                update_live.build()
            tags = [line for line in out.read_text(encoding="utf-8").splitlines() if line.startswith("#EXTINF:")]
            self.assertEqual(len(tags), 2)
            self.assertTrue(any('group-title="地上波 TVer",M-1グランプリ' in tag for tag in tags))
            self.assertTrue(any('group-title="TVerﾘｱﾙﾀｲﾑ",スポーツ' in tag for tag in tags))


if __name__ == "__main__":
    unittest.main()
