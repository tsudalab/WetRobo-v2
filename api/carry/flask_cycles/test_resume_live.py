"""Synthetic resume reservation/stop tests, 2026-10-13; no robot actions.

Mock dispatch tests only bridge persistence and concurrency, never native motion
guards or visual truth. Actual native scripts retain their own preflight.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import resume_live


class ResumeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.task = {'object_id': 'synthetic-flask', 'relative_delta_robot_m': [.05, 0., 0.]}
        self.config = {'hub_root': 'synthetic-hub', 'arm': 'synthetic-arm',
                       'camera': 'synthetic-camera', 'task': copy.deepcopy(self.task)}
        self.lift_path = self.folder / 'synthetic-lift.json'
        self.lift_native = {'before': {'arm': 'synthetic-arm'}, 'synthetic_fixture': True}
        self.lift_path.write_text(json.dumps(self.lift_native))
        self.inputs = {'lift_report': str(self.lift_path), 'direction': [1., 0., 0.], 'distance_m': .05}
        self.state = {'status': 'running', 'phase': 'carry', 'leg': 0,
            'profile': {'vertical_robot': [0., 0., 1.], 'physical_arm': 'synthetic-arm',
                        'metric_camera': 'synthetic-camera', 'owner': 'synthetic-owner'},
            'task': copy.deepcopy(self.task),
            'pending': {'id': 'synthetic-carry', 'status': 'prepared', 'phase': 'carry',
                        'calibration_id': 'synthetic-calibration'},
            'interventions': [{'fresh_observation': {}}],
            'history': [self.imported('lift', self.lift_path, self.lift_native)]}
        self._save(self.state)
        self.current = {'calibration': {'id': 'synthetic-calibration'},
            'review_continuity': {'scene_unchanged': True},
            'stop_requested': False, 'native_views_report': 'synthetic-views.json',
            'measured_state_sha256': 'synthetic-state-hash', 'frames': []}
        self.dispatched = []
        self.stop_on_place = False
        self.fail_place = False
        self.receipt_status = 'primitive_failed'
        self.entered, self.release = threading.Event(), threading.Event()
        self.block_observer = False

    def imported(self, phase, path, native):
        return {'action': {'phase': phase, 'leg': 0},
            'imported_from_completed_native_primitive': True,
            'receipt': {'status': 'completed', 'native_report': native,
                        'source': {'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}}}

    def _save(self, state):
        (self.folder/'state.json').write_text(json.dumps(state))

    def _load(self):
        return json.loads((self.folder/'state.json').read_text())

    def patches(self):
        case = self

        class Observer:
            def __init__(self, *args, **kwargs):
                pass

            def observe_after_review(self, packet):
                if case.block_observer:
                    case.entered.set()
                    if not case.release.wait(5):
                        raise RuntimeError('Synthetic test barrier timed out')
                return copy.deepcopy(case.current)

            def observe(self):
                current = copy.deepcopy(case.current)
                current['stop_requested'] = case.stop_on_place
                return current

        def prepare(config, phase, key, **inputs):
            return self.folder/(phase+'.plan.json')

        def execute(plan):
            phase = plan.name.split('.')[0]
            self.dispatched.append(phase)
            if phase == 'place' and self.fail_place:
                raise RuntimeError('Synthetic lost placement outcome')
            return {'status': self.receipt_status,
                    'primitive_reports': [{'path': str(self.folder/(phase+'.json'))}]}

        stack = ExitStack()
        stack.enter_context(patch.object(resume_live, 'LiveObserver', Observer))
        stack.enter_context(patch.object(resume_live, 'evidence_error', return_value=None))
        stack.enter_context(patch.object(resume_live, 'prepare_action', side_effect=prepare))
        stack.enter_context(patch.object(resume_live, 'execute_prepared', side_effect=execute))
        return stack

    def run_resume(self, place=False):
        return resume_live.resume(self.folder, self.config, self.inputs, place_after_carry=place)

    def test_failed_or_unknown_dispatch_is_not_retried(self):
        with self.patches():
            self.run_resume()
            with self.assertRaises(ValueError):
                self.run_resume()
        self.assertEqual(self.dispatched, ['carry'])
        self.assertEqual(self._load()['pending']['status'], 'claimed')

    def test_stop_persists_terminal_before_dispatch(self):
        self.current['stop_requested'] = True
        with self.patches():
            with self.assertRaisesRegex(ValueError, 'final'):
                self.run_resume()
            self.current['stop_requested'] = False
            with self.assertRaises(ValueError):
                self.run_resume()
        self.assertEqual(self._load()['status'], 'stopped')
        self.assertEqual(self.dispatched, [])

    def test_concurrent_resume_cannot_read_and_claim_same_prepared_action(self):
        self.block_observer = True
        with self.patches(), ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self.run_resume)
            try:
                self.assertTrue(self.entered.wait(5))
                with self.assertRaisesRegex(RuntimeError, 'Another resume'):
                    self.run_resume()
            finally:
                self.release.set()
            future.result(timeout=5)
        self.assertEqual(self.dispatched, ['carry'])

    def test_stop_between_carry_and_place_prevents_placement(self):
        self.receipt_status = 'primitive_completed'; self.stop_on_place = True
        with self.patches():
            with self.assertRaisesRegex(ValueError, 'final'):
                self.run_resume(place=True)
        self.assertEqual(self.dispatched, ['carry'])
        self.assertEqual(self._load()['status'], 'stopped')

    def test_lost_placement_outcome_leaves_named_claim_and_no_retry(self):
        self.receipt_status = 'primitive_completed'; self.fail_place = True
        with self.patches():
            with self.assertRaisesRegex(RuntimeError, 'lost placement'):
                self.run_resume(place=True)
            with self.assertRaises(ValueError):
                self.run_resume(place=True)
        state = self._load()
        self.assertEqual(self.dispatched, ['carry', 'place'])
        self.assertEqual(state['pending']['phase'], 'place')
        self.assertEqual(state['pending']['status'], 'claimed')
        self.assertEqual(state['placement_pending']['status'], 'reserved_outcome_unknown')

    def test_completed_placement_requires_independent_visual_support(self):
        self.receipt_status = 'primitive_completed'
        with self.patches():
            result = self.run_resume(place=True)
        state = self._load()
        self.assertEqual(result['placement_status'], 'primitive_completed')
        self.assertEqual(state['placement_pending']['status'], 'primitive_completed')
        self.assertEqual(state['status'], 'checkpoint')
        self.assertTrue(state['checkpoint']['requires_reasoning'])
        self.assertNotIn('release', self.dispatched)

    def test_different_direction_distance_or_config_cannot_dispatch(self):
        invalid_inputs = [dict(self.inputs, direction=[-1., 0., 0.]),
                          dict(self.inputs, distance_m=.04),
                          dict(self.inputs, direction=[1., 0., .1]),
                          dict(self.inputs, direction=[float('nan'), 0., 0.])]
        for value in invalid_inputs:
            self.inputs = value
            with self.patches(), self.assertRaises(ValueError):
                self.run_resume()
        self.inputs = {'lift_report': str(self.lift_path), 'direction': [1., 0., 0.], 'distance_m': .05}
        self.config['task']['relative_delta_robot_m'] = [-.05, 0., 0.]
        with self.patches(), self.assertRaisesRegex(ValueError, 'reviewed signed'):
            self.run_resume()
        self.assertEqual(self.dispatched, [])
        self.assertEqual(self._load()['pending']['status'], 'prepared')

    def test_return_requires_explicit_matching_signed_task(self):
        self.inputs['direction'] = [-3., 0., 0.]
        self.state['leg'] = 1
        self.state['history'][0]['action']['leg'] = 1
        self.state['task']['relative_delta_robot_m'] = [-.05, 0., 0.]
        self.config['task']['relative_delta_robot_m'] = [-.05, 0., 0.]
        self._save(self.state)
        with self.patches():
            self.run_resume()
        self.assertEqual(self.dispatched, ['carry'])
        actual = self._load()['carry_intent_validation']['requested_delta_robot_m']
        for a, b in zip(actual, [-.05, 0., 0.]):
            self.assertAlmostEqual(a, b)

    def test_another_arm_camera_or_owner_cannot_consume_reviewed_request(self):
        original = copy.deepcopy(self.config)
        for field, value in (('arm', 'another-arm'), ('camera', 'another-camera'),
                             ('owner', 'another-owner'), ('arm', None), ('camera', None)):
            with self.subTest(field=field, value=value):
                self.config = dict(original, **{field: value})
                with self.patches(), self.assertRaisesRegex(ValueError, 'reviewed runtime'):
                    self.run_resume()
                self.assertEqual(self._load()['pending']['status'], 'prepared')
        self.assertEqual(self.dispatched, [])

    def test_another_lift_episode_cannot_consume_review(self):
        alternate = self.folder / 'other-lift.json'
        alternate.write_text(json.dumps(self.lift_native))
        self.inputs['lift_report'] = str(alternate)
        with self.patches(), self.assertRaisesRegex(ValueError, 'reviewed native episode'):
            self.run_resume()
        self.assertEqual(self.dispatched, [])
        self.assertEqual(self._load()['pending']['status'], 'prepared')

    def test_changed_reviewed_source_cannot_dispatch(self):
        self.lift_path.write_text('{"modified": true}')
        with self.patches(), self.assertRaisesRegex(ValueError, 'source changed'):
            self.run_resume()
        self.assertEqual(self.dispatched, [])

    def test_release_bound_to_reviewed_placement_lift_and_carry(self):
        carry = self.folder / 'source-carry.json'; carry.write_text('{}')
        placed = self.folder / 'source-place.json'
        native = {'lift_report': str(self.lift_path), 'carry_report': str(carry)}
        placed.write_text(json.dumps(native))
        self.state['phase'] = 'release'; self.state['pending']['phase'] = 'release'
        self.state['history'] = [self.imported('place', placed, native)]
        self._save(self.state)
        self.inputs = {'return_report': str(placed), 'lift_report': str(self.lift_path), 'carry_report': str(carry)}
        original = dict(self.inputs)
        alternate = self.folder / 'other-source.json'; alternate.write_text('{}')
        for key in original:
            self.inputs = dict(original, **{key: str(alternate)})
            with self.patches(), self.assertRaisesRegex(ValueError, 'reviewed native episode'):
                self.run_resume()
        self.assertEqual(self.dispatched, [])
        self.inputs = original
        with self.patches():
            self.run_resume()
        self.assertEqual(self.dispatched, ['release'])


if __name__ == '__main__':
    unittest.main()
