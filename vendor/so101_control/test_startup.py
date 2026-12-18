"""Regression checks for stale goals and faulted startup; never access hardware."""
import unittest
from guarded_so101 import NAMES, GuardStop, prime_and_enable

class Bus:
    def __init__(self, mismatch=False, fault=False):
        self.events = []
        self.goal = {n: 0 for n in NAMES}
        self.mismatch = mismatch
        self.fault = fault

    def sync_write(self, register, values, normalize):
        self.events.append('write_goal')
        self.goal = dict(values)

    def sync_read(self, register, normalize):
        if register == 'Torque_Enable':
            return dict.fromkeys(NAMES, 1)
        self.events.append('readback')
        return dict.fromkeys(NAMES, 0) if self.mismatch else self.goal

    def read(self, register, name, normalize):
        return 4 if self.fault else 0

    def enable_torque(self):
        self.events.append('enable')

class StartupTests(unittest.TestCase):
    def test_stale_zero_goals_replaced_before_torque(self):
        bus = Bus()
        measured = {n: 2000 + i for i, n in enumerate(NAMES)}
        prime_and_enable(bus, measured)
        self.assertEqual(bus.events, ['write_goal', 'readback', 'enable'])
        self.assertEqual(bus.goal, measured)

    def test_readback_failure_keeps_torque_disabled(self):
        bus = Bus(mismatch=True)
        with self.assertRaises(GuardStop):
            prime_and_enable(bus, dict.fromkeys(NAMES, 2000))
        self.assertNotIn('enable', bus.events)

    def test_hardware_fault_keeps_torque_disabled(self):
        bus = Bus(fault=True)
        with self.assertRaises(GuardStop):
            prime_and_enable(bus, dict.fromkeys(NAMES, 2000))
        self.assertNotIn('enable', bus.events)
        self.assertNotIn('write_goal', bus.events)

if __name__ == '__main__':
    unittest.main()
