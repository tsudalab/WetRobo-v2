"""Read-only lease-history continuation checks against a synthetic DB, 2026-10-13."""
import copy
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from lease_continuation import file_ref, validate
from test_workflow import FixtureAdapter, PROFILE
from workflow import digest


class LeaseContinuationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name); (self.root / 'state').mkdir()
        adapter = FixtureAdapter(self.root)
        self.before = adapter.observe(); self.before['lease']['acquired_at_s'] = 900.
        self.current = adapter.observe()
        self.current['lease'].update(id=digest(['fixture_arm', 'fixture_owner', 999.]),
                                     acquired_at_s=999., own_token_confirmed=True)
        self.current['capture'] = {'stationary': True}
        self.confirmation = self.root / 'confirmation.json'
        self.confirmation.write_text(json.dumps(self.current))
        self.profile = dict(PROFILE, reasoning_max_age_s=120)
        self.reference = {'sha256': 'a'*64}
        self.manifest = {'actor': 'SYNTHETIC root', 'reason': 'SYNTHETIC same held payload',
            'old_lease_id': self.before['lease']['id'], 'new_lease_id': self.current['lease']['id'],
            'native_report_sha256': self.reference['sha256'], 'confirmation_observation': str(self.confirmation),
            'confirmation_observation_sha256': file_ref(self.confirmation)['sha256'],
            'no_reset_confirmed': True, 'held_payload_continuity_confirmed': True}
        with sqlite3.connect(self.root / 'state/hub.sqlite') as connection:
            connection.execute('CREATE TABLE leases(arm, holder, acquired_s, renewed_s, ttl_s)')
            connection.execute('INSERT INTO leases VALUES(?,?,?,?,?)',
                               ('fixture_arm', 'fixture_owner', 999., 1000., 100.))
            connection.execute('CREATE TABLE events(id INTEGER PRIMARY KEY,unix_s,arm,kind,holder,detail)')
            connection.executemany('INSERT INTO events VALUES(?,?,?,?,?,?)',
                [(1, 900., 'fixture_arm', 'acquire', 'fixture_owner', ''),
                 (2, 999., 'fixture_arm', 'acquire', 'fixture_owner', '')])

    def check(self, **overrides):
        return validate(overrides.get('manifest', self.manifest), self.before,
                        overrides.get('current', self.current), self.reference, self.profile, self.root, 1000.3)

    def test_same_owner_expiry_continuation_has_audited_history(self):
        _, history = self.check()
        self.assertTrue(history['no_stop_or_other_owner_in_recorded_history'])
        self.assertEqual(len(history['events']), 2)

    def test_stop_and_other_owner_cannot_be_overridden(self):
        for kind, holder in (('stop', 'fixture_owner'), ('acquire', 'other-owner')):
            with self.subTest(kind=kind):
                with sqlite3.connect(self.root / 'state/hub.sqlite') as connection:
                    connection.execute('INSERT OR REPLACE INTO events VALUES(?,?,?,?,?,?)',
                                       (3, 950., 'fixture_arm', kind, holder, ''))
                with self.assertRaises(ValueError):
                    self.check()

    def test_explicit_confirmation_and_live_owner_are_required(self):
        for key in ('no_reset_confirmed', 'held_payload_continuity_confirmed'):
            manifest = dict(self.manifest, **{key: False})
            with self.assertRaises(ValueError):
                self.check(manifest=manifest)
        current = copy.deepcopy(self.current); current['lease']['own_token_confirmed'] = False
        with self.assertRaisesRegex(ValueError, 'own token'):
            self.check(current=current)

    def test_wrong_native_source_or_confirmation_hash_rejected(self):
        for key in ('native_report_sha256', 'confirmation_observation_sha256'):
            with self.assertRaises(ValueError):
                self.check(manifest=dict(self.manifest, **{key: '0'*64}))


if __name__ == '__main__':
    unittest.main()
