"""Pure synthetic polling tests, 2026-10-13; no hub imports or hardware reads."""
import unittest

from settled_observation import settled_observation


class Clock:
    def __init__(self):
        self.elapsed = 0.

    def monotonic(self):
        return self.elapsed

    def wall(self):
        return 1000.+self.elapsed

    def sleep(self, duration):
        self.elapsed += duration


class SettlingTests(unittest.TestCase):
    def run_fixture(self, positions, *, stale_image=False, drifting=False, camera_error=False):
        clock = Clock()
        reads = []
        def state():
            q = .003*len(reads) if drifting else positions[min(len(reads), len(positions)-1)]
            value = {'q_rad': [q, 0., 0., 0., 0., 0.], 'gripper_ratio': .38}
            reads.append(value)
            return value
        def capture():
            if camera_error:
                raise RuntimeError('Synthetic camera unavailable')
            return {'frame_unix_s': 1000. if stale_image else clock.wall()-.01}
        result = settled_observation(state, capture, clock=clock.monotonic,
                                    wall_clock=clock.wall, sleep=clock.sleep)
        return result, clock

    def test_cleanup_drift_preserves_initial_and_samples_final_after_settling(self):
        result, clock = self.run_fixture([0., .0018, .0018, .0018])
        self.assertTrue(result['settled_observation']['settled'])
        self.assertEqual(result['after_at_executor_return']['q_rad'][0], 0.)
        self.assertEqual(result['after']['q_rad'][0], .0018)
        self.assertGreaterEqual(clock.elapsed, .6)
        self.assertGreater(result['image_after']['frame_unix_s'],
                           result['settled_observation']['settled_reading_at_s'])

    def test_movement_during_image_capture_forces_new_stable_bracket(self):
        result, clock = self.run_fixture([0., 0., .002, .002, .002])
        self.assertTrue(result['settled_observation']['settled'])
        self.assertEqual(result['after']['q_rad'][0], .002)
        self.assertGreaterEqual(clock.elapsed, .8)

    def test_no_open_ended_wait_for_continuously_drifting_state(self):
        result, clock = self.run_fixture([0.], drifting=True)
        self.assertFalse(result['settled_observation']['settled'])
        self.assertLessEqual(clock.elapsed, 2.)

    def test_old_broker_image_is_not_final_evidence(self):
        result, clock = self.run_fixture([0.], stale_image=True)
        self.assertFalse(result['post_action_frame_confirmed'])
        self.assertLessEqual(clock.elapsed, 2.)

    def test_camera_failure_keeps_measured_initial_and_latest_state(self):
        result, _ = self.run_fixture([0.], camera_error=True)
        self.assertFalse(result['settled_observation']['settled'])
        self.assertIn('camera unavailable', result['settled_observation']['error'])
        self.assertIsNotNone(result['after_at_executor_return'])
        self.assertIsNotNone(result['after'])


if __name__ == '__main__':
    unittest.main()
