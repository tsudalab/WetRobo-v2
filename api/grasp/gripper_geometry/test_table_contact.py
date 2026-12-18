"""Task-scoped support contact and load-stop tests, no hardware, 2026-10-10."""
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

import numpy as np

sys.path.insert(0, '/home/user/src/google/wetrobo-hub')
from hub import clearance, objects, vision
from hub.contact_load import LoadRiseGuard, monitored_executor


PROFILE = {'limits': {'torque_Nm': [4.] * 6},
           'torque_headroom': {'rise_above_hold_Nm_p99': [.2] * 6}}


def ready(phase='descend'):
    guard = LoadRiseGuard(PROFILE, phase)
    for _ in range(30):
        guard.add_baseline([1.] * 6)
    return guard


class ContactTests(unittest.TestCase):
    def test_only_measured_support_surface_is_excluded(self):
        points = np.array([[.5, .5, 0.], [.5, .5, .003], [.5, .5, .02], [.5, .5, -.03]])
        frame = SimpleNamespace(camera='test', depth=np.ones((1, 4)), age_s=0.)
        arm = SimpleNamespace(gripper=lambda: 0.)
        with patch.object(objects, 'find', return_value={'found': []}), \
             patch.object(vision, 'table_plane', return_value={'normal': [0, 0, 1], 'offset_m': 0.}), \
             patch.object(vision, 'backproject', side_effect=lambda frame, rows, cols: points[cols]), \
             patch.object(vision, 'to_robot', side_effect=lambda camera, values: values), \
             patch.object(clearance, 'link6_pose', return_value=(np.eye(3), np.zeros(3))), \
             patch.object(clearance, '_arm_segments', return_value=[]):
            ordinary = clearance.obstacles(arm, 'test', frame=frame)
            contact = clearance.obstacles(arm, 'test', frame=frame, allow_table_contact=True)
        np.testing.assert_allclose(ordinary['points'], points)
        np.testing.assert_allclose(contact['points'], points[2:])
        self.assertEqual(contact['table_contact']['excluded_depth_pixels'], 2)

    def test_normal_gravity_load_and_recorded_motion_variation_pass(self):
        guard = ready()
        for _ in range(60):
            guard.observe([1.3] * 6)
        self.assertIsNone(guard.fault)

    def test_sustained_load_rise_stops_including_during_closure(self):
        for phase in ['descend', 'close', 'retreat']:
            guard = ready(phase)
            guard.observe([1.5] * 6)
            guard.observe([1.5] * 6)
            with self.assertRaisesRegex(RuntimeError, 'not evidence of a grasp'):
                guard.observe([1.5] * 6)
            with self.assertRaises(RuntimeError):
                guard.observe([1.] * 6)

    def test_one_noisy_sample_does_not_stop(self):
        guard = ready()
        guard.observe([1.5] * 6)
        guard.observe([1.] * 6)
        self.assertEqual(guard.strikes, 0)

    def test_bad_feedback_and_missing_baseline_refuse(self):
        guard = LoadRiseGuard(PROFILE, 'descend')
        with self.assertRaises(RuntimeError):
            guard.observe([1.] * 6)
        with self.assertRaises(RuntimeError):
            ready().observe([float('nan')] * 6)
        with self.assertRaises(RuntimeError):
            guard.add_baseline([5.] * 6)

    def test_absolute_limit_is_retained_even_with_large_normal_variation(self):
        profile = {'limits': {'torque_Nm': [2.] * 6},
                   'torque_headroom': {'rise_above_hold_Nm_p99': [2.] * 6}}
        guard = LoadRiseGuard(profile, 'descend')
        for _ in range(30):
            guard.add_baseline([1.] * 6)
        guard.observe([2.1] * 6)
        guard.observe([2.1] * 6)
        with self.assertRaises(RuntimeError):
            guard.observe([2.1] * 6)

    def test_executor_monitor_uses_recorded_feedback_without_replacing_loop(self):
        class Base:
            def __init__(self):
                self.records = []
            def record(self, **data):
                self.records.append(data)
        guard = LoadRiseGuard(PROFILE, 'retreat')
        executor = monitored_executor(Base, guard)()
        for _ in range(30):
            executor.record(phase='baseline', torque_Nm=[1.] * 6)
        for _ in range(2):
            executor.record(phase='step', torque_Nm=[1.5] * 6)
        with self.assertRaises(RuntimeError):
            executor.record(phase='step', torque_Nm=[1.5] * 6)
        self.assertEqual(len(executor.records), 33)

    def test_load_stop_during_close_freezes_fingers_and_holds_arm(self):
        from hub.motion import Arm
        arm = object.__new__(Arm)        # a bare instance: Arm.__new__ now picks the arm's driver by name
        arm.profile = PROFILE
        arm.side = 'right'
        arm.rpc = SimpleNamespace(set_right_joint_target=Mock(return_value=True))
        arm.q = lambda: np.zeros(6)
        arm.gripper = lambda: .7
        arm.torque = lambda: np.full(6, 1.5)
        arm.hold = Mock()
        arm._contact_load_guard = ready('close')
        with patch('hub.motion.time.sleep'), self.assertRaisesRegex(RuntimeError, 'Contact-load stop'):
            arm.grip(0.)
        self.assertEqual(arm.rpc.set_right_joint_target.call_args.kwargs['gripper_target'], .7)
        arm.hold.assert_called_once()


if __name__ == '__main__':
    unittest.main()
