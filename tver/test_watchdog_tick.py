import base64
from datetime import datetime, timedelta, timezone
import json
import unittest
from tver.watchdog_tick import check, ACTIVE

NOW = datetime(2026, 12, 30, 7, 45, tzinfo=timezone.utc)


def fixture(age=20, active=None, recent=None):
    calls = []
    def api(path, *args):
        calls.append((path, args))
        if '/contents/' in path:
            return {'content':base64.b64encode(json.dumps({'generated_at':(NOW-timedelta(minutes=age)).isoformat()}).encode()).decode()}
        if 'status=' in path:
            return {'total_count':int(active is not None and f'status={active}&' in path)}
        if path.endswith('/dispatches'):
            return None
        if recent is not None:
            return {'workflow_runs':[{'status':'completed','created_at':(NOW-timedelta(minutes=recent)).isoformat()}]}
        return {'workflow_runs':[]}
    return api, calls


class Tests(unittest.TestCase):
    def test_fresh_no_dispatch(self):
        api, calls = fixture(age=14)
        self.assertEqual(check(api, lambda:NOW), 'fresh')
        self.assertEqual(len(calls),1)
    def test_running_no_dispatch(self):
        for state in ACTIVE:
            api, calls = fixture(active=state)
            self.assertEqual(check(api, lambda:NOW),'watchdog-active')
            self.assertFalse(any(x[0].endswith('/dispatches') for x in calls))
    def test_stale_dispatch_only_tver(self):
        api,calls=fixture(age=15)
        self.assertEqual(check(api,lambda:NOW),'requested-tver-only-recovery')
        self.assertEqual(sum(x[0].endswith('/dispatches') for x in calls),1)
        self.assertIn('inputs[tver_only]=true',calls[-1][1])
    def test_recent_no_dispatch(self):
        api,calls=fixture(recent=1)
        self.assertEqual(check(api,lambda:NOW),'watchdog-recent')
        self.assertFalse(any(x[0].endswith('/dispatches') for x in calls))
    def test_future_clock_fail_closed(self):
        api,calls=fixture(age=-3)
        self.assertEqual(check(api,lambda:NOW),'invalid-time')
        self.assertEqual(len(calls),1)
    def test_bad_status_no_dispatch(self):
        with self.assertRaises(KeyError):
            check(lambda *_:{},lambda:NOW)


if __name__ == '__main__':
    unittest.main()
