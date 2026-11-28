import json
import os
import sys
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone


ROOT = Path(__file__).resolve().parents[1]


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'BoilerFree Test With Spaces'
        for folder in ['scripts', 'src', 'data']:
            (self.root / folder).mkdir(parents=True)
        for source in ['scripts/update_events.sh', 'src/process_events.py', 'src/store_events.py']:
            shutil.copy2(ROOT / source, self.root / source)
        self.fetcher = self.root / 'scripts/fetch_events.sh'

    def make_event(self, event_id=101, perks=None):
        now = datetime.now(timezone.utc)
        return {
            'id': event_id,
            'name': f'Free Food Example {event_id}',
            'status': 'Approved',
            'organizationName': 'Sample Purdue Club',
            'location': 'WALC',
            'startsOn': (now + timedelta(days=1)).isoformat(),
            'endsOn': (now + timedelta(days=1, hours=1)).isoformat(),
            'benefitNames': perks or ['Free Food'],
        }

    def mock_fetch(self, records=None, fail=False):
        records = [self.make_event()] if records is None else records
        # Use saved sample data so tests do not depend on BoilerLink.
        fixture = self.root / 'test_fixture.json'
        fixture.write_text(json.dumps({'value': records}), encoding='utf-8')
        self.fetcher.write_text(
            '#!/usr/bin/env bash\n'
            'set -eu\n'
            f'cp "{fixture}" "data/events.json"\n'
            + ('exit 12\n' if fail else 'exit 0\n'), encoding='utf-8'
        )
        self.fetcher.chmod(0o755)

    def run_update(self, args=None):
        if args is None:
            args = []
        environment = os.environ.copy()
        environment['BOILERFREE_PYTHON'] = sys.executable
        return subprocess.run(
            ['/bin/bash', str(self.root / 'scripts/update_events.sh'), *args],
            cwd=self.temp.name, env=environment,
            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=15,
        )

    def count_listed(self):
        db = sqlite3.connect(self.root / 'data/events.db')
        try:
            count = db.execute('SELECT COUNT(*) FROM events WHERE is_listed=1').fetchone()[0]
            return count
        finally:
            db.close()

    def test_end_to_end_and_idempotence(self):
        self.mock_fetch()
        first = self.run_update()
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertIn('New events: 1', first.stdout)
        self.assertEqual(self.count_listed(), 1)
        second = self.run_update()
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertIn('New events: 0', second.stdout)
        self.assertEqual(self.count_listed(), 1)
        self.assertFalse((self.root / 'data/.boilerfree-update.lock').exists())

    def test_second_fetch_adds_one_new_event(self):
        self.mock_fetch()
        self.assertEqual(self.run_update().returncode, 0)
        self.mock_fetch([self.make_event(101), self.make_event(202, ['Free Stuff'])])
        result = self.run_update()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('New events: 1', result.stdout)
        self.assertEqual(self.count_listed(), 2)

    def test_failed_fetch_does_not_change_database(self):
        self.mock_fetch()
        self.assertEqual(self.run_update().returncode, 0)
        self.mock_fetch([self.make_event(202)], fail=True)
        result = self.run_update()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.count_listed(), 1)
        self.assertFalse((self.root / 'data/.boilerfree-update.lock').exists())

    def test_empty_raw_response_does_not_change_database(self):
        self.mock_fetch()
        self.assertEqual(self.run_update().returncode, 0)
        self.mock_fetch([])
        result = self.run_update()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.count_listed(), 1)
        self.assertIn('Existing database untouched', result.stderr)

    def test_no_matching_perks_does_not_unlist_everything(self):
        self.mock_fetch()
        self.assertEqual(self.run_update().returncode, 0)
        self.mock_fetch([self.make_event(303, ['Other'])])
        result = self.run_update()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.count_listed(), 1)
        self.assertIn('processed snapshot is empty', result.stderr)

    def test_lock_prevents_overlapping_runs(self):
        self.mock_fetch()
        lock = self.root / 'data/.boilerfree-update.lock'
        lock.mkdir()
        result = self.run_update()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('already running', result.stderr)
        self.assertTrue(lock.exists())

    def test_cron_entry_quotes_paths_with_spaces(self):
        result = self.run_update(['--cron-entry'])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('0 8,12,16,20 * * *', result.stdout)
        self.assertIn(f'"{self.root}/scripts/update_events.sh"', result.stdout)
        self.assertIn('update.log" 2>&1', result.stdout)


    def test_custom_cron_time(self):
        result = self.run_update(['--cron-entry', '09:05'])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('5 9 * * *', result.stdout)

    def test_invalid_cron_time(self):
        result = self.run_update(['--cron-entry', '25:00'])
        self.assertNotEqual(result.returncode, 0)

    def test_invalid_demo_time(self):
        result = self.run_update(['--at', '12:90'])
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / 'data/events.db').exists())


if __name__ == '__main__':
    unittest.main()