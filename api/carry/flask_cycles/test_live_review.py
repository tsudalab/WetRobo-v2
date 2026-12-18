"""Synthetic tests of native-evidence handoff; no hardware or real LLM, 2026-10-13."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import live_review
from test_workflow import FixtureAdapter, PROFILE, TASK
from test_intervention import review


class Observer(FixtureAdapter):
    def observe(self, receipt=None, **kwargs):
        result = super().observe(receipt)
        result['measured_state']['q_rad'][0] += getattr(self, 'settling_rad', 0)
        result['measured_state']['gripper_ratio'] += getattr(self, 'aperture_drift', 0)
        result['measured_state_sha256'] = live_review.digest(result['measured_state'])
        result['capture'] = {'stationary': True}
        return result

    def reconciliation_evidence(self, reference, observation):
        return {'reference_state_sha256': live_review.digest(reference),
            'current_state_sha256': observation['measured_state_sha256'],
            'hardware_motion': False, 'fresh_images_stationary': getattr(self, 'images_stationary', True),
            'reference_fk': {'jaw_m': [0., 0., 0.], 'flange_m': [0., 0., 0.]},
            'current_fk': {'jaw_m': [getattr(self, 'fk_shift_m', .0004), 0., 0.],
                           'flange_m': [0., 0., 0.]},
            'method': 'Synthetic FK fixture; not physical metrology'}

    def observe_after_review(self, packet):
        fresh = self.observe()
        fresh['review_continuity'] = {'request_id': packet['id'], 'scene_unchanged': True,
            'method': 'SYNTHETIC continuity', 'evidence_frame_keys': fresh['publication']['frame_keys']}
        return fresh


class LiveReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.observer = Observer(self.root)
        self.before = self.observer.observe()
        state = dict(self.before['measured_state'], arm='fixture_arm')
        self.native = {'dispatch_attempted': True, 'before': state, 'after': state,
            'path': {'ok': True}, 'sweep': {'ok': True}, 'pose': {'valid': True},
            'motion': {'measured': 'SYNTHETIC'}, 'measured_jaw_retreat': {'vertical_m': .04},
            'image_before': {'frame_unix_s': self.observer.now+.02},
            'image_after': {'frame_unix_s': self.observer.now+.06}}
        self.path = self.root / 'primitive.json'
        self.path.write_text(json.dumps(self.native))
        self.config = {'hub_root': str(self.root), 'profile': dict(PROFILE,
            review_q_tolerance_rad=.0015, review_gripper_tolerance_ratio=.01,
            reasoning_max_age_s=120), 'task': TASK}
        self.folder = self.root / 'handoff'

    def create(self):
        with patch.object(live_review.time, 'time', self.observer.clock):
            return live_review.create_request(self.config, 'verify_lift', self.path,
                self.before, self.folder, observer=self.observer)

    def test_actual_report_import_then_named_carry(self):
        packet = self.create()
        state = json.loads((self.folder / 'state.json').read_text())
        self.assertTrue(state['earlier_phases_outside_coordinator'])
        self.assertEqual(len(state['history']), 2)
        self.assertEqual(state['history'][0]['receipt']['native_report'], self.native)
        self.assertNotIn('audit', state['history'][0]['receipt'])
        with patch.object(live_review.time, 'time', self.observer.clock):
            next_action = live_review.apply_decision(self.folder, review(packet), self.observer)
        self.assertEqual(next_action['action']['phase'], 'carry')
        self.assertFalse(next_action['action']['hardware_authorized'])
        self.assertFalse(next_action['hardware_actions'])
        with self.assertRaises(ValueError):
            live_review.apply_decision(self.folder, review(packet), self.observer)

    def test_missing_native_audit_cannot_seed(self):
        self.native.pop('sweep')
        self.path.write_text(json.dumps(self.native))
        with self.assertRaisesRegex(ValueError, 'path/sweep'):
            self.create()

    def test_changed_arm_pose_blocks_import(self):
        self.before = copy.deepcopy(self.before)
        self.before['measured_state']['q_rad'][0] = .5
        self.before['measured_state_sha256'] = live_review.digest(self.before['measured_state'])
        with self.assertRaisesRegex(ValueError, 'pose'):
            self.create()

    def test_ambiguous_llm_does_not_reenter(self):
        packet = self.create()
        decision = review(packet)
        decision['visible_evidence']['ambiguous'] = True
        with patch.object(live_review.time, 'time', self.observer.clock):
            with self.assertRaises(ValueError):
                live_review.apply_decision(self.folder, decision, self.observer)
        self.assertFalse((self.folder / 'next_action.json').exists())
        self.assertTrue((self.folder / 'review_rejection.json').exists())

    def test_old_same_pose_before_image_cannot_seed_review(self):
        self.before['frames'][0]['captured_at_s'] -= 121
        with self.assertRaisesRegex(ValueError, 'Before images are stale'):
            self.create()

    def test_image_taken_after_native_start_is_not_before_evidence(self):
        self.native['image_before']['frame_unix_s'] = self.observer.now-.01
        self.path.write_text(json.dumps(self.native))
        with self.assertRaisesRegex(ValueError, 'later than'):
            self.create()

    def test_current_image_must_follow_native_final_image(self):
        self.native['image_after']['frame_unix_s'] = self.observer.now+10
        self.path.write_text(json.dumps(self.native))
        with self.assertRaisesRegex(ValueError, 'follow the native'):
            self.create()

    def test_native_timestamp_absence_is_rejected(self):
        self.native.pop('image_before')
        self.path.write_text(json.dumps(self.native))
        with self.assertRaisesRegex(ValueError, 'ordered before/after'):
            self.create()

    def test_unbounded_age_policy_is_rejected(self):
        self.config['profile']['reasoning_max_age_s'] = 10000
        with self.assertRaisesRegex(ValueError, 'within 120'):
            self.create()

    def test_33_second_before_gap_is_allowed_by_explicit_policy(self):
        self.before['frames'][0]['captured_at_s'] -= 33
        self.create()
        state = json.loads((self.folder/'state.json').read_text())
        self.assertAlmostEqual(state['native_image_time_binding']['oldest_before_gap_s'], 33.02)

    def enable_cleanup(self):
        self.config['post_cleanup_reconciliation'] = {'q_rad': .005, 'jaw_m': .003, 'aperture_ratio': .01}
        self.observer.settling_rad = .002

    def test_cleanup_opt_in_preserves_both_measured_states_and_fresh_geometry(self):
        self.enable_cleanup()
        self.create()
        state = json.loads((self.folder/'state.json').read_text())
        record = state['post_cleanup_reconciliation']
        self.assertEqual(record['native_after_preserved']['q_rad'][0], 0.)
        self.assertEqual(record['fresh_measured_state']['q_rad'][0], .002)
        self.assertAlmostEqual(record['fk_change_m']['jaw_m'], .0004)
        self.assertEqual(state['status'], 'checkpoint')

    def test_cleanup_cannot_pass_without_explicit_policy(self):
        self.observer.settling_rad = .002
        with self.assertRaisesRegex(ValueError, 'pose'):
            self.create()

    def test_cleanup_q_limit_cannot_be_waived_by_small_fk(self):
        self.enable_cleanup(); self.observer.settling_rad = .006
        with self.assertRaisesRegex(ValueError, 'Bounded cleanup'):
            self.create()

    def test_cleanup_fk_limit_cannot_be_waived_by_small_q(self):
        self.enable_cleanup(); self.observer.fk_shift_m = .0031
        with self.assertRaisesRegex(ValueError, 'FK/jaw'):
            self.create()

    def test_cleanup_changed_images_do_not_pass(self):
        self.enable_cleanup(); self.observer.images_stationary = False
        with self.assertRaisesRegex(ValueError, 'stationary RGB'):
            self.create()

    def test_cleanup_aperture_limit_cannot_be_waived(self):
        self.enable_cleanup(); self.observer.aperture_drift = .02
        with self.assertRaisesRegex(ValueError, 'aperture'):
            self.create()

    def enable_current_hold(self):
        self.observer.settling_rad = .007
        self.config['current_hold_reassessment'] = {'actor': 'SYNTHETIC root',
            'reason': 'SYNTHETIC current held-body review', 'held_payload_continuity_confirmed': True,
            'native_report_digest': live_review.digest(self.native),
            'q_rad': .01, 'jaw_m': .003, 'aperture_ratio': .01}

    def test_named_current_hold_keeps_native_history_and_ordinary_tolerance(self):
        self.enable_current_hold(); self.create()
        state = json.loads((self.folder/'state.json').read_text())
        self.assertEqual(state['current_hold_reassessment']['native_after_preserved'], self.native['after'])
        self.assertEqual(state['profile']['review_q_tolerance_rad'], .0015)
        self.assertAlmostEqual(state['current_hold_reassessment']['fk_change_m']['jaw_m'], .0004)

    def test_current_hold_cannot_waive_jaw_limit_or_history_binding(self):
        self.enable_current_hold(); self.observer.fk_shift_m = .0031
        with self.assertRaisesRegex(ValueError, 'FK/jaw'):
            self.create()

    def test_support_execute_flag_without_measured_native_operation_is_rejected(self):
        fake = {'dispatch_attempted': True, 'operation': {'status': 'contact_not_detected'}}
        with self.assertRaisesRegex(ValueError, 'actually dispatched'):
            live_review._native_result('verify_support', fake, self.config['profile'])


if __name__ == '__main__':
    unittest.main()
