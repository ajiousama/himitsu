"""Safeguards for a zero-second KICK archive's HLS duration recovery."""
import io
import unittest
from unittest.mock import patch

from kick_replay import (
    extract_candidates,
    get_vod_page_hls,
    hls_completed_vod_duration,
    normalize_vod,
)


class HlsDurationTests(unittest.TestCase):
    MASTER="https://media.example.invalid/vods/master.m3u8"
    VARIANT="https://media.example.invalid/vods/low/index.m3u8"
    HLS_MASTER=(
        "#EXTM3U\n"
        "#EXT-X-STREAM-INF:BANDWIDTH=400000\nlow/index.m3u8\n"
        "#EXT-X-STREAM-INF:BANDWIDTH=1000000\nhigh/index.m3u8\n"
    )
    MEDIA="#EXTM3U\n#EXT-X-TARGETDURATION:6\n"+(
        "#EXTINF:6.0,\nsegment.ts\n"*11)+"#EXT-X-ENDLIST\n"

    def request(self, payloads):
        def fake(req, timeout=0):
            target=req.full_url
            if target not in payloads:
                raise AssertionError("Unexpected HLS URL: "+target)
            return io.BytesIO(payloads[target].encode("utf-8"))
        return fake

    def test_complete_lowest_bitrate_hls_gives_exact_duration(self):
        with patch("kick_replay.urllib.request.urlopen",side_effect=self.request({
            self.MASTER:self.HLS_MASTER,self.VARIANT:self.MEDIA
        })):
            self.assertEqual(hls_completed_vod_duration(self.MASTER),66)

    def test_live_playlist_is_not_published_as_archived_recording(self):
        unfinished=self.MEDIA.replace("#EXT-X-ENDLIST\n","")
        with patch("kick_replay.urllib.request.urlopen",side_effect=self.request({
            self.MASTER:self.HLS_MASTER,self.VARIANT:unfinished
        })):
            self.assertIsNone(hls_completed_vod_duration(self.MASTER))

    def test_partial_or_invalid_media_length_rejected(self):
        broken=self.MEDIA.replace("#EXTINF:6.0,","#EXTINF:0.0,",1)
        with patch("kick_replay.urllib.request.urlopen",side_effect=self.request({
            self.MASTER:self.HLS_MASTER,self.VARIANT:broken
        })):
            self.assertIsNone(hls_completed_vod_duration(self.MASTER))

    def test_channel_candidate_keeps_parent_duration_and_live_state(self):
        parent = {
            "session_title": "Nogizaka stream",
            "duration": 4_772_000,
            "is_live": False,
            "video": {"uuid": "01a28230-7700-7cd6-ad25-743e0a6f5ead"},
        }
        candidates = extract_candidates([parent])
        self.assertEqual(len(candidates), 1)
        self.assertIs(candidates[0]["raw"], parent)

    def test_official_vod_page_og_video_resolves_hls(self):
        html = (
            '<html><head><meta property="og:video" content="'
            + self.MASTER
            + '"></head></html>'
        )
        with patch(
            "kick_replay.urllib.request.urlopen",
            return_value=io.BytesIO(html.encode("utf-8")),
        ):
            actual = get_vod_page_hls(
                "01a28230-7700-7cd6-ad25-743e0a6f5ead",
                {"slug": "nogi20110821"},
            )
        self.assertEqual(actual, self.MASTER)

    def test_current_parent_metadata_and_page_hls_become_publishable(self):
        listed = {
            "session_title": "Nogizaka stream",
            "duration": 4_772_000,
            "is_live": False,
            "start_time": "2026-12-17T04:09:00+00:00",
            "source": "",
            "video": {"uuid": "01a28230-7700-7cd6-ad25-743e0a6f5ead"},
        }
        with patch("kick_replay.get_vod_page_hls", return_value=self.MASTER), \
             patch("kick_replay.hls_alive", return_value=True):
            result = normalize_vod(
                "01a28230-7700-7cd6-ad25-743e0a6f5ead",
                listed,
                {"tvg_id": "kick.nogizaka", "slug": "nogi20110821"},
            )
        self.assertEqual(result["duration_seconds"], 4772)
        self.assertEqual(result["source_url"], self.MASTER)
        self.assertTrue(result["ready_for_publish"])

    def test_zero_metadata_of_completed_gccx_becomes_publishable(self):
        detail={"title":"ゲームセンターCX","duration":0,
                "created_at":"2026-11-15T10:40:00+09:00",
                "source":self.MASTER,"is_live":False}
        channel={"tvg_id":"kick.gccx2","name":"GCCX"}
        with patch("kick_replay.get_json",return_value=detail), \
             patch("kick_replay.hls_alive",return_value=True), \
             patch("kick_replay.hls_completed_vod_duration",return_value=172798) as get:
            result=normalize_vod("abcd1234-00",detail,channel)
        self.assertEqual(result["duration_seconds"],172798)
        self.assertTrue(result["ready_for_publish"])
        get.assert_called_once_with(self.MASTER)

    def test_stale_api_live_flag_cleared_only_when_hls_has_endlist(self):
        detail={"title":"Game Center CX","duration":0,
                "created_at":"2026-11-15T10:40:00+09:00",
                "source":self.MASTER,"is_live":True}
        with patch("kick_replay.get_json",return_value=detail), \
             patch("kick_replay.hls_alive",return_value=True), \
             patch("kick_replay.hls_completed_vod_duration",return_value=172798) as get:
            result=normalize_vod("abcd1234-00",detail,{"tvg_id":"kick.gccx2"})
            self.assertTrue(result["ready_for_publish"])
            self.assertFalse(result["is_live"])
            get.assert_called_once_with(self.MASTER)

    def test_live_or_generic_channels_are_not_misidentified_as_archived(self):
        detail={"title":"Game Center CX","duration":0,
                "created_at":"2026-11-15T10:40:00+09:00",
                "source":self.MASTER,"is_live":True}
        with patch("kick_replay.get_json",return_value=detail), \
             patch("kick_replay.hls_alive",return_value=True), \
             patch("kick_replay.hls_completed_vod_duration",return_value=None) as get:
            result=normalize_vod("abcd1234-00",detail,{"tvg_id":"kick.gccx2"})
            self.assertFalse(result["ready_for_publish"])
            self.assertTrue(result["is_live"])
            get.assert_called_once_with(self.MASTER)
        detail["is_live"]=False
        with patch("kick_replay.get_json",return_value=detail), \
             patch("kick_replay.hls_alive",return_value=True), \
             patch("kick_replay.hls_completed_vod_duration") as get:
            result=normalize_vod("abcd1234-00",detail,{"tvg_id":"kick.kodoku"})
            self.assertFalse(result["ready_for_publish"])
            get.assert_not_called()


if __name__=="__main__":
    unittest.main()
