"""Offline opt-in resistance-stop tests; operator recovery, 2026-11-10.

Reuse audit: find_api returned hub.contact_load; exercise its existing detector,
including default warning-only behavior. No arm or replacement detector.
"""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, __import__('os').environ.get('WETROBO_HUB_ROOT') or str(next(p for p in Path(__file__).resolve().parents if (p/'hub'/'__init__.py').is_file())))
from hub.contact_load import LoadRiseGuard, monitored_executor


class StopOnContactTest(unittest.TestCase):
    def guard(self, stop):
        profile = {'torque_headroom': {'rise_above_hold_Nm_p99': [.1]*6},
                   'limits': {'torque_Nm': [4.]*6}}
        guard = LoadRiseGuard(profile, 'payload', stop_on_contact=stop)
        for _ in range(30):
            guard.add_baseline([.5]*6)
        return guard

    def test_default_warning(self):
        guard = self.guard(False)
        for _ in range(4):
            guard.observe([1.]*6)
        self.assertIsNotNone(guard.report()['fault'])

    def test_opt_in_stops_at_existing_sustained_warning(self):
        guard = self.guard(True)
        guard.observe([1.]*6)
        guard.observe([1.]*6)
        with self.assertRaisesRegex(RuntimeError, 'Contact-load warning'):
            guard.observe([1.]*6)
        self.assertEqual(guard.samples, 3)

    def test_executor_preserves_record_and_propagates_stop(self):
        guard = self.guard(True)
        class Base:
            def record(self, **data):
                self.last = data
        executor = monitored_executor(Base, guard)()
        executor.record(torque_Nm=[1.]*6)
        executor.record(torque_Nm=[1.]*6)
        with self.assertRaises(RuntimeError):
            executor.record(torque_Nm=[1.]*6)
        self.assertEqual(executor.last['torque_Nm'], [1.]*6)


if __name__ == '__main__':
    unittest.main()
