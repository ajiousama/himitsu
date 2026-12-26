import unittest
from pathlib import Path

from tv.sync_freewifi import overlay_canonical_tv, payload, remove_jra_owned_gch_duplicate


def row(cid, group, name, url):
    return f'#EXTINF:-1 tvg-id="{cid}" group-title="{group}",{name}\n{url}\n\n'


class ManualTVPreservationTests(unittest.TestCase):
    def test_manual_rows_remain_in_position_when_canonical_source_changes(self):
        source = (
            '## 地上波\n' +
            row('nhk', '地上波 5002直', 'NHK', 'https://new.invalid/nhk') +
            '## BS\n' +
            row('bs', 'BS sinori', 'BS', 'https://new.invalid/bs') +
            '# === GREEN_CHANNEL_PERSISTENT_START ===\n'
            '# === GREEN_CHANNEL_PERSISTENT_END ===\n'
            '## CS\n' +
            row('cs', 'CS sinori', 'CS', 'https://new.invalid/cs')
        )
        handmade = (
            '## 地上波\n' +
            row('nhk', '地上波 5002直', 'NHK', 'https://old.invalid/nhk') +
            row('coffee-a', '地上波 coffee', 'Custom Coffee', 'https://manual.invalid/a') +
            '## BS\n' +
            row('bs', 'BS sinori', 'BS', 'https://old.invalid/bs') +
            row('coffee-b', 'BS coffee', 'BS Coffee', 'https://manual.invalid/b') +
            '# === GREEN_CHANNEL_PERSISTENT_START ===\n'
            '# === GREEN_CHANNEL_PERSISTENT_END ===\n'
            '## CS\n' +
            row('cs', 'CS sinori', 'CS', 'https://old.invalid/cs') +
            row('coffee-c', 'CS coffee', 'CS Coffee', 'https://manual.invalid/c') +
            '# === MANUAL_TV_START ===\n# User additions\n# === MANUAL_TV_END ===\n'
        )
        merged = overlay_canonical_tv(handmade, source)
        for name in ('Custom Coffee', 'BS Coffee', 'CS Coffee', '# User additions'):
            self.assertIn(name, merged)
        for name in ('nhk', 'bs', 'cs'):
            self.assertNotIn(f'https://old.invalid/{name}', merged)
            self.assertIn(f'https://new.invalid/{name}', merged)
        self.assertLess(merged.index('Custom Coffee'), merged.index('## BS'))
        self.assertLess(merged.index('BS Coffee'), merged.index('## CS'))
        self.assertLess(merged.index('CS Coffee'), merged.index('# === MANUAL_TV_START ==='))
        self.assertEqual(overlay_canonical_tv(merged, source), merged)

    def test_missing_canonical_new_source_inserted_once(self):
        base = ('## 地上波\n## BS\n# === GREEN_CHANNEL_PERSISTENT_START ===\n'
                '# === GREEN_CHANNEL_PERSISTENT_END ===\n## CS\n'
                '# === MANUAL_TV_START ===\n# === MANUAL_TV_END ===\n')
        source = row('new', 'CS sinori', 'New CS', 'https://new.invalid/cs')
        result = overlay_canonical_tv(base, source)
        self.assertIn('New CS', result)
        self.assertEqual(result.count('tvg-id="new"'), 1)
        self.assertLess(result.index('New CS'), result.index('# === MANUAL_TV_START ==='))
        self.assertEqual(overlay_canonical_tv(result, source), result)

    def test_duplicate_managed_source_fails_safely(self):
        source = row('a', 'CS sinori', 'A', 'https://one.invalid/') * 2
        with self.assertRaisesRegex(RuntimeError, 'Duplicate canonical'):
            overlay_canonical_tv('## CS\n', source)

    def test_moved_sinori_cannot_reappear_after_refresh(self):
        from scripts.normalize_freewifi_after_refresh import normalize
        from group_freewifi_sources import without_retired_naori, parse_entries
        old = row('s', '地上波 sinori', 'Old sinori', 'https://example.invalid/shinori')
        disguised = row('x', 'BS', 'Old backup', 'https://ri.shinori.my.id/example')
        keep = row('k', '地上波 5002直', 'Keep', 'https://example.invalid/keep')
        combined = old + disguised + keep
        cleaned = normalize(combined)
        self.assertNotIn('Old sinori', cleaned)
        self.assertNotIn('Old backup', cleaned)
        self.assertIn(keep, cleaned)
        self.assertEqual(normalize(cleaned), cleaned)
        self.assertEqual(len(without_retired_naori(parse_entries(combined))), 1)

    def test_current_manual_layout_survives_full_canonical_overlay(self):
        live = Path('freewifi').read_text(encoding='utf-8-sig')
        start, end = live.index('## 地上波'), live.index('## ラジオ')
        canonical = remove_jra_owned_gch_duplicate(payload(), live)
        after = overlay_canonical_tv(live[start:end], canonical)
        from tv.sync_freewifi import entry_spans
        canonical_keys = {item[2] for item in entry_spans(canonical)[1]}
        def manual_rows(body):
            return [(inf, uri) for _, _, key, inf, uri in entry_spans(body)[1]
                    if key not in canonical_keys]
        self.assertEqual(manual_rows(live[start:end]), manual_rows(after))
        self.assertEqual(overlay_canonical_tv(after, canonical), after)


if __name__ == '__main__':
    unittest.main()
