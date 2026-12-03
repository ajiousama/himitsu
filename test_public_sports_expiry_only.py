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
                self.assertEqual(result['end_check_removed'],['chihou.finished','keirin.finished'])
                expected = body.replace(row('keirin.finished'),'').replace(row('chihou.finished'),'')
                self.assertEqual(playlist.read_text(encoding='utf-8'),expected)
                self.assertEqual(set(result['channels']),set(entries)-{'keirin.finished','chihou.finished'})
                f.expire_only(datetime.fromisoformat('2026-11-29T22:01:00+09:00'))
                self.assertEqual(playlist.read_text(encoding='utf-8'),expected)


if __name__ == '__main__':
    unittest.main()
