import unittest
from types import SimpleNamespace

from lerobot.motors import Motor, MotorNormMode
from lerobot.motors.feetech import FeetechMotorsBus
import bounded_servo_tuning as tuning
from coherent_telemetry import read_feedback
from guarded_so101 import GuardStop
from strict_telemetry import TelemetryIntegrityError


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.bus = FeetechMotorsBus('/dev/null', motors={
            'shoulder_pan': Motor(1, 'sts3215', MotorNormMode.DEGREES)})
        self.payload = [0x36, 0x08, 50, 0, 0x2c, 4, 119, 34, 0, 0, 0, 0x3d, 0x08, 2, 0]
        self.bus.packet_handler.readTxRx = lambda *args: (self.payload, 0, 0)

    def test_fields_are_distinct_and_signed_load_decodes(self):
        r = read_feedback(self.bus)
        self.assertEqual(r['Present_Position']['shoulder_pan'], 2102)
        self.assertEqual(r['Present_Load']['shoulder_pan'], -44)
        self.assertEqual(r['Present_Temperature']['shoulder_pan'], 34)
        self.assertEqual(r['Present_Voltage']['shoulder_pan'], 119)
        self.assertEqual(r['Feedback_Goal_Position']['shoulder_pan'], 2109)
        self.assertEqual(r['Present_Current']['shoulder_pan'], 2)

    def test_incomplete_block_rejected(self):
        self.payload.pop()
        with self.assertRaises(TelemetryIntegrityError):
            read_feedback(self.bus)

    def test_header_hardware_fault_rejected(self):
        self.bus.packet_handler.readTxRx = lambda *args: (self.payload, 0, 4)
        with self.assertRaises(TelemetryIntegrityError):
            read_feedback(self.bus)


class FakeBus:
    def __init__(self):
        self.values = {'Lock': 1, 'Phase': 12, 'Status': 0, 'Present_Position': 2102,
                       'Goal_Position': 2102, 'Torque_Enable': 1, 'P_Coefficient': 16, 'I_Coefficient': 0,
                       'D_Coefficient': 32, 'Integral_Limit': 0,
                       'Goal_Velocity': 0, 'Acceleration': 0}
        self.writes = []
        self.fail_on_I_enable = False

    def sync_read(self, register, normalize=False):
        return {'shoulder_pan': self.values[register]}

    def read(self, register, name, normalize=False):
        return self.values[register]

    def write(self, register, name, value, normalize=False):
        self.writes.append((register, value))
        self.values[register] = value
        if register == 'I_Coefficient' and value == 1 and self.fail_on_I_enable:
            raise IOError('ACK lost after I write')


class TuningTests(unittest.TestCase):
    def test_PD_preserves_I_zero_and_restores_existing_holding_target(self):
        b = FakeBus(); b.values['Goal_Position'] = 2090
        state = tuning.prepare(b, 'elbow_flex', max_hold_error_ticks=28)
        tuning.apply_pd(b, state)
        self.assertEqual(b.writes[:2], [('Goal_Velocity', 100), ('Acceleration', 2)])
        self.assertEqual(b.values['I_Coefficient'], 0)
        self.assertNotIn('I_Coefficient', [name for name, value in b.writes])
        self.assertEqual(tuning.restore(b, state), state['original'])
        self.assertEqual(b.values['Goal_Position'], 2090)

    def test_integral_limit_precedes_enable_and_restore_disables_I_first(self):
        b = FakeBus(); state = tuning.prepare(b, 'shoulder_pan')
        tuning.apply(b, state)
        self.assertLess(b.writes.index(('Integral_Limit', 16)), b.writes.index(('I_Coefficient', 1)))
        count = len(b.writes)
        restored = tuning.restore(b, state)
        self.assertEqual(b.writes[count], ('I_Coefficient', 0))
        self.assertEqual(restored, state['original'])
        self.assertTrue(all(k in tuning.REGISTERS for k, v in b.writes))

    def test_partial_write_failure_can_restore_original_settings(self):
        b = FakeBus(); state = tuning.prepare(b, 'shoulder_pan'); b.fail_on_I_enable = True
        with self.assertRaises(IOError):
            tuning.apply(b, state)
        self.assertEqual(tuning.restore(b, state), state['original'])

    def test_unlocked_eeprom_refused_without_writes(self):
        b=FakeBus(); b.values['Lock']=0
        with self.assertRaises(GuardStop): tuning.prepare(b, 'shoulder_pan')
        self.assertFalse(b.writes)

    def test_fault_refused_without_writes(self):
        b=FakeBus(); b.values['Status']=32
        with self.assertRaises(GuardStop): tuning.prepare(b, 'shoulder_pan')
        self.assertFalse(b.writes)

    def test_nonzero_goal_error_refused(self):
        b=FakeBus(); b.values['Goal_Position']=0
        with self.assertRaises(GuardStop): tuning.prepare(b, 'shoulder_pan')
        self.assertFalse(b.writes)

    def test_small_manual_displacement_captured_before_tuning(self):
        b = FakeBus(); b.values['Goal_Position'] = 2099
        self.assertEqual(tuning.capture_hold(b, 'elbow_flex', {'elbow_flex': 2102}), 2102)
        tuning.prepare(b, 'elbow_flex')
        self.assertEqual(b.writes, [('Goal_Position', 2102)])

    def test_capture_does_not_clear_fault_or_override_distant_goal(self):
        for changes in [{'Status': 32}, {'Torque_Enable': 0}, {'Goal_Position': 2080}]:
            b = FakeBus(); b.values.update(changes)
            with self.assertRaises(GuardStop):
                tuning.capture_hold(b, 'elbow_flex', {'elbow_flex': 2102})
            self.assertFalse(b.writes)


class RecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import guarded_so101 as g
        cls.robot = g.SOFollower(g.SOFollowerRobotConfig(
            port='/dev/null', id='my_awesome_follower_arm', use_degrees=True, cameras={}))
        cls.kin = g.RobotKinematics(g.URDF, joint_names=g.NAMES[:-1])
        cls.q = dict(zip(g.NAMES, [-2.5055, -101.978, 97.4066, 41.4945, -145.5385, .5061]))

    def check_path(self, delta, recovery):
        from check_single_joint import validate_path
        return validate_path('elbow_flex', delta, self.q, self.kin,
                             self.robot.calibration, self.robot.bus, recovery)

    def test_inward_recovery_within_hardware_and_tip_envelope(self):
        self.assertIn('elbow_flex', self.check_path(-.7, True))

    def test_no_implicit_limit_exception(self):
        with self.assertRaises(GuardStop): self.check_path(-.7, False)

    def test_outward_or_incomplete_recovery_rejected(self):
        for delta in [.7, -.2]:
            with self.assertRaises(GuardStop): self.check_path(delta, True)

    def test_elbow_lead_keeps_tip_above_start_and_finishes_recovery(self):
        import guarded_so101 as g
        import numpy as np
        q = np.array([-2.5055, -101.1868, 96.7912, 41.4945, -145.5385])
        delta = np.array([0, 1.6, -4, 0, 0])
        origin = self.kin.forward_kinematics(q).copy()[:3, 3]
        for t in np.linspace(0, 1, 101):
            a = np.array([g.trajectory_fraction(t, n, True) for n in g.NAMES[:-1]])
            tip = self.kin.forward_kinematics(q + a * delta).copy()[:3, 3]
            self.assertGreaterEqual(tip[2], origin[2] - .000001)
            self.assertLess(np.linalg.norm(tip - origin), .030)
        self.assertEqual(g.trajectory_fraction(.5, 'shoulder_lift', True), 0)
        self.assertGreater(g.trajectory_fraction(.5, 'elbow_flex', True), 0)
        self.assertAlmostEqual(g.trajectory_fraction(1, 'shoulder_lift', True), 1)

    def test_PD_path_includes_existing_hold_before_new_trajectory(self):
        from move_compliant import validate
        q = self.q.copy()
        q.update(shoulder_lift=-101.0989, elbow_flex=96.6154)
        hold = q.copy(); hold['elbow_flex'] = 95.4725
        target = q.copy(); target['elbow_flex'] -= 4; target['shoulder_lift'] += 1.6
        delta = {'elbow_flex': -4, 'shoulder_lift': 1.6}
        validate(q, hold, target, delta, True, self.kin, self.robot.bus, self.robot.calibration)
        hold['elbow_flex'] = 100
        with self.assertRaises(GuardStop):
            validate(q, hold, target, delta, True, self.kin, self.robot.bus, self.robot.calibration)


if __name__ == '__main__':
    unittest.main()
