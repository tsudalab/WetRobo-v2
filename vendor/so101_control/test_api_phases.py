"""High-level client phase tests: no hardware and no model calls."""
import unittest
from unittest.mock import Mock
from api_client import Arm


class PhaseTests(unittest.TestCase):
    def setUp(self):
        self.arm = Arm()
        self.arm.run = Mock(return_value={
            'id': 'test-job', 'status': 'review_required', 'elapsed_s': 1,
            'results': [{'op': 'grip', 'elapsed_s': 1,
                         'result': {'contact_candidate': False}}],
        })
        self.arm.observe = Mock(return_value={'overview': 'current.jpg', 'state': {}})

    def test_missing_contact_returns_picture_in_same_client_call(self):
        result = self.arm.grasp_lift(idempotency_key='grasp')
        steps = self.arm.run.call_args.args[0]
        self.assertTrue(steps[0]['require_contact'])
        self.assertEqual([s['op'] for s in steps], ['grip', 'move_by', 'observe'])
        self.assertEqual(result['overview'], 'current.jpg')
        self.assertFalse(result['object_lift_verified'])
        self.arm.observe.assert_called_once_with()
        self.arm.run.assert_called_once()  # No automatic physical retry.

    def test_approach_uses_one_pass_and_preserves_input(self):
        moves = [{'op': 'move_by', 'dx': .06}]
        self.arm.approach(moves, idempotency_key='approach')
        steps = self.arm.run.call_args.args[0]
        self.assertEqual(steps[1]['max_passes'], 1)
        self.assertEqual(steps[1]['tolerance_m'], .02)
        self.assertNotIn('max_passes', moves[0])
        self.assertEqual(steps[-1], {'op': 'observe'})

    def test_existing_final_observation_is_reused(self):
        self.arm.run.return_value.update(status='completed', results=[
            {'op': 'observe', 'elapsed_s': .2,
             'result': {'overview': 'batch.jpg', 'state': {}}}])
        result = self.arm.phase([], idempotency_key='observed')
        self.assertEqual(result['overview'], 'batch.jpg')
        self.arm.observe.assert_not_called()

    def test_invalid_phase_does_not_submit_opening(self):
        for moves in [[{'op': 'grip', 'percent': 0}],
                      [{'op': 'move_by', 'dx': .02, 'checkpoint': True}]]:
            with self.assertRaises(ValueError):
                self.arm.approach(moves, idempotency_key='bad')
        for distance in [0, -.02, .08, float('nan'), True]:
            with self.assertRaises(ValueError):
                self.arm.grasp_lift(idempotency_key='bad', lift_m=distance)
        self.arm.run.assert_not_called()

    def test_async_phase_does_not_capture_while_moving(self):
        self.arm.run.return_value = {'id': 'running', 'status': 'running'}
        result = self.arm.approach([], idempotency_key='async', wait=False)
        self.assertEqual(result['status'], 'running')
        self.arm.observe.assert_not_called()


if __name__ == '__main__':
    unittest.main()
