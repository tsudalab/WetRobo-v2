import unittest
from unittest.mock import patch
import guarded_so101 as g

class FirmwareMonitorTests(unittest.TestCase):
    def setUp(self):
        self.hw={
            'Max_Temperature_Limit':dict.fromkeys(g.NAMES,70),
            'Unloading_Condition':dict.fromkeys(g.NAMES,44),
            'Operating_Mode':dict.fromkeys(g.NAMES,0),
            'Protection_Current':dict.fromkeys(g.NAMES,310),
            'Torque_Limit':dict.fromkeys(g.NAMES,500),
            'Overload_Torque':dict.fromkeys(g.NAMES,25),
            'Min_Voltage_Limit':dict.fromkeys(g.NAMES,40),
            'Max_Voltage_Limit':dict.fromkeys(g.NAMES,140),
        }
        self.data={key:dict.fromkeys(g.NAMES,value) for key,value in
                   [('Present_Position',2048),('Status',0),('Present_Current',0),
                    ('Present_Load',0),('Present_Voltage',120),('Present_Temperature',150)]}

    def check(self,mode='firmware'):
        with patch.object(g,'read_feedback',return_value=self.data),patch.object(g,'check_ranges'),patch.object(g,'check_stop'):
            return g.health(None,self.hw,{},thermal_monitor=mode)

    def test_firmware_mode_retains_raw_reading_in_log(self):
        self.assertEqual(self.check()['Present_Temperature']['shoulder_pan'],150)

    def test_thermal_fault_is_never_ignored(self):
        self.data['Status']['shoulder_pan']=4
        with self.assertRaises(g.GuardStop): self.check()

    def test_disabled_thermal_unloading_blocks_operation(self):
        self.hw['Unloading_Condition']['shoulder_pan']=40
        with self.assertRaises(g.GuardStop): self.check()

    def test_raised_hardware_temperature_threshold_blocks_operation(self):
        self.hw['Max_Temperature_Limit']['shoulder_pan']=100
        with self.assertRaises(g.GuardStop): self.check()

    def test_default_temperature_monitor_remains_active(self):
        with self.assertRaises(g.TemperatureGuardStop): self.check('temperature')

    def test_overcurrent_still_stops(self):
        self.data['Present_Current']['shoulder_pan']=310
        with self.assertRaises(g.GuardStop): self.check()

if __name__=='__main__': unittest.main()
