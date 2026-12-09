"""Deadline regression tests for ephemeral TVer real-time programmes."""
import unittest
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

    def test_uses_official_end_not_dvr_close_and_filters_non_sports(self):
        item = {"id": "levalid123", "title": "Test"}
        detail = {"id": item["id"], "genres": [{"id": "sports"}],
                  "start_at": "2026-12-13T06:00:00Z", "end_at": "2026-12-13T08:30:00Z",
                  "close_at": "2026-12-14T00:00:00Z"}
        with patch.object(update_live, "public_json", return_value={"live_episode": detail}):
            row = update_live.sports_row(item)
            self.assertEqual(row["endAt"] - row["startAt"], 9000)
            detail["genres"] = [{"id": "news_documentary"}]
            self.assertIsNone(update_live.sports_row(item))

    def test_adds_new_sports_without_changing_news_on_partial_result(self):
        news = {"id": "le7gtytdy0", "title": "日テレNEWS24", "start_at": 10, "end_at": 99}
        item = {"id": "levalid123"}
        item2 = {"id": "levalid456"}
        fresh = {"id": item["id"], "title": "Sports", "startAt": 100, "endAt": 200}
        with patch.object(update_live, "cached_catalog", return_value={"special": [news], "schedule": [news]}), \
             patch.object(update_live, "list_specials", return_value={item["id"]: item, item2["id"]: item2}), \
             patch.object(update_live, "sports_row", side_effect=lambda row: fresh if row == item else {}["bad"]):
            data = update_live.fetch_catalog()
            self.assertEqual(data["schedule"], [news, fresh])
            self.assertEqual(data["special"], [news])
            self.assertIn(item2["id"], data["discovery_error"])


if __name__ == "__main__":
    unittest.main()
