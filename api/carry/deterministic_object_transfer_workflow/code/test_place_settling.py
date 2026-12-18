"""Exercise actual place.main with a fake hub; no hardware, 2026-10-13.

These tests check the placement dispatch boundary and cleanup evidence path.
They do not test robot tracking, calibrated geometry, or physical support.
"""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

import numpy as np
import place


class PlaceSettlingTests(unittest.TestCase):
    def run_case(self, *, q_drift=.002, jaw_drift=.001, aperture_drift=.005,
                 reviewed=True, review_error=False, operation_status='contact_not_detected',
                 initial_height=.035, progress_fraction=1., native_error=False):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            lift_path, carry_path, obs_path, views_path = [root / name for name in
                ('lift.json', 'carry.json', 'observation.json', 'views.json')]
            jaw = np.array([0., 0., initial_height])
            q = np.array([q_drift, 0., 0., 0., 0., 0.])
            grip = .3 + aperture_drift
            commands = []
            arm = types.SimpleNamespace(name='fixture-arm', profile={'frame': {'vertical_m': [0., 0., 1.]}},
                q=lambda: q.copy(), gripper=lambda: grip,
                state=lambda: {'arm': 'fixture-arm', 'q_rad': q.tolist(), 'gripper_ratio': grip})

            def descent(distance, camera, **kwargs):
                commands.append({'distance': distance, 'camera': camera, 'kwargs': kwargs})
                if native_error:
                    raise RuntimeError('Synthetic native tracking fault')
                # A load event stops early, leaving enough height for a second
                # descent if the production loop incorrectly ignored the event.
                jaw[2] -= distance*progress_fraction if operation_status == 'contact_not_detected' else .005
                return {'status': operation_status}

            arm.descend_until_contact = descent
            arm.plan_contact_descent = descent
            obs_path.write_text(json.dumps({'camera': 'fixture-camera', 'object': 'fixture-object'}))
            lift_path.write_text(json.dumps({'before': {'arm': 'fixture-arm'},
                                            'jaw_before': {'jaw_point_m': [0., 0., 0.]}}))
            carry_path.write_text(json.dumps({'dispatch_attempted': True, 'lift_report': str(lift_path),
                'payload_assumptions': {'source_observation': str(obs_path)},
                'after': {'q_rad': [0.]*6, 'gripper_ratio': .3},
                'jaw_after': {'jaw_point_m': [jaw_drift, 0., initial_height]}}))
            views_path.write_text('{}')
            review = Mock(return_value={'kind': 'synthetic_review_validation'})
            if review_error:
                review.side_effect = ValueError('Synthetic stale reviewed views')
            capture = Mock(return_value={'frame_unix_s': 10., 'synthetic': True})

            def attach(report, current_arm, get_image):
                report['after'] = current_arm.state()
                report['image_after'] = get_image()
                report['settled_observation'] = {'settled': True, 'synthetic': True}

            hub = types.ModuleType('hub')
            clearance = types.ModuleType('hub.clearance')
            clearance.jaw_point = lambda current_arm: {'jaw_point_m': jaw.tolist()}
            hub.clearance = clearance
            motion = types.ModuleType('hub.motion'); motion.Arm = lambda name: arm
            finish = types.ModuleType('finish_grasp'); finish.capture = capture; finish.validate_review = review
            settled = types.ModuleType('settled_observation'); settled.attach_settled_observation = attach
            modules = {'hub': hub, 'hub.clearance': clearance, 'hub.motion': motion,
                       'finish_grasp': finish, 'settled_observation': settled}
            argv = ['place.py', '--hub-root', str(root), '--lift-report', str(lift_path),
                    '--carry-report', str(carry_path), '--output', str(root / 'result'), '--execute']
            if reviewed:
                argv += ['--settled-carry-views', str(views_path)]
            exit_code = 0
            with patch.dict(sys.modules, modules), patch.object(sys, 'argv', argv), redirect_stdout(io.StringIO()):
                try:
                    place.main()
                except SystemExit as exc:
                    exit_code = exc.code
            return json.loads((root / 'result/report.json').read_text()), commands, review.call_count, exit_code

    def test_small_reviewed_settling_replans_once_from_current_pose(self):
        report, commands, reviews, code = self.run_case()
        self.assertEqual(code, 0)
        self.assertEqual(reviews, 1)
        self.assertEqual(len(commands), 1)
        self.assertAlmostEqual(commands[0]['distance'], .035)
        self.assertIn('settled_carry_reconciliation', report)
        self.assertEqual(report['settled_carry_reconciliation']['policy_bounds'],
                         {'q_rad': .005, 'jaw_m': .003, 'aperture_ratio': .01})
        self.assertTrue(report['settled_observation']['settled'])

    def test_changed_pose_without_review_cannot_descend(self):
        report, commands, reviews, code = self.run_case(reviewed=False)
        self.assertEqual(code, 1)
        self.assertFalse(report['dispatch_attempted'])
        self.assertEqual(commands, [])
        self.assertEqual(reviews, 0)

    def test_each_reconciliation_bound_blocks_before_dispatch(self):
        for inputs in ({'q_drift': .0051}, {'jaw_drift': .0031}, {'aperture_drift': .0101}):
            with self.subTest(inputs=inputs):
                report, commands, _, code = self.run_case(**inputs)
                self.assertEqual(code, 1)
                self.assertIn('exceeds bounded reconciliation', report['error'])
                self.assertFalse(report['dispatch_attempted'])
                self.assertEqual(commands, [])

    def test_stale_review_cannot_authorize_reconciliation(self):
        report, commands, _, code = self.run_case(review_error=True)
        self.assertEqual(code, 1)
        self.assertIn('stale', report['error'])
        self.assertFalse(report['dispatch_attempted'])
        self.assertEqual(commands, [])

    def test_aperture_change_refused_even_when_joints_did_not_drift(self):
        report, commands, reviews, code = self.run_case(q_drift=0., aperture_drift=.0101)
        self.assertEqual(code, 1)
        self.assertIn('aperture change', report['error'])
        self.assertFalse(report['dispatch_attempted'])
        self.assertEqual(commands, [])
        self.assertEqual(reviews, 0)

    def test_nonfinite_feedback_refused_before_dispatch(self):
        for inputs in ({'q_drift': float('nan')}, {'aperture_drift': float('nan')},
                       {'jaw_drift': float('nan')}):
            with self.subTest(inputs=inputs):
                report, commands, _, code = self.run_case(**inputs)
                self.assertEqual(code, 1)
                self.assertFalse(report['dispatch_attempted'])
                self.assertEqual(commands, [])

    def test_load_event_never_causes_second_descent_or_release(self):
        report, commands, _, code = self.run_case(operation_status='load_event_unclassified')
        self.assertEqual(code, 0)
        self.assertEqual(len(commands), 1)
        self.assertEqual(report['operation']['status'], 'load_event_unclassified')
        self.assertNotIn('gripper_result', report)

    def test_high_lift_recomputes_remainder_from_measured_progress(self):
        report, commands, _, code = self.run_case(initial_height=.1068,progress_fraction=.9)
        self.assertEqual(code,0)
        self.assertEqual(len(commands),3)
        np.testing.assert_allclose([c['distance'] for c in commands],[.04,.04,.0348],atol=1e-10)
        self.assertAlmostEqual(report['remaining_height_above_episode_grasp_m'],.00348)
        self.assertEqual(report['descent_stop_reason'],'remaining_height_within_bound')
        self.assertEqual(len(report['operation_feedback']),3)
        self.assertFalse(report['support_confirmed'])

    def test_segment_budget_exhausted_with_large_undershoot_never_repeats(self):
        report, commands, _, code = self.run_case(initial_height=.15,progress_fraction=.25)
        self.assertEqual(code,0)
        self.assertEqual(len(commands),4)
        self.assertTrue(all(c['distance']<=.04 for c in commands))
        self.assertAlmostEqual(report['remaining_height_above_episode_grasp_m'],.11)
        self.assertEqual(report['descent_stop_reason'],'segment_budget_exhausted')
        self.assertFalse(report['support_confirmed'])

    def test_excess_height_and_no_progress_refuse_without_extra_commands(self):
        report,commands,_,code=self.run_case(initial_height=.1501)
        self.assertEqual(code,1);self.assertEqual(commands,[])
        report,commands,_,code=self.run_case(initial_height=.1068,progress_fraction=0)
        self.assertEqual(code,1);self.assertEqual(len(commands),1)
        self.assertIn('No measured downward progress',report['error'])

    def test_high_lift_load_or_fault_stops_after_one_native_call(self):
        for options in ({'operation_status':'load_event_unclassified'},{'native_error':True}):
            report,commands,_,code=self.run_case(initial_height=.1068,**options)
            self.assertEqual(len(commands),1)
            self.assertIn('settled_observation',report)
            self.assertNotIn('gripper_result',report)


if __name__ == '__main__':
    unittest.main()
