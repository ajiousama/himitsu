import json
import unittest
from datetime import date, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from youtube import kana_public_metadata as public, manager


def html(key, data):
    return f"<script>var {key} = {json.dumps(data)};</script>"


def watch(state, vid="ABCDEFGHIJK", channel="channel"):
    event = {
        "startTimestamp": "2026-12-03T04:30:00Z",
        "isLiveNow": state == "live",
    }
    if state == "ended":
        event["endTimestamp"] = "2026-12-03T07:00:00Z"
    return html("ytInitialPlayerResponse", {
        "videoDetails": {"videoId": vid, "channelId": channel, "title": "ライブ試験"},
        "playabilityStatus": {"status": "OK" if state != "upcoming" else "LIVE_STREAM_OFFLINE"},
        "microformat": {"playerMicroformatRenderer": {"liveBroadcastDetails": event}},
        "streamingData": {"hlsManifestUrl": "must-not-be-read"},
    })


class KanaPublicTest(unittest.TestCase):
    def test_watch_status_requires_official_channel_and_live_detail(self):
        vid = "ABCDEFGHIJK"
        for fixture, now, status in (("upcoming", 1796270000, "is_upcoming"),
                                     ("live", 1796280000, "is_live"),
                                     ("ended", 1796285000, "post_live")):
            result = public.watch_info(watch(fixture), vid, "channel", now)
            self.assertEqual(result["live_status"], status)
            self.assertNotIn("must-not-be-read", repr(result))
        self.assertIsNone(public.watch_info(watch("live", channel="other"), vid, "channel", 1796280000))

    def test_public_listing_and_horizontal_preference(self):
        vertical = "ZYXWVUTSRQP"
        doc = html("ytInitialData", {"contents": [{"videoRenderer": {"videoId": "ABCDEFGHIJK"}},
               {"lockupViewModel": {"contentId": vertical, "contentType": "LOCKUP_CONTENT_TYPE_VIDEO"}}]})
        self.assertEqual(public.listing_ids(doc), ["ABCDEFGHIJK", vertical])
        template = public.watch_info(watch("live"), "ABCDEFGHIJK", "channel", 1796280000)
        rows = [dict(template, title="縦型ライブ", id=vertical), template]
        self.assertEqual(public.select(rows, date(2026,12,3), timezone.utc)["id"], "ABCDEFGHIJK")

    def test_only_kana_watch_changes_in_freewifi(self):
        with TemporaryDirectory() as folder:
            dst = Path(folder) / "freewifi"
            out = Path(folder) / "kana.m3u"
            dst.write_bytes(b'#EXTM3U\r\n#EXTINF:-1 tvg-id="youtube.kana_tube",OLD\r\nhttps://www.youtube.com/watch?v=ABCDEFGHIJK\r\n#EXTINF:-1 tvg-id="youtube.kana_tube_iptv",KEEP\r\nhttps://example.org/test.m3u8\r\n')
            out.write_bytes(b'#EXTM3U\n#EXTINF:-1 tvg-id="youtube.kana_tube",NEW\nhttps://www.youtube.com/watch?v=ZYXWVUTSRQP\n')
            with patch.multiple(manager, FREEWIFI=dst, KANA_OUT=out):
                manager.sync_kana_watch_slot({"special": {"kana": {"id":"youtube.kana_tube"}}})
            self.assertEqual(dst.read_bytes(), b'#EXTM3U\r\n#EXTINF:-1 tvg-id="youtube.kana_tube",NEW\r\nhttps://www.youtube.com/watch?v=ZYXWVUTSRQP\r\n#EXTINF:-1 tvg-id="youtube.kana_tube_iptv",KEEP\r\nhttps://example.org/test.m3u8\r\n')


if __name__ == "__main__":
    unittest.main()
