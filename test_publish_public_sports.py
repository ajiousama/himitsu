import unittest
from datetime import date, datetime
from unittest.mock import patch
import xml.etree.ElementTree as ET
from publish_public_sports import merge_fresh, prepare, project, validate_visible, groups, race_keys, label_public_guide
from normalize_race_epg_switch import normalize_root, validate_root
from sports_race_time import JST

DAY=date(2026,11,26)
def channel(root,cid):
    c=ET.SubElement(root,"channel",id=cid)
    ET.SubElement(c,"display-name").text=cid
def row(root,cid,day,start,stop,title,desc=""):
    p=ET.SubElement(root,"programme",channel=cid,start=day+start+"00 +0900",stop=day+stop+"00 +0900")
    ET.SubElement(p,"title").text=title
    ET.SubElement(p,"desc").text=desc
    return p

class PublicationTest(unittest.TestCase):
    def test_same_day_retention_and_no_yesterday(self):
        old=ET.Element("tv"); fresh=ET.Element("tv")
        for cid in ("keirin.test","keirin.yesterday","keirin.cancel"):
            channel(old,cid)
        row(old,"keirin.test","20261126","0800","1043","【１Ｒ】10:40発走")
        row(old,"keirin.test","20261126","1043","1113","【２Ｒ】11:10発走")
        row(old,"keirin.yesterday","20261125","0800","1043","【１Ｒ】10:40発走")
        row(old,"keirin.cancel","20261126","0800","1043","【１Ｒ】10:40発走")
        channel(fresh,"keirin.cancel")
        row(fresh,"keirin.cancel","20261126","0000","2359","本日中止")
        result=merge_fresh(old,fresh,DAY)
        g=groups(result,DAY)
        self.assertEqual(len(race_keys(g["keirin.test"])),2)
        self.assertNotIn("keirin.yesterday",g)
        self.assertFalse(race_keys(g["keirin.cancel"]))
    def test_boat_scope_preserves_other_sports_and_rejects_missing_boat(self):
        local=ET.Element("tv"); guide=ET.Element("tv")
        channel(local,"boat.test")
        row(local,"boat.test","20261126","0800","1043","【１Ｒ】10:40発走")
        other=row(guide,"keirin.stale","20261126","0900","1700","別競技")
        class Clock(datetime):
            @classmethod
            def now(cls,tz=None):
                return cls(2026,11,26,5,tzinfo=JST)
        with patch("publish_public_sports.datetime",Clock):
            project(local,guide,("boat.",))
        self.assertIn(other,list(guide))
        playlist='\n'.join(f'#EXTINF:-1 tvg-id="{cid}" group-title="今日の開催場",test' for cid in ("boat.test","keirin.stale"))
        validate_visible(local,guide,playlist,DAY,("boat.",))
        with self.assertRaisesRegex(RuntimeError,"keirin.stale"):
            validate_visible(local,guide,playlist,DAY)
        with self.assertRaisesRegex(RuntimeError,"boat.missing"):
            validate_visible(local,guide,playlist.replace("boat.test","boat.missing"),DAY,("boat.",))
    def test_projection_waiting_and_tv_preservation(self):
        local=ET.Element("tv"); guide=ET.Element("tv")
        for cid in ("keirin.test","chihou.test","auto.pending"):
            channel(local,cid)
        row(local,"keirin.test","20261126","0800","1043","【１Ｒ】10:40発走")
        row(local,"chihou.test","20261126","0800","1043","【１Ｒ】10:40発走")
        row(local,"auto.pending","20261126","0900","1700","開催予定","公式出走表")
        tv=row(guide,"tv.test","20261126","0900","1700","TV番組")
        row(guide,"keirin.old","20261126","0900","1700","古い開催場")
        prepare(local,DAY)
        class Clock(datetime):
            @classmethod
            def now(cls,tz=None):
                return cls(2026,11,26,5,tzinfo=JST)
        with patch("publish_public_sports.datetime",Clock):
            project(local,guide)
        self.assertIn(tv,list(guide))
        self.assertNotIn("keirin.old",groups(guide,DAY))
        playlist='\n'.join(f'#EXTINF:-1 tvg-id="{cid}" group-title="今日の開催場",test' for cid in ("keirin.test","chihou.test","auto.pending"))
        validate_visible(local,guide,playlist,DAY)
        pending=groups(local,DAY)["auto.pending"][0]
        self.assertIn("発走時刻取得待ち",pending.findtext("title"))
        self.assertEqual(pending.get("start"),"20261126000000 +0900")


class MeetingIconTest(unittest.TestCase):
    def test_all_sports_idempotent_and_no_schedule_changes(self):
        root = ET.Element("tv")
        for cid, mode, icon in (
            ("boat.test", "モーニング", "🌅"),
            ("auto.test", "デイ", "☀️"),
            ("chihou.test", "ナイター", "🌙"),
            ("keirin.test", "ミッドナイト", "⭐️"),
            ("chihou.twilight", "薄暮", "🌆"),
            ("auto.overnight", "オーバーミッドナイト", "⭐️"),
            ("jra.east.hq", "", "☀️"),
            ("jra.gch.hq", "", ""),
        ):
            timing = "締切" if cid.startswith("boat.") else "発走"
            guide = ET.SubElement(root, "programme", channel=cid,
                                  start="20261126000000 +0900", stop="20261126101000 +0900")
            ET.SubElement(guide, "title").text = (f"本日テスト開催　1R10:40{timing}" +
                                                  ("　" + mode if mode else ""))
            race = ET.SubElement(root, "programme", channel=cid,
                                 start="20261126101000 +0900", stop="20261126104300 +0900")
            ET.SubElement(race, "title").text = f"【１Ｒ】 10:40{timing}"
            finish = ET.SubElement(root, "programme", channel=cid,
                                   start="20261126104300 +0900", stop="20261127000000 +0900")
            ET.SubElement(finish, "title").text = "本日の開催は終了しました"
            for p in (guide, race, finish):
                p.set("test-icon", icon)
        attrs = [p.attrib.copy() for p in root]
        label_public_guide(root, DAY)
        for p in root:
            icon = p.get("test-icon")
            name = p.findtext("title")
            if icon:
                self.assertTrue(name.startswith(icon + " "), name)
                self.assertFalse(name.endswith(("デイ", "ナイター", "ミッドナイト",
                                                "モーニング", "薄暮")), name)
            else:
                self.assertIn(name, ("本日テスト開催　1R10:40発走", "【１Ｒ】 10:40発走",
                                     "本日の開催は終了しました"))
        snapshot = ET.tostring(root)
        label_public_guide(root, DAY)
        self.assertEqual(ET.tostring(root), snapshot)
        self.assertEqual([p.attrib for p in root], attrs)
        self.assertEqual(normalize_root(root)[0], 0)
        validate_root(root, "emoji titles")

class SourcePartitionTest(unittest.TestCase):
    def test_canonical_tv_migration_preserves_all_routes(self):
        from scripts.check_tv_source_partition import check_protected_tv_routes, PROTECTED_TV_GROUPS
        rows = []
        for group, count in PROTECTED_TV_GROUPS.items():
            for index in range(count):
                cid = f"channel-{len(rows)}"
                rows.append((cid, f'#EXTINF:-1 tvg-id="{cid}" group-title="{group}",TV',
                             f"https://example.invalid:8000/{cid}"))
        check_protected_tv_routes(rows, list(reversed(rows)))
        with self.assertRaisesRegex(SystemExit, "missing or duplicate"):
            check_protected_tv_routes(rows[:-1], rows)
        altered = list(rows)
        cid, tag, _ = altered[0]
        altered[0] = (cid, tag, "https://example.invalid/changed")
        with self.assertRaisesRegex(SystemExit, "differ from canonical"):
            check_protected_tv_routes(altered, rows)
        altered[0] = (cid, tag, rows[1][2])
        with self.assertRaisesRegex(SystemExit, "missing or duplicate"):
            check_protected_tv_routes(altered, rows)

class KeirinAlternateTest(unittest.TestCase):
    def test_dated_program_only_and_cutoff_never_used_as_start(self):
        from epg import keirin_alternate as a
        day=date(2026,12,27)
        cols=''.join(f'<th>{n}R</th>' for n in range(1,8))
        clocks=''.join(f'<td><dt>締切時間</dt><dd>20:{n:02d}</dd><dt>発走時間</dt><dd>21:{n:02d}</dd></td>' for n in range(1,8))
        source=f'<h4 class="program_table_header">初日（2026年12月27日）</h4><table>{cols}{clocks}</table>'
        card=a.parse_programme(source,day)
        self.assertEqual(len(card['races']),7)
        self.assertEqual(card['races'][0]['time'],'21:01')
        self.assertIsNone(a.parse_programme(source,date(2026,12,28)))
        self.assertIsNone(a.parse_programme(source.replace('発走時間','締切時間'),day))
        self.assertIsNone(a.parse_programme(source.replace('</table>','中止</table>'),day))
        self.assertIsNone(a.parse_programme(source.replace('<th>7R</th>',''),day))

    def test_alternate_activates_on_primary_failure_only(self):
        from unittest.mock import patch
        import public_sports_epg_local as b
        races=[{'race':n,'time':f'21:{n:02d}','name':'競走'} for n in range(1,8)]
        card={'grade':'F2','races':races}
        with patch('epg.keirin_alternate.fetch_cards',return_value={'松戸':card}) as fetch:
            schedule,out=b.with_keirin_alternate(date(2026,12,27),{}, {})
            self.assertEqual(len(out['松戸']),7)
            self.assertEqual(schedule['松戸']['mode'],'midnight')
            self.assertTrue(out['松戸'][0]['source'].startswith('K-Dreams'))
            fetch.assert_called_once()
        with patch('epg.keirin_alternate.fetch_cards') as fetch:
            schedule,out=b.with_keirin_alternate(date(2026,12,27),{'松戸':{}},{'松戸':races})
            self.assertEqual(out['松戸'],races)
            fetch.assert_not_called()


    def test_dated_racecard_fallback_validates_all_headers(self):
        from epg import keirin_alternate as a
        day=date(2026,12,29)
        index='<h2 class="raceinfo_contents-title">2026年12月29日 開催一覧</h2>' \
            'https://keirin.kdreams.jp/iwakitaira/racecard/13202612280100/ ' \
            'https://keirin.kdreams.jp/iwakitaira/racecard/13202612280200/'
        links=a.racecard_links(index,day,{"いわき平":"13"})
        self.assertEqual(links,{"いわき平":"https://keirin.kdreams.jp/iwakitaira/racecard/13202612280200/"})
        self.assertEqual(a.racecard_links(index,date(2026,12,30),{"いわき平":"13"}),{})
        rows=''.join(f'<span class="num">{n}R</span><span class="name">競走</span></a>'
                     f'<div class="header"><div class="status cf"><dl><dt>発走</dt><dd>16:{n:02d}</dd>'
                     f'<dt>締切</dt><dd>15:{n:02d}</dd></dl></div>' for n in range(1,8))
        page='<h2 class="kaisai-detail_contents-header">2026年12月29日 出走表一覧</h2>'+rows
        self.assertEqual(len(a.parse_racecard(page,day)['races']),7)
        self.assertEqual(a.parse_racecard(page,day)['races'][-1]['time'],'16:07')
        self.assertIsNone(a.parse_racecard(page,date(2026,12,30)))
        self.assertIsNone(a.parse_racecard(page.replace('<dd>16:07</dd>','<dd></dd>'),day))
        self.assertIsNone(a.parse_racecard(page.replace('競走','中止',1),day))
        self.assertIsNone(a.parse_racecard(page.replace('16:07','25:07'),day))
        def fetch(url,label,timeout=8):
            return index if 'kaisai/' in url else page
        self.assertEqual(len(a.fetch_cards(day,fetch,{"いわき平":"13"})["いわき平"]["races"]),7)

if __name__=="__main__":
    unittest.main()
