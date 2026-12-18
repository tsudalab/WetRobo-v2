"""Synthetic observation boundary tests, 2026-10-13; no hardware commands.

Small local appearance changes, lost leases and stop persistence are the failure
modes tested. Invented images and tokens are never physical robot evidence.
"""
import hashlib
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest

import numpy as np

from live_observation import LiveObserver, compare_rgb, image_quality


POLICY = {'tile_px': 16, 'pixel_difference_255': 12,
          'max_tile_changed_fraction': .1, 'max_tile_mean_difference_255': 6,
          'blur_radius_px': .5}


class ImageContinuityTests(unittest.TestCase):
    def test_tiny_object_change_not_hidden_by_full_frame_average(self):
        first = np.full((720, 960, 3), 160, dtype=np.uint8)
        second = first.copy()
        second[300:310, 400:410] = [220, 10, 100]
        self.assertLess(float(np.mean(np.abs(second.astype(float)-first))), .1)
        self.assertFalse(compare_rgb(first, second, POLICY)['unchanged'])
        commissioning_bounds = {'tile_px': 32, 'pixel_difference_255': 25,
            'max_tile_changed_fraction': .2, 'max_tile_mean_difference_255': 8,
            'blur_radius_px': 1}
        self.assertFalse(compare_rgb(first, second, commissioning_bounds)['unchanged'])

    def test_small_sensor_noise_and_identical_frames_pass(self):
        first = np.full((128, 128, 3), 160, dtype=np.uint8)
        noise = np.random.default_rng(1).integers(-2, 3, first.shape)
        second = (first.astype(int)+noise).astype(np.uint8)
        self.assertTrue(compare_rgb(first, second, POLICY)['unchanged'])
        self.assertTrue(compare_rgb(first, first, POLICY)['unchanged'])

    def test_black_flat_frames_are_unusable(self):
        policy = {'image_min_mean_255': 10, 'image_min_spread_255': 15}
        self.assertFalse(image_quality(np.zeros((32, 32, 3), dtype=np.uint8), policy)['usable'])
        self.assertFalse(image_quality(np.full((32, 32, 3), 180, dtype=np.uint8), policy)['usable'])

    def test_resolution_or_missing_policy_does_not_silently_pass(self):
        first = np.zeros((32, 32, 3), dtype=np.uint8)
        self.assertFalse(compare_rgb(first, first[:20], POLICY)['unchanged'])
        with self.assertRaises(ValueError):
            compare_rgb(first, first, {})


class LeaseObservationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root/'state').mkdir()
        self.db = sqlite3.connect(self.root/'state/hub.sqlite')
        self.db.execute('CREATE TABLE leases(arm TEXT, token TEXT, holder TEXT, acquired_s REAL, renewed_s REAL, ttl_s REAL)')
        self.db.execute('CREATE TABLE events(id INTEGER, unix_s REAL, arm TEXT, kind TEXT, holder TEXT, detail TEXT)')
        self.observer = LiveObserver.__new__(LiveObserver)
        self.observer.hub_root = self.root
        self.observer.profile = {'physical_arm': 'test_arm', 'owner': 'test_owner'}
        self.observer.token = 'synthetic-secret'
        self.observer.stop_latched = False
        self.acquired = time.time()-10
        self.db.execute('INSERT INTO leases VALUES(?,?,?,?,?,?)',
            ('test_arm', hashlib.sha256(b'synthetic-secret').hexdigest(), 'test_owner',
             self.acquired, time.time(), 60))
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def test_own_token_verified_without_export_or_mutation(self):
        before = self.db.total_changes
        lease, stop = self.observer._lease_and_stop()
        self.assertTrue(lease['own_token_confirmed'])
        self.assertFalse(stop)
        self.assertEqual(before, self.db.total_changes)
        self.assertNotIn('token', lease)
        self.assertNotEqual(lease['id'], hashlib.sha256(b'synthetic-secret').hexdigest())
        self.observer.token = 'wrong-token'
        lease, _ = self.observer._lease_and_stop()
        self.assertEqual(lease['valid_until_s'], 0)

    def test_stop_remains_latched_if_lease_disappears(self):
        self.db.execute('INSERT INTO events VALUES(?,?,?,?,?,?)',
            (1, time.time(), 'test_arm', 'stop', 'person', 'stop now'))
        self.db.commit()
        self.assertTrue(self.observer._lease_and_stop()[1])
        self.db.execute('DELETE FROM leases'); self.db.commit()
        lease, stop = self.observer._lease_and_stop()
        self.assertTrue(stop)
        self.assertFalse(lease)


if __name__ == '__main__':
    unittest.main()
