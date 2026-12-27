import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from gch_hq_auto import (
    active_regions, candidate_key, candidates, choose, init_reference,
    initialization_only, refresh_region, get_video, REGIONS, probe_transport_video,
)

BASE = "https://variants.streaks.jp/example/channel/manifest_{}.m3u8?vt=SYNTHETIC&_HLS_skip=YES"
AUDIO = 'https://variants.streaks.jp/example/channel/audio.m3u8?vt=SYNTHETIC'


def wrapper(video):
    return ('#EXTM3U\n#EXT-X-VERSION:3\n'
            f'#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="audio",URI="{AUDIO}"\n'
            '#EXT-X-STREAM-INF:BANDWIDTH=5000000,CODECS="avc1.640028,mp4a.40.2",AUDIO="audio"\n'
            + video + '\n')


def box(name, payload=b''):
    return (8 + len(payload)).to_bytes(4, 'big') + name + payload


class HQTests(unittest.TestCase):
    def test_candidates_same_channel_same_query(self):
        cur = BASE.format(6)
        other = cur.replace('/channel/', '/other/')
        choices = candidates(cur, [BASE.format(5), other])
        self.assertEqual(len(choices), 6)
        self.assertEqual({candidate_key(x) for x in choices}, {candidate_key(cur)})
        self.assertNotIn(other, choices)

    def test_current_1080_no_change(self):
        current = BASE.format(6)
        self.assertEqual(choose(current,[current],lambda _: (1920,1080))[0], current)

    def test_switch_only_verified_twice(self):
        cur, alt = BASE.format(6), BASE.format(5)
        calls = []
        def probe(u):
            calls.append(u)
            return (1920,1080) if u==alt else (640,360)
        self.assertEqual(choose(cur,[cur,alt],probe)[0], alt)
        self.assertEqual(calls.count(alt),2)

    def test_unstable_or_inaccessible_preserves(self):
        cur, alt = BASE.format(6), BASE.format(5)
        seen = 0
        def probe(u):
            nonlocal seen
            if u==alt:
                seen += 1
                return (1920,1080) if seen==1 else None
            return None
        self.assertEqual(choose(cur,[cur,alt],probe)[0], cur)

    def test_init_only_no_segment_references(self):
        body = '#EXTM3U\n#EXT-X-MAP:URI="init.mp4",BYTERANGE="128@64"\n#EXTINF:2,\nmedia.m4s\n'
        uri,span = init_reference(body, BASE.format(6))
        self.assertTrue(uri.endswith("init.mp4"))
        self.assertEqual(span,(64,191))
        init = box(b'ftyp') + box(b'moov')
        self.assertTrue(initialization_only(init))
        self.assertFalse(initialization_only(init+box(b'mdat',b'media')))
        with self.assertRaises(ValueError):
            init_reference(body.replace("init.mp4","https://untrusted.example/media"),BASE.format(6))
        with self.assertRaises(ValueError):
            init_reference(body+"#EXT-X-ENDLIST\n",BASE.format(6))

    def test_transport_video_metadata_only(self):
        playlist = "#EXTM3U\n#EXTINF:2,\nmedia.ts\n"
        result = SimpleNamespace(returncode=0, stdout='{"streams":[{"codec_type":"video","codec_name":"h264","width":1920,"height":1080}]}')
        with patch("gch_hq_auto.subprocess.run", return_value=result) as run:
            self.assertEqual(probe_transport_video(BASE.format(6),playlist),(1920,1080))
            args=run.call_args.args[0]
            self.assertEqual(args[args.index("-select_streams")+1],"v:0")
            self.assertNotIn("ffmpeg",args)
            self.assertIsNone(probe_transport_video(BASE.format(6),playlist+"#EXT-X-KEY:METHOD=AES-128\n"))
            self.assertIsNone(probe_transport_video(BASE.format(6),playlist.replace("media.ts","https://untrusted.example/media.ts")))
            self.assertEqual(run.call_count,1)

    def test_race_day_gate(self):
        now = datetime(2026,12,27,10,30,tzinfo=ZoneInfo("Asia/Tokyo"))
        status={"jra_race_day":True, "generated_at":"2026-12-27T09:00:00+09:00",
                "active_ids":["jra.east"],"regional_end_at":{"jra.east":"2026-12-27T17:00:00+09:00"}}
        self.assertEqual(active_regions(status,now),["EAST"])
        status["generated_at"]="2026-12-26T09:00:00+09:00"
        self.assertEqual(active_regions(status,now),[])

    def test_only_target_master_video_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            _,hq,lq,test=REGIONS["EAST"]
            orig=wrapper(BASE.format(6)); low=wrapper(BASE.format(5))
            for name,content in ((hq,orig),(lq,low),(test,orig),("gchmain_master.m3u8","main"),("freewifi","keep")):
                (root/name).write_text(content)
            result=refresh_region("EAST",root,lambda u: (1920,1080) if u==BASE.format(5) else (640,360))
            self.assertEqual(result["action"],"updated")
            self.assertEqual((root/hq).read_text(),orig.replace(BASE.format(6),BASE.format(5)))
            self.assertEqual((root/lq).read_text(),low)
            self.assertEqual((root/test).read_text(),orig)
            self.assertEqual((root/"gchmain_master.m3u8").read_text(),"main")
            self.assertEqual((root/"freewifi").read_text(),"keep")


if __name__ == "__main__":
    unittest.main()

