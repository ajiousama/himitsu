"""FreeWiFi lists LIVE KICK and unsplit Nogizaka only; VOD5 keeps all recordings."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from kick_replay_freewifi import (
    freewifi_nogizaka_vod_block,
    kick_live_block,
    require_unchanged_kick_live,
    VOD5_START,
    VOD5_END,
)
from vod5 import sync_freewifi


def entry(tvg_id, title, url):
    return (
        f'#EXTINF:-1 group-title="KICK系VOD" tvg-id="{tvg_id}",{title}\n'
        f'{url}\n'
    )


class FreeWifiVodProjectionTests(TestCase):
    def test_selects_only_full_nogizaka_recording(self):
        vod5 = (
            "#EXTM3U\n"
            + entry("kick.gmcx.nav.abcdef.0", "GCCX part", "https://example.invalid/gccx")
            + entry("kick.nogizaka.replay.123", "Nogizaka recording", "https://example.invalid/nogizaka")
            + entry("kick.gmcx.video-intro.abc.0", "GCCX intro", "https://example.invalid/intro")
        )
        expected = (VOD5_START + "\n"
                    + entry("kick.nogizaka.replay.123", "Nogizaka recording", "https://example.invalid/nogizaka")
                    + VOD5_END + "\n")
        self.assertEqual(freewifi_nogizaka_vod_block(vod5), expected)
        self.assertEqual(freewifi_nogizaka_vod_block("#EXTM3U\n" + entry(
            "kick.gmcx.nav.abcdef.0", "GCCX", "https://example.invalid/gccx")), "")

    def test_rejects_duplicate_nogizaka(self):
        row = entry("kick.nogizaka.replay.dup", "Nogizaka", "https://example.invalid/1")
        with self.assertRaisesRegex(RuntimeError, "Duplicate Nogizaka"):
            freewifi_nogizaka_vod_block("#EXTM3U\n" + row + row)

    def test_alternative_vod5_sync_keeps_live_and_user_channels(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            freewifi = root / "freewifi"
            replay = root / "playlist.m3u"
            live = root / "live.m3u"
            specials = root / "specials.m3u"
            all_vods = (
                "#EXTM3U\n"
                + entry("kick.nogizaka.replay.123", "Nogizaka recording", "https://example.invalid/nogizaka")
                + entry("kick.gmcx.nav.abcdef.0", "GCCX part", "https://example.invalid/gccx")
            )
            replay.write_text(all_vods, encoding="utf-8")
            live_start = "# === KICK_MANAGED_START ==="
            live_end = "# === KICK_MANAGED_END ==="
            live_block = (live_start + "\n"
                          '#EXTINF:-1 group-title="その他" tvg-id="kick.gccx2",GCCX LIVE\n'
                          "https://example.invalid/gccx-live\n"
                          '#EXTINF:-1 group-title="その他" tvg-id="kick.nogizaka",Nogizaka LIVE\n'
                          "https://example.invalid/nogizaka-live\n"
                          + live_end)
            # Actual standalone LIVE file contains no managed wrapper and
            # only one live station. It is not authoritative for this block.
            live.write_text(
                '#EXTM3U\n#EXTINF:-1 group-title="その他" tvg-id="kick.nogizaka",Nogizaka LIVE\n'
                'https://example.invalid/nogizaka-live\n',
                encoding="utf-8",
            )
            specials.write_text("", encoding="utf-8")
            freewifi.write_text(
                "#EXTM3U\n" + live_block + "\n"
                + "# === VOD5_CATALOG_START ===\n"
                + entry("kick.gmcx.nav.abcdef.0", "Old GCCX part", "https://example.invalid/old")
                + "# === VOD5_CATALOG_END ===\n"
                + "# User maintained line\n",
                encoding="utf-8",
            )
            with patch.multiple(sync_freewifi, FREEWIFI=freewifi, PLAYLIST=replay,
                                LIVE=live, SPECIALS=specials):
                sync_freewifi.main()
                actual = freewifi.read_text(encoding="utf-8")
                self.assertIn("GCCX LIVE", actual)
                self.assertIn("Nogizaka LIVE", actual)
                self.assertEqual(actual.count("GCCX LIVE"), 1)
                self.assertEqual(actual.count("Nogizaka LIVE"), 1)
                self.assertIn("Nogizaka recording", actual)
                self.assertIn("# User maintained line", actual)
                self.assertNotIn("GCCX part", actual)
                self.assertNotIn("Old GCCX", actual)
                self.assertEqual(actual.count("Nogizaka recording"), 1)
                sync_freewifi.main()
                self.assertEqual(freewifi.read_text(encoding="utf-8"), actual)

    def test_live_guard_accepts_empty_or_single_channel_but_rejects_changes(self):
        start = "# === KICK_MANAGED_START ==="
        end = "# === KICK_MANAGED_END ==="
        empty = f"{start}\n## KICK\n{end}\n"
        row = '#EXTINF:-1 tvg-id="kick.gccx2",LIVE\nhttps://example.invalid/live\n'
        live = empty.replace(end, row + end)
        for block in (empty, live):
            require_unchanged_kick_live("#EXTM3U\n" + block, block + "# unrelated\n")
        for after in (empty, live.replace("/live", "/changed"), live.replace(end, ""), live + live):
            with self.subTest(after=after), self.assertRaises(RuntimeError):
                require_unchanged_kick_live(live, after)

    def test_current_freewifi_and_vod5_are_separated(self):
        free = Path("freewifi").read_text(encoding="utf-8-sig")
        vod = Path("vod5/playlist.m3u").read_text(encoding="utf-8-sig")
        ids = []
        for line in free.splitlines():
            if line.startswith("#EXTINF:") and 'group-title="KICK系VOD"' in line:
                cid = line.split('tvg-id="', 1)[1].split('"', 1)[0]
                ids.append(cid)
        self.assertTrue(all(x.startswith("kick.nogizaka.replay.") for x in ids))
        block = kick_live_block(free)
        self.assertTrue(block, "FreeWiFi LIVE markers are required")
        for cid in ("kick.gccx2", "kick.nogizaka"):
            marker = f'tvg-id="{cid}"'
            self.assertLessEqual(free.count(marker), 1)
            self.assertEqual(free.count(marker), block.count(marker))
        self.assertEqual(free.count("group-title=\"KICK系VOD\""), len(ids))
        self.assertEqual(free.count("group-title=\"KICK系VOD\""), vod.count('tvg-id="kick.nogizaka.replay.'))
        self.assertEqual(
            freewifi_nogizaka_vod_block(vod),
            (free[free.index(VOD5_START):free.index(VOD5_END) + len(VOD5_END)] + "\n")
            if VOD5_START in free else ""
        )
