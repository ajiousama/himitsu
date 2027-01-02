from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

import boat_auto_system as boat
import boat_playback as playback
import boat_publish
from test_boat_auto_system import card, fake_stream


class ReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.day = date(2026, 9, 8)
        self.now = datetime(2026, 9, 8, 9, 0, tzinfo=boat.JST)
        self.url = fake_stream(self.day)

    def test_verified_url_not_reacquired(self):
        stream = {'url': self.url, 'playback_verified': True,
                  'checked_at': self.now.isoformat()}
        with patch.object(boat, 'fetch_seed') as fetch, patch.object(boat, 'token_expired', return_value=False), patch.object(playback, 'probe') as probe:
            result, error = boat.maintain_stream('10', stream, self.day, self.now)
        fetch.assert_not_called()
        probe.assert_not_called()
        self.assertEqual(result['url'], self.url)
        self.assertFalse(error)

    def test_audio_video_failure_not_accepted(self):
        with patch.object(boat, 'fetch_seed', return_value=('10', self.url, '')), patch.object(playback, 'probe', return_value={'ok': False, 'error': 'decode failed'}):
            stream, error = boat.maintain_stream('10', {}, self.day, self.now)
        self.assertNotIn('url', stream)
        self.assertTrue(error)

    def test_decoded_first_acquisition_records_evidence(self):
        with patch.object(boat, 'fetch_seed', return_value=('10', self.url, '')), patch.object(playback, 'probe', return_value={'ok': True, 'video_decoded': True, 'audio_decoded': True}):
            stream, error = boat.maintain_stream('10', {}, self.day, self.now)
        self.assertTrue(stream['playback_verified'])
        self.assertEqual(stream['first_verified_at'], self.now.isoformat())
        self.assertFalse(error)

    def test_transient_failure_keeps_good_url(self):
        stream = {'url': self.url, 'playback_verified': True,
                  'checked_at': (self.now - timedelta(minutes=6)).isoformat()}
        with patch.object(boat, 'token_expired', return_value=False), patch.object(boat, 'fetch_seed') as fetch, patch.object(playback, 'probe', return_value={'ok': False}):
            result, error = boat.maintain_stream('10', stream, self.day, self.now)
        self.assertTrue(result['playback_verified'])
        self.assertEqual(result['consecutive_failures'], 1)
        fetch.assert_not_called()

    def test_second_failure_reacquires_without_waiting_five_minutes(self):
        stream = {'url': self.url, 'playback_verified': True, 'consecutive_failures': 1,
                  'checked_at': (self.now - timedelta(seconds=61)).isoformat()}
        with patch.object(boat, 'token_expired', return_value=False), patch.object(boat, 'fetch_seed', return_value=('10', '', 'unavailable')) as fetch, patch.object(playback, 'probe', return_value={'ok': False}):
            result, error = boat.maintain_stream('10', stream, self.day, self.now)
        fetch.assert_called_once()
        self.assertFalse(result['playback_verified'])
        self.assertEqual(result['url'], self.url)

    def test_previous_day_never_valid(self):
        self.assertFalse(boat.current_day_stream(self.url, self.day + timedelta(days=1)))

    def test_wrong_venue_cloud_response_uses_official_fallback(self):
        with patch.object(boat, 'request_json', return_value={'ok': True, 'url': self.url, 'venue': '24', 'date': '20260908'}), patch.object(playback, 'direct_source', return_value='') as direct:
            result = boat.fetch_seed('10', self.day)
        direct.assert_called_once()
        self.assertFalse(result[1])

    def test_duplicate_venue_stream_rejected(self):
        streams = {'boat.omura': {'url': self.url}}
        with patch.object(boat, 'maintain_stream', return_value=({'url': self.url, 'playback_verified': True}, '')):
            result = boat.refresh_cloud_streams({'10': card(self.day, 8)}, streams, self.day)
        self.assertNotIn('boat.mikuni', streams)
        self.assertEqual(result['failures'][0]['error'], 'duplicate venue URL rejected')

    def test_schedule_outage_preserves_current_cards(self):
        state = {'date': self.day.isoformat(), 'venues': {'boat.mikuni': {
            'jcd': '10', 'races': [{'race': r['race'], 'start': r['start'].strftime('%H:%M'), 'name': r['name']} for r in card(self.day, 8)]}}}
        with patch.object(boat, 'official_cards', side_effect=RuntimeError), patch.object(boat, 'fetch_cards', side_effect=RuntimeError):
            cards, checked, warnings = boat.load_schedule(self.now, state)
        self.assertEqual(len(cards['10']), 12)
        self.assertEqual(len(warnings), 2)

    def test_midnight_cannot_reuse_schedule(self):
        state = {'date': '2026-09-07', 'venues': {'boat.mikuni': {'jcd': '10', 'races': []}}}
        self.assertEqual(boat.cached_cards(state, self.day), {})

    def test_prefetch_failure_is_pending_until_readiness_deadline(self):
        for hour, minute, should_alert in [(6, 10, False), (7, 40, True)]:
            now = self.now.replace(hour=hour, minute=minute)
            old_cwd = Path.cwd()
            with tempfile.TemporaryDirectory() as directory:
                try:
                    os.chdir(directory)
                    boat.FREEWIFI.write_text('#EXTM3U\n')
                    boat.GUIDES.write_text('<tv/>')
                    with patch('sys.argv', ['boat_auto_system.py']), patch.object(boat, 'now_jst', return_value=now), patch.object(boat, 'load_schedule', return_value=({'10': card(self.day, 8)}, now.isoformat(), [])), patch.object(boat, 'refresh_official_results', return_value=({}, {}, [])), patch.object(boat, 'detect_cancelled_venues', return_value=set()), patch.object(boat, 'refresh_cloud_streams', return_value={'requested': 1, 'fetched': 0, 'failures': [{'jcd':'10','error':'HTTPError: playback check failed'}]}):
                        boat.main()
                    status = json.loads(boat.STATUS.read_text())
                    self.assertEqual(status['alert']['active'], should_alert)
                finally:
                    os.chdir(old_cwd)

    def test_midnight_unpublished_schedule_clears_yesterday_without_false_alarm(self):
        midnight = self.now.replace(hour=0, minute=1) + timedelta(days=1)
        old_cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as directory:
            try:
                os.chdir(directory)
                boat.FREEWIFI.write_text('#EXTM3U\n#EXTINF:-1 tvg-id="radio.test",Radio\nhttps://radio.example/live\n' + boat.START + '\n#EXTINF:-1 tvg-id="boat.mikuni",三国\n' + self.url + '\n' + boat.END + '\n')
                boat.STATE.write_text(json.dumps({'date': self.day.isoformat(), 'venues': {}}))
                boat.GUIDES.write_text('<tv/>')
                with patch('sys.argv', ['boat_auto_system.py']), patch.object(boat, 'now_jst', return_value=midnight), patch.object(boat, 'official_cards', side_effect=RuntimeError('HTTP Error 404')), patch.object(boat, 'fetch_cards', side_effect=RuntimeError('HTTP Error 404')):
                    self.assertEqual(boat.main(), 0)
                self.assertTrue(boat.json_read(boat.STATE)['schedule_pending'])
                self.assertFalse(boat.json_read(boat.ALERT)['active'])
                self.assertNotIn(self.url, boat.FREEWIFI.read_text())
                self.assertIn('https://radio.example/live', boat.FREEWIFI.read_text())
            finally:
                os.chdir(old_cwd)

    def test_schedule_drop_cannot_remove_held_venue(self):
        state = {'date': self.day.isoformat(), 'venues': {'boat.mikuni': {
            'jcd': '10', 'races': [{'race': r['race'], 'start': r['start'].strftime('%H:%M')} for r in card(self.day, 8)]}}}
        with patch.object(boat, 'official_cards', return_value={'24': card(self.day, 15)}):
            cards, _, warnings = boat.load_schedule(self.now, state)
        self.assertEqual(set(cards), {'10', '24'})
        self.assertTrue(warnings)

    def test_epg_retains_other_sports_and_extends_finished_to_midnight(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'guides.xml'
            root = ET.Element('tv')
            p = ET.SubElement(root, 'programme', channel='auto.iizuka', start='20260908200000 +0900', stop='20260909003000 +0900')
            ET.SubElement(p, 'title').text = '飯塚'
            ET.ElementTree(root).write(path)
            boat.overlay_epg_file(path, {'10': card(self.day, 8)}, self.day)
            boat.overlay_epg_file(path, {'10': card(self.day, 8)}, self.day)
            root = ET.parse(path).getroot()
            self.assertEqual(len([p for p in root.findall('programme') if p.get('channel') == 'auto.iizuka']), 1)
            progs = [p for p in root.findall('programme') if p.get('channel') == 'boat.mikuni']
            self.assertEqual(len(progs), 14)
            self.assertEqual(progs[-1].get('stop'), '20260909000000 +0900')

    def test_stopped_and_vod_playlists_rejected(self):
        with patch.object(playback, 'read_url', return_value=b'#EXTM3U\n#EXT-X-MEDIA-SEQUENCE:5\n#EXTINF:6,\nseg.ts\n#EXT-X-ENDLIST\n'):
            self.assertFalse(playback.probe(self.url)['ok'])
        with patch.object(playback, 'media_playlist', return_value=('https://test.example/live/', ['seg.ts'], 5)), patch.object(playback, 'read_url', return_value=b'video'):
            self.assertFalse(playback.probe(self.url, {'last_segment': '/live/seg.ts'})['ok'])
            self.assertFalse(playback.probe(self.url, {'sequence': 6})['ok'])

    def test_strip_boat_from_public_keeps_end_marker_on_own_line(self):
        text = (
            '#EXTM3U\n' + boat.PUBLIC_START + '\n'
            '## 今日の開催場\n'
            '#EXTINF:-1 tvg-id="keirin.kurume",久留米\n'
            'https://example.test/kurume.m3u8\n'
            '#EXTINF:-1 tvg-id="boat.mikuni",三国\n'
            + self.url + '\n' + boat.PUBLIC_END + '\n'
        )
        result = boat.strip_boat_from_public(text)
        self.assertIn('https://example.test/kurume.m3u8\n' + boat.PUBLIC_END, result)
        self.assertNotIn('m3u8' + boat.PUBLIC_END, result)

    def test_schedule_requires_all_races(self):
        races = {str(n): {'closed_at': f'2026-09-08 {8+n//2:02d}:{30*(n%2):02d}:00'} for n in range(1, 11)}
        self.assertEqual(boat.cards_from_snapshot({'programs': {'stadiums': {'10': {'races': races}}}}, self.day), {})



    def test_official_postponement_label_is_detected(self):
        html_text = '<html><body><div>9月8日４日目</div><div>9月9日順延</div><div>9月10日５日目</div></body></html>'
        with patch.object(playback, 'read_url', return_value=html_text.encode()):
            result = boat.detect_cancelled_venues(self.day.replace(day=9), {'03': card(self.day.replace(day=9), 10, 30)})
        self.assertEqual(result, {'03'})

    def test_cancelled_venue_is_not_alerted_or_published(self):
        races = card(self.day, 10, 30)
        venues, rows, phases = boat.build_venue_state({'03': races}, {}, self.now.replace(hour=11), {'03'})
        item = venues['boat.edogawa']
        self.assertTrue(item['cancelled'])
        self.assertFalse(item['visible'])
        self.assertFalse(item['seed_required'])
        self.assertFalse(rows)
        self.assertEqual(phases['day']['cancelled'], 1)

    def test_cancelled_venue_epg_replaces_races(self):
        races = card(self.day, 10, 30)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'guides.xml'
            boat.overlay_epg_file(path, {'03': races}, self.day, {'03'})
            root = ET.parse(path).getroot()
            titles = [p.findtext('title', '') for p in root.findall('programme')
                      if p.get('channel') == 'boat.edogawa']
            self.assertEqual(titles, ['本日の開催予定に変更があります'])


    def test_official_result_monitor_validates_range_and_date(self):
        day = date(2027, 1, 2)
        def fixture(cancel_from=3, wrong_day=False):
            hd = '20270101' if wrong_day else '20270102'
            rows = []
            for n in range(1, 13):
                result = 'レース中止' if n >= cancel_from else '2 - 1 - 5 ¥970'
                rows.append(f'<tr><td><a href="/owpc/pc/race/raceresult?rno={n}&amp;jcd=09&amp;hd={hd}">{n}R</a></td><td>{result}</td></tr>')
            return '<table><tr><th>組合わせ</th><th>払戻金</th></tr>' + ''.join(rows) + '</table>'
        parsed = boat.parse_official_results(fixture(), day, '09')
        self.assertEqual([n for n, s in parsed.items() if s == 'cancelled'], list(range(3, 13)))
        self.assertEqual([n for n, s in parsed.items() if s == 'confirmed'], [1, 2])
        with self.assertRaises(ValueError):
            boat.parse_official_results(fixture(wrong_day=True), day, '09')
        with self.assertRaises(ValueError):
            boat.parse_official_results(fixture(), day, '08')

    def test_result_monitor_interval_and_retention(self):
        day = self.day
        now = self.now.replace(hour=12)
        cards = {'09': card(day, 10, 30)}
        old = {'date': day.isoformat(), 'official_results_checked_at': {'09': (now-timedelta(minutes=4)).isoformat()},
               'official_race_results': {'09': {'1': 'confirmed', '3': 'cancelled'}}}
        with patch.object(boat, 'read_official_text') as read:
            records, checks, warnings = boat.refresh_official_results(now, cards, old)
            read.assert_not_called()
        self.assertEqual(cards['09'][2]['official_status'], 'cancelled')
        with patch.object(boat, 'read_official_text', side_effect=TimeoutError) as read, patch.object(boat, 'read_official_index', side_effect=TimeoutError), patch.object(boat, 'request_json', side_effect=TimeoutError):
            records, checks, warnings = boat.refresh_official_results(now+timedelta(minutes=2), cards, old)
            read.assert_called_once()
        self.assertEqual(records['09']['3'], 'cancelled')
        self.assertTrue(warnings)

    def test_partial_official_cancellation_hides_verified_stream_and_preserves_history(self):
        now = self.now.replace(hour=12)
        races = card(self.day, 10, 30)
        for r in races:
            r['official_status'] = 'confirmed' if r['race'] < 3 else 'cancelled'
        streams = {'boat.tsu': {'url': self.url, 'playback_verified': True, 'first_verified_at': self.now.isoformat()}}
        venues, rows, _ = boat.build_venue_state({'09': races}, streams, now, {'09'})
        item = venues['boat.tsu']
        self.assertTrue(item['official_results_closed'])
        self.assertFalse(item['visible'])
        self.assertFalse(item['seed_required'])
        self.assertEqual(item['cancelled_races'], list(range(3,13)))
        self.assertEqual(rows, [])
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / 'epg.xml'
            boat.overlay_epg_file(p, {'09': races}, self.day, {'09'})
            root = ET.parse(p).getroot()
            titles = [p.findtext('title','') for p in root.findall('programme')]
            self.assertTrue(any('【１Ｒ】' in title for title in titles))
            self.assertTrue(any('【２Ｒ】' in title for title in titles))
            self.assertTrue(any('3R以降中止' in title for title in titles))
            self.assertFalse(any('【３Ｒ】' in title for title in titles))
            from normalize_race_epg_switch import normalize_root, validate_root
            normalize_root(root)
            validate_root(root, 'partial cancellation')

    def test_all_cancelled_official_result_removes_stream(self):
        races = card(self.day, 10, 30)
        for r in races:
            r['official_status'] = 'cancelled'
        venues, rows, _ = boat.build_venue_state({'08': races}, {}, self.now, {'08'})
        self.assertTrue(venues['boat.tokoname']['official_results_closed'])
        self.assertFalse(rows)

    def test_regular_single_cancel_does_not_close_venue(self):
        races = card(self.day, 10, 30)
        races[0]['official_status'] = 'confirmed'
        races[1]['official_status'] = 'cancelled'
        self.assertFalse(boat.terminal_cancellation(races))

    def test_official_index_cancel_date_and_partial_closure(self):
        day = date(2027, 1, 2)
        def row(code, status, hd='20270102'):
            return f'<tbody><tr><td><img alt="venue"></td><td colspan="3">{status}</td><td><a href="/owpc/pc/race/raceindex?jcd={code}&amp;hd={hd}">race</a></td></tr></tbody>'
        text = row('08','中止順延') + row('09','3R以降中止順延') + row('10','発売中') + row('11','中止順延','20270101')
        records = boat.parse_official_index_cancellations(text, day)
        self.assertEqual(set(records), {'08','09'})
        self.assertEqual(records['09']['1'], 'closed_prior')
        self.assertEqual(records['09']['3'], 'cancelled')
        with self.assertRaises(ValueError):
            boat.parse_official_index_cancellations(text, day+timedelta(days=1))
        races = card(day, 10, 30)
        for r in races:
            r['official_status'] = records['09'][str(r['race'])]
        self.assertTrue(boat.terminal_cancellation(races))
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / 'epg.xml'
            boat.overlay_epg_file(p, {'09': races}, day, {'09'})
            titles = [x.findtext('title','') for x in ET.parse(p).getroot().findall('programme')]
            self.assertTrue(any('3R以降中止' in title for title in titles))
            self.assertTrue(any('【２Ｒ】' in title for title in titles))

    def test_backup_requires_fresh_same_date_and_explicit_status(self):
        now = self.now
        data = {'date': now.date().isoformat(), 'updated_at_iso': (now-timedelta(minutes=2)).isoformat(),
                'source_status': {'gamble': {'ok': True}}, 'boats': [{'name':'津','code':'09','races':[{'race':n,'status':'中止' if n>=3 else '発走前'} for n in range(1,13)]}]}
        val = boat.parse_result_backup(data, now)
        self.assertNotIn('1', val['09'])
        self.assertEqual(val['09']['3'],'cancelled')
        with self.assertRaises(ValueError):
            boat.parse_result_backup(data, now+timedelta(minutes=20))
        with self.assertRaises(ValueError):
            boat.parse_result_backup(data, now+timedelta(days=1))

    def test_verified_notice_snapshot_is_date_scoped_and_official(self):
        day=date(2027,1,2)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'notice.json'
            path.write_text(json.dumps({'date':day.isoformat(),'venues':{'08':{'source':'https://www.boatrace.jp/owpc/pc/race/resultlist?hd=20270102&jcd=08','races':{str(n):'cancelled' for n in range(1,13)}}}}))
            with patch.object(boat,'OFFICIAL_NOTICE_SNAPSHOT',path):
                self.assertEqual(len(boat.verified_notice_snapshot(day)['08']),12)
                self.assertEqual(boat.verified_notice_snapshot(day+timedelta(days=1)),{})

    def test_metadata_timeout_is_separate_and_longer_than_playback(self):
        self.assertGreaterEqual(boat.OFFICIAL_METADATA_TIMEOUT, 20)
        with self.assertRaises(ValueError):
            boat.read_official_text('https://www.boatrace.jp/not-a-results-page')

    def test_partial_result_table_is_normal(self):
        day = date(2027, 1, 2)
        fragment = '<table><tr><th>組合わせ</th><th>払戻金</th></tr>'
        for n in range(1, 9):
            fragment += f'<tr><td><a href="/owpc/pc/race/raceresult?rno={n}&amp;jcd=06&amp;hd=20270102">{n}R</a></td><td>1-2-3 ¥970</td></tr>'
        fragment += '</table>'
        parsed = boat.parse_official_results(fragment, day, '06')
        self.assertEqual([n for n,v in parsed.items() if v == 'confirmed'], list(range(1,9)))
        self.assertEqual([n for n,v in parsed.items() if v == 'pending'], list(range(9,13)))
        blank = '<title>結果一覧｜BOAT RACE オフィシャルウェブサイト</title><a href="/owpc/pc/race/raceindex?jcd=07&amp;hd=20270102">レース一覧</a>'
        self.assertTrue(all(v == 'pending' for v in boat.parse_official_results(blank,day,'07').values()))
        with self.assertRaises(ValueError):
            boat.parse_official_results(blank,day,'08')

    def test_result_warnings_do_not_pollute_schedule_status(self):
        now=self.now
        state={'date':now.date().isoformat(),'schedule_checked_at':now.isoformat(),
               'schedule_warnings':['公式結果確認保留: 浜名湖 ValueError','公式結果確認保留: 蒲郡 ValueError'],
               'venues':{'boat.mikuni':{'jcd':'10','races':[{'race':r['race'],'start':r['start'].strftime('%H:%M')} for r in card(now.date(),8)]}}}
        cards,checked,warnings=boat.load_schedule(now,state)
        self.assertEqual(warnings,[])
        self.assertEqual(len(cards['10']),12)

if __name__ == '__main__':
    unittest.main()


