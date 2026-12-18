import types
import unittest
from unittest.mock import patch
import guarded_so101 as g
from temperature_verification import confirm_temperature


class Clock:
    t=0.0
    def now(self): return self.t
    def sleep(self, delta): self.t += delta


def feedback(temp=35, status=0):
    return {'Present_Temperature': {n:temp for n in g.NAMES},
            'Status': {n:status for n in g.NAMES}}


class ReadOnlyBus:
    packet_handler=types.SimpleNamespace(_recent_read_packets=[])
    def read(self, register, name, normalize=False):
        if register == 'Unloading_Condition': return 44
        if register == 'Present_Temperature': return 35
        raise AssertionError(register)
    def write(self,*args,**kwargs): raise AssertionError('No writes during verification')
    def sync_write(self,*args,**kwargs): raise AssertionError('No writes during verification')


class TemperatureVerificationTests(unittest.TestCase):
    def setUp(self):
        self.bus=ReadOnlyBus();self.clock=Clock();self.events=[]
        self.hw={'Max_Temperature_Limit':{n:70 for n in g.NAMES}}
        self.error=g.TemperatureGuardStop('91 C',diagnostic=feedback(91))

    def run_check(self,previous=None):
        return confirm_temperature(self.bus,self.hw,{},self.error,
            feedback() if previous is None else previous,self.events,
            now=self.clock.now,sleep=self.clock.sleep)

    def test_single_jump_suspends_writes_for_full_second_and_records_it(self):
        with patch.object(g,'health',return_value=feedback()) as read:
            self.run_check()
        self.assertGreaterEqual(self.clock.t,1)
        self.assertGreaterEqual(read.call_count,20)
        self.assertEqual(self.events[0]['trigger_feedback']['Present_Temperature']['shoulder_pan'],91)

    def test_second_hot_reading_stops_instead_of_waiting_until_it_cools(self):
        with patch.object(g,'health',side_effect=[feedback(),self.error,feedback()]) as read:
            with self.assertRaises(g.TemperatureGuardStop): self.run_check()
        self.assertEqual(read.call_count,2)

    def test_hardware_fault_stops_immediately(self):
        with patch.object(g,'health',side_effect=g.GuardStop('hardware error')):
            with self.assertRaises(g.GuardStop): self.run_check()

    def test_direct_temperature_confirmation_stops(self):
        with patch.object(self.bus,'read',side_effect=lambda reg,*a,**k: 44 if reg=='Unloading_Condition' else 91),patch.object(g,'health',return_value=feedback()):
            with self.assertRaises(g.TemperatureGuardStop): self.run_check()

    def test_high_baseline_is_not_treated_as_a_spike(self):
        with patch.object(g,'health') as read:
            with self.assertRaises(g.TemperatureGuardStop): self.run_check(feedback(55))
        read.assert_not_called()

    def test_disabled_hardware_thermal_protection_blocks_verification(self):
        with patch.object(self.bus,'read',return_value=40),patch.object(g,'health') as read:
            with self.assertRaises(g.GuardStop): self.run_check()
        read.assert_not_called()

    def test_third_event_stops(self):
        self.events.extend([{},{}])
        with patch.object(g,'health') as read:
            with self.assertRaises(g.TemperatureGuardStop): self.run_check()
        read.assert_not_called()

if __name__=='__main__': unittest.main()
