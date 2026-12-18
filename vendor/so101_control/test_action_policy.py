"""Verify the persisted policy using the real LeRobot action implementation."""
import unittest

from control_policy import make_robot_config
from guarded_so101 import SOFollower


class RecordingBus:
    is_connected = True

    def __init__(self):
        self.writes = []

    def sync_read(self, *args, **kwargs):
        raise AssertionError('Relative clipping must not read the current position')

    def sync_write(self, register, values):
        self.writes.append((register, values.copy()))


class ActionPolicyTests(unittest.TestCase):
    def test_reviewed_floor_allows_clearance_but_rejects_boundary_crossing(self):
        import numpy as np
        from move_compliant import check_tip_envelope
        from guarded_so101 import GuardStop
        start = np.array([.25, -.12, .15])
        check_tip_envelope(np.array([.25, -.12, .12]), start, .105)
        for position in [[.25, -.12, .104], [.36, -.12, .15], [float('nan'), 0, .15]]:
            with self.assertRaises(GuardStop):
                check_tip_envelope(np.array(position), start, .105)

    def test_persisted_policy_forwards_targets_above_previous_caps(self):
        config = make_robot_config(port='/dev/null', use_degrees=True, cameras={})
        self.assertIsNone(config.max_relative_target)
        robot = SOFollower(config)
        robot.bus = RecordingBus()
        for target in [12.0, -12.0]:
            action = {'elbow_flex.pos': target}
            self.assertEqual(robot.send_action(action), action)
            self.assertEqual(robot.bus.writes[-1], ('Goal_Position', {'elbow_flex': target}))

    def test_distance_scaled_duration_respects_peak_speed_in_both_stages(self):
        import numpy as np
        from move_compliant import segment_duration, reference
        import guarded_so101 as g
        for delta, lead in [({'elbow_flex': -4}, False),
                            ({'shoulder_lift': 8, 'elbow_flex': -12}, True)]:
            duration = segment_duration(delta, lead)
            self.assertLess(duration, 10)
            q0 = {n: 0.0 for n in g.NAMES}
            q1 = {n: delta.get(n, 0.0) for n in g.NAMES}
            positions = np.array([[reference(q0,q1,t,lead)[n] for n in g.NAMES]
                                  for t in np.linspace(0,1,1001)])
            speed = np.diff(positions,axis=0)/(duration/1000)
            self.assertLessEqual(float(np.max(np.abs(speed))),5.001)


if __name__ == '__main__':
    unittest.main()
