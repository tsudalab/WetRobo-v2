from types import SimpleNamespace
import unittest
import guarded_so101 as g
from test_detached_servo import prime_at_present

class Bus:
    def __init__(self):
        self.torque=0;self.raw=3200;self.goal=0;self.fault=0;self.writes=[];self.bad_readback=False;self.drift=False
    def sync_read(self,reg,normalize=False):return dict.fromkeys(g.NAMES,self.fault)
    def read(self,reg,name,normalize=False):
        if reg=='Torque_Enable':return self.torque
        if reg=='Present_Position':return self.raw+(5 if self.drift and self.writes else 0)
        if reg=='Goal_Position':return self.goal+(1 if self.bad_readback else 0)
        raise ValueError(reg)
    def write(self,reg,name,val,normalize=False):
        self.writes.append((reg,name,val))
        if reg=='Torque_Enable':self.torque=val
        if reg=='Goal_Position':self.goal=val

class PrimingTests(unittest.TestCase):
    def setUp(self):self.bus=Bus();self.cal={'gripper':SimpleNamespace(range_min=2022,range_max=3405)}
    def test_stale_zero_replaced_before_enabling_only_gripper(self):
        prime_at_present(self.bus,self.cal,3200)
        self.assertEqual(self.bus.writes,[('Goal_Position','gripper',3200),('Torque_Enable','gripper',1)])
    def test_fault_never_writes(self):
        self.bus.fault=4
        with self.assertRaises(g.GuardStop):prime_at_present(self.bus,self.cal,3200)
        self.assertEqual(self.bus.writes,[])
    def test_bad_goal_readback_never_enables(self):
        self.bus.bad_readback=True
        with self.assertRaises(g.GuardStop):prime_at_present(self.bus,self.cal,3200)
        self.assertEqual(self.bus.torque,0)
    def test_moving_servo_never_enables(self):
        self.bus.drift=True
        with self.assertRaises(g.GuardStop):prime_at_present(self.bus,self.cal,3200)
        self.assertEqual(self.bus.torque,0)

if __name__=='__main__':unittest.main()
