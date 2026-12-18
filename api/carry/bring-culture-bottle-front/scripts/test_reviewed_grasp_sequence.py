"""Test sequencing, evidence gates and crash/replay handling without an arm."""
import copy
from contextlib import ExitStack
import fcntl
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import reviewed_grasp_sequence as sequence


class SequenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.output = Path(self.tmp.name)/'trial'
        self.config = dict(hub_root=self.tmp.name, arm='other_arm', camera='side')
        self.state = dict(arm='other_arm', q_rad=[.2]*6, gripper_ratio=.99)
        self.move = dict(motion_commanded=True, hold_completed_s=time.time(),
                         after=self.state, multiview={'snapshot': 'http://lab/current.png'},
                         result={'within_tolerance': False, 'error_m': .003})
        self.report = dict(status='goal_unconfirmed', motion_commanded=True,
                           motion_outcome_unknown=False,
                           stages={'movement': {'report': self.move}})
        self.first = Mock(return_value=self.report)
        self.vertical = Mock(return_value=dict(status='needs_image_review',
            motion_commanded=True, motion_outcome_unknown=False,
            snapshot='http://lab/after.png', measured={'distance_m': .024}))
        stack = ExitStack()
        self.addCleanup(stack.close)
        for name in ('plan_landmark_and_move', 'capture_plan_and_approach', 'move_and_plan_grasp'):
            stack.enter_context(patch.object(sequence, name, self.first))
        stack.enter_context(patch.object(sequence, '_vertical_api', return_value=self.vertical))
        self.current = stack.enter_context(patch.object(sequence, '_state', return_value=self.state))

    def start(self, **kwargs):
        return sequence.reviewed_grasp_sequence(session=self.config, output=self.output,
            first=kwargs.pop('first', {'measurement': 'fresh.json', 'lifts': [.025],
                                      'motion_phase': 'approach', 'authorization': 'current image'}),
            execute=kwargs.pop('execute', True), **kwargs)

    def resume(self, result, **kwargs):
        return sequence.reviewed_grasp_sequence(output=self.output, resume=True, execute=True,
            vertical=kwargs.pop('vertical', {'distance_m': -.025, 'motion_phase': 'approach'}),
            scene_review=kwargs.pop('scene_review', 'Both moving pads and current target reviewed'),
            review_token=kwargs.pop('review_token', result.get('review_token')), **kwargs)

    def test_handoff_and_one_receipt_with_underreach_preserved(self):
        result = self.start()
        self.assertEqual(result['status'], 'awaiting_image_review')
        self.vertical.assert_not_called()
        self.assertEqual(self.first.call_args.kwargs['lifts'], [.025])
        result = self.resume(result)
        self.assertEqual(result['status'], 'needs_image_review')
        self.assertEqual(result['stages']['first']['report']['status'], 'goal_unconfirmed')
        self.assertEqual(result, json.loads((self.output/'result.json').read_text()))
        self.assertEqual(len(result['images']), 2)
        args = self.vertical.call_args.kwargs
        self.assertEqual(args['arm'], 'other_arm')
        self.assertEqual(args['camera'], 'head')
        self.assertEqual(args['distance_m'], -.025)
        self.assertEqual(args['output'], self.output/'vertical')
        self.assertTrue(args['execute'])
        self.first.assert_called_once(); self.vertical.assert_called_once()
        with self.assertRaises(ValueError): self.resume(result)
        self.vertical.assert_called_once()

    def test_alternative_first_sources(self):
        for source in ('selections', 'points'):
            with self.subTest(source=source):
                self.output = Path(self.tmp.name)/source
                self.start(first={source: 'fresh.json', 'authorization': 'review'})
                self.assertEqual(self.first.call_args.kwargs[source], 'fresh.json')

    def test_preview_cannot_continue_or_be_replayed(self):
        self.report.update(status='preview_only', motion_commanded=False)
        result = self.start(execute=False)
        self.assertEqual(result['status'], 'preview_only')
        with self.assertRaises(ValueError): self.resume(result, review_token='no-token')
        with self.assertRaises(FileExistsError): self.start()
        self.vertical.assert_not_called(); self.first.assert_called_once()

    def test_stops_rejections_and_unknowns_cannot_continue(self):
        for status in ('movement_error', 'interrupted', 'candidate_unavailable', 'outcome_unknown'):
            with self.subTest(status=status):
                self.output = Path(self.tmp.name)/status
                self.report['status'] = status
                result = self.start()
                with self.assertRaises(ValueError): self.resume(result, review_token='no-token')
        self.vertical.assert_not_called()

    def test_missing_settled_evidence_blocks_continuation(self):
        self.move.pop('hold_completed_s')
        result = self.start()
        self.assertEqual(result['status'], 'first_outcome_unresolved')
        self.assertTrue(result['motion_outcome_unknown'])

    def test_planning_images_cannot_replace_post_motion_images(self):
        self.move.pop('multiview')
        self.report['planning_image'] = 'http://lab/preview.png'
        result = self.start()
        self.assertEqual(result['status'], 'first_images_missing')
        with self.assertRaises(ValueError): self.resume(result)
        self.vertical.assert_not_called()

    def test_unknown_flag_blocks_even_apparently_successful_report(self):
        self.report['motion_outcome_unknown'] = True
        result = self.start()
        self.assertEqual(result['status'], 'first_outcome_unresolved')
        with self.assertRaises(ValueError): self.resume(result)
        self.vertical.assert_not_called()

    def test_real_first_signature_rejects_unknown_arguments_before_dispatch(self):
        from move_and_plan_grasp import plan_landmark_and_move
        with patch.object(sequence, 'plan_landmark_and_move', plan_landmark_and_move):
            with self.assertRaises(TypeError):
                self.start(first={'measurement': 'current.json', 'authorization': 'review',
                                  'motion_phase': 'approach', 'invalid_option': 1})
        self.assertFalse(self.output.exists())

    def test_stale_or_mismatched_review_does_not_dispatch(self):
        result = self.start()
        with self.assertRaises(ValueError): self.resume(result, review_token='old-review')
        with self.assertRaises(ValueError): self.resume(result, scene_review=' ')
        with patch.object(sequence.time, 'time', return_value=time.time()+121):
            with self.assertRaises(ValueError): self.resume(result)
        self.vertical.assert_not_called()

    def test_pose_aperture_identity_or_nonfinite_state_blocks_dispatch(self):
        result = self.start()
        for change in ({'q_rad': [.3]*6}, {'gripper_ratio': .5},
                       {'arm': 'wrong'}, {'q_rad': [float('nan')]*6}):
            self.current.return_value = dict(self.state, **change)
            with self.assertRaises(ValueError): self.resume(result)
        self.vertical.assert_not_called()

    def test_first_exception_persists_unknown_dispatch_and_is_not_retried(self):
        self.first.side_effect = RuntimeError('connection lost')
        result = self.start()
        self.assertEqual(result['status'], 'first_error')
        self.assertTrue(result['motion_outcome_unknown'])
        with self.assertRaises(FileExistsError): self.start()
        self.first.assert_called_once(); self.vertical.assert_not_called()

    def test_vertical_exception_preserves_lower_receipt_and_blocks_retry(self):
        def failure(**kwargs):
            kwargs['output'].mkdir()
            (kwargs['output']/'report.json').write_text(json.dumps({'motion_commanded': True}))
            raise RuntimeError('lost after dispatch')
        self.vertical.side_effect = failure
        result = self.resume(self.start())
        self.assertEqual(result['status'], 'vertical_error')
        self.assertTrue(result['motion_outcome_unknown'])
        self.assertTrue(result['stages']['vertical']['report']['motion_commanded'])
        with self.assertRaises(ValueError): self.resume(result)
        self.vertical.assert_called_once()

    def test_concurrent_resume_does_not_dispatch(self):
        result = self.start()
        with (self.output/'sequence.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(BlockingIOError): self.resume(result)
        self.vertical.assert_not_called()

    def test_changed_receipt_or_overriding_setup_is_refused(self):
        result = self.start()
        tampered = copy.deepcopy(result)
        tampered['stages']['first']['report']['status'] = 'needs_image_review'
        (self.output/'result.json').write_text(json.dumps(tampered))
        with self.assertRaises(ValueError): self.resume(result)
        (self.output/'result.json').write_text(json.dumps(result))
        with self.assertRaises(ValueError):
            self.resume(result, vertical={'distance_m': .02, 'motion_phase': 'payload', 'arm': 'other'})
        self.vertical.assert_not_called()

    def test_thresholds_and_duplicate_inputs_fail_before_dispatch(self):
        for value in (float('nan'), float('inf'), 0, -1):
            with self.assertRaises(ValueError): self.start(max_review_age_s=value)
        with self.assertRaises(ValueError): self.start(first={'measurement': 'a', 'selections': 'b'})
        with self.assertRaises(ValueError): self.start(first={'measurement': 'a', 'execute': True})
        self.first.assert_not_called()


if __name__ == '__main__':
    unittest.main()
