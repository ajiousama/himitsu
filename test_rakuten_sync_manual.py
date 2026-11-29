import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from rakuten import sync_freewifi as r


def row(cid, group, name, url):
    return f'#EXTINF:-1 tvg-id="{cid}" group-title="{group}",{name}\n{url}\n\n'


class RchManualPreservationTests(unittest.TestCase):
    def test_non_rch_rows_are_retained_after_rch_refresh(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            current = root / 'freewifi'
            source = root / 'rch.m3u'
            extra = root / 'extra.m3u'
            source.write_text('#EXTM3U\n\n## Rch\n\n' + row('rch_1', 'Rch', 'Rch One', 'https://new.invalid/1'), encoding='utf-8')
            extra.write_text('', encoding='utf-8')
            custom = (row('manual.one', 'CS coffee', 'Custom ONE', 'https://manual.invalid/1') +
                      row('manual.two', 'CS coffee', 'Custom TWO', 'https://manual.invalid/2') +
                      row('weather_news', 'その他 coffee', 'Weather', 'https://manual.invalid/weather'))
            prefix = '#EXTM3U\n## 地上波\n## Rch\n' + row('rch_1','Rch','Rch One','https://old.invalid/1')
            suffix = '## 今日の開催場\n# unchanged\n'
            current.write_text(prefix + custom + suffix, encoding='utf-8')
            with patch.multiple(r, FREEWIFI=current, PLAYLIST=source, EXTRA=extra, CONTRAST_DB=root / 'missing.json'):
                r.main()
                updated = current.read_text(encoding='utf-8')
                self.assertIn('https://new.invalid/1', updated)
                self.assertNotIn('https://old.invalid/1', updated)
                for title in ('Custom ONE', 'Custom TWO', 'Weather'):
                    self.assertEqual(updated.count(',' + title + '\n'), 1)
                self.assertLess(updated.index('Custom ONE'),updated.index('Custom TWO'))
                self.assertLess(updated.index('Custom TWO'),updated.index('Weather'))
                self.assertIn(suffix, updated)
                r.main()
                self.assertEqual(current.read_text(encoding='utf-8'), updated)

    def test_live_manual_rows_are_identified(self):
        text = Path('freewifi').read_text(encoding='utf-8-sig')
        start = text.index('## Rch')
        end = text.index('## 今日の開催場', start + 1)
        retained = r.preserve_non_rch(text[start:end])
        # Future manual moves/deletions are legitimate and must not be
        # rejected simply because this snapshot's names changed.
        self.assertNotIn('group-title="Rch"', retained)
        original = text[start:end]
        manual_count = sum(1 for line in original.splitlines()
                           if line.startswith('#EXTINF:') and
                           'group-title="Rch"' not in line)
        self.assertEqual(retained.count('#EXTINF:'), manual_count)


if __name__ == '__main__':
    unittest.main()
