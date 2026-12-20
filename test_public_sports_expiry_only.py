from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import finalize_today_public_sports as f


class ExpiryOnlyTests(unittest.TestCase):
    def test_expired_only_and_preserve_other_owners(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            playlist = root / 'freewifi'
            status = root / 'status.json'
            epg = root / 'epg.xml'
            entries = {
                'keirin.finished': '10:55',
                'chihou.finished': '10:55',
                'auto.running': '23:55',
                'boat.finished': '10:55',
                'special.external': '10:55',
                'special.external_backup': '10:55',
                'jra.gch.hq': '10:55',
            }
            def row(cid):
                return f'#EXTINF:-1 tvg-id="{cid}",{cid}\nhttps://example.invalid/{cid}\n'
            body = '#EXTM3U\n' + f.START + '\n## 今日の開催場\n' + ''.join(row(cid) for cid in entries) + f.END + '\n'
            playlist.write_text(body, encoding='utf-8')
            generated = '2026-11-29T11:21:00+09:00'
            status.write_text(json.dumps({'generated_at':generated,'channels':{cid:{'name':cid} for cid in entries}}),encoding='utf-8')
            progs = []
            for cid, clock in entries.items():
                h, m = clock.split(':')
                stop = '20261129235800' if h == '23' else '20261129105800'
                progs.append(f'<programme channel="{cid}" stop="{stop} +0900"><title>【7R】 {clock}発走</title></programme>')
            epg.write_text('<tv>' + ''.join(progs) + '</tv>',encoding='utf-8')
            with patch.multiple(f,FREEWIFI=playlist,STATUS_JSON=status,LOCAL_EPG=epg):
                f.expire_only(datetime.fromisoformat('2026-11-29T22:00:00+09:00'))
                result = json.loads(status.read_text(encoding='utf-8'))
                self.assertEqual(result['generated_at'],generated)
                self.assertEqual(result['end_grace_minutes'], 0)
                self.assertEqual(result['end_check_removed'],['chihou.finished','keirin.finished'])
                expected = body.replace(row('keirin.finished'),'').replace(row('chihou.finished'),'')
                self.assertEqual(playlist.read_text(encoding='utf-8'),expected)
                self.assertEqual(set(result['channels']),set(entries)-{'keirin.finished','chihou.finished'})
                f.expire_only(datetime.fromisoformat('2026-11-29T22:01:00+09:00'))
                self.assertEqual(playlist.read_text(encoding='utf-8'),expected)


    def test_previous_meeting_expires_individually_after_midnight(self):
        ids = ('keirin.gifu', 'keirin.nara', 'auto.sanyo', 'auto.after_midnight',
               'boat.keep', 'keirin.no_matching_epg')
        def row(cid):
            return f'#EXTINF:-1 tvg-id="{cid}",{cid}\nhttps://example.invalid/{cid}\n'
        def race(cid, label, stop):
            return f'<programme channel="{cid}" stop="{stop} +0900"><title>【9R】 {label}発走</title></programme>'

        midnight_races = (
            race('keirin.gifu', '23:20', '20261208232300'),
            race('keirin.nara', '23:30', '20261208233300'),
            race('auto.sanyo', '23:40', '20261208234300'),
            race('auto.after_midnight', '24:20', '20261209002300'),
            race('boat.keep', '23:20', '20261208232300'),
            race('keirin.no_matching_epg', '20:20', '20261209202300'),
        )
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            playlist, status, epg = (root / name for name in ('freewifi', 'status.json', 'epg.xml'))
            original = '#EXTM3U\n' + f.START + '\n' + ''.join(map(row, ids)) + f.END + '\n'
            playlist.write_text(original, encoding='utf-8')
            generated = '2026-12-08T17:34:00+09:00'
            status.write_text(json.dumps({'generated_at': generated, 'channels': dict.fromkeys(ids, {})}), encoding='utf-8')
            epg.write_text('<tv>' + ''.join(midnight_races) + '</tv>', encoding='utf-8')
            def check(clock, removed):
                f.expire_only(datetime.fromisoformat(f'2026-12-09T{clock}:00+09:00'))
                result = json.loads(status.read_text(encoding='utf-8'))
                self.assertEqual(result['generated_at'], generated)
                self.assertEqual(set(result['channels']), set(ids) - set(removed))
                expected = original
                for cid in removed:
                    expected = expected.replace(row(cid), '')
                self.assertEqual(playlist.read_text(encoding='utf-8'), expected)

            with patch.multiple(f, FREEWIFI=playlist, STATUS_JSON=status, LOCAL_EPG=epg):
                check('00:00', ids[:3])
                check('00:19', ids[:3])
                check('00:20', ids[:3])
                check('00:22', ids[:3])
                check('00:23', ids[:4])

            # A freshly acquired Dec 9 list must never be pruned from Dec 8 EPG.
            status.write_text(json.dumps({'generated_at': '2026-12-09T01:09:00+09:00',
                                          'channels': dict.fromkeys(ids, {})}), encoding='utf-8')
            playlist.write_text(original, encoding='utf-8')
            with patch.multiple(f, FREEWIFI=playlist, STATUS_JSON=status, LOCAL_EPG=epg):
                f.expire_only(datetime.fromisoformat('2026-12-09T01:10:00+09:00'))
            self.assertEqual(playlist.read_text(encoding='utf-8'), original)


    def test_orphaned_confirmed_ended_venue_expires_without_status_entry(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            playlist, status, epg = (root / name for name in ('freewifi', 'status.json', 'epg.xml'))
            ids = ('auto.sanyo', 'keirin.no_matching_epg', 'auto.after_midnight', 'boat.keep')
            def row(cid):
                return f'#EXTINF:-1 tvg-id="{cid}",{cid}\nhttps://example.invalid/{cid}\n'
            original = '#EXTM3U\n' + f.START + '\n' + ''.join(map(row, ids)) + f.END + '\n'
            playlist.write_text(original, encoding='utf-8')
            generated = '2026-12-19T10:10:00+09:00'
            status.write_text(json.dumps({'generated_at': generated, 'channels': {}}), encoding='utf-8')
            epg.write_text('<tv>'
                '<programme channel="auto.sanyo" stop="20261219164300 +0900"><title>【12R】 16:40発走</title></programme>'
                '<programme channel="auto.after_midnight" stop="20261220002300 +0900"><title>【9R】 24:20発走</title></programme>'
                '<programme channel="boat.keep" stop="20261219164300 +0900"><title>【12R】 16:40締切</title></programme>'
                '</tv>', encoding='utf-8')
            with patch.multiple(f, FREEWIFI=playlist, STATUS_JSON=status, LOCAL_EPG=epg):
                f.expire_only(datetime.fromisoformat('2026-12-20T00:00:00+09:00'))
            self.assertEqual(playlist.read_text(encoding='utf-8'), original.replace(row('auto.sanyo'), ''))
            result = json.loads(status.read_text(encoding='utf-8'))
            self.assertEqual(result['generated_at'], generated)
            self.assertEqual(result['end_check_removed'], ['auto.sanyo'])
            self.assertEqual(result['channels'], {})


if __name__ == '__main__':
    unittest.main()
