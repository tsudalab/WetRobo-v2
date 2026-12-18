"""Robot-free contracts for landmark composition, created 2026-10-24."""
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch
import sys

import move_and_plan_grasp as api
sys.path.insert(0, str(Path(__file__).resolve().parents[3]/'experiments/bottle_to_front'))
from plan_from_landmark import validate_measurement


class LandmarkTests(unittest.TestCase):
    def run_case(self, *, execute=True, candidates=True, failure=None, reached=True,
                 interrupted=False, stale_after_plan=False):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)/'run'
            measurement = dict(usable_candidate=True, point_robot_m=[.1, .2, .3],
                views=[dict(frame_s=time.time())])
            planned = dict(measurement=measurement,
                candidate_paths=[str(output/'planning/candidate0.json')] if candidates else [],
                candidates=[dict(plan=dict(valid=True))] if candidates else [],
                images=[dict(path='/target.png', url='http://lab/target.png')])
            planner = Mock(return_value=planned)
            moved = dict(motion_commanded=execute, hold_completed_s=time.time(),
                after=dict(q_rad=[1, 2, 3]), result=dict(within_tolerance=reached),
                multiview=dict(snapshot=dict(image='/scene.png', url='http://lab/scene.png')))
            if interrupted:
                moved['error'] = 'native tracking stop'
            mover = Mock(return_value=moved)
            if failure:
                def fail(**kw):
                    if failure != 'no_receipt':
                        kw['output'].mkdir()
                        (kw['output']/'report.json').write_text(json.dumps(moved))
                    raise RuntimeError('capture failed')
                mover.side_effect = fail
            validator = Mock(side_effect=ValueError('stale')) if stale_after_plan else validate_measurement
            with patch.object(api, '_landmark_apis', return_value=(planner, mover, validator)):
                r = api.plan_landmark_and_move(session=dict(hub_root=tmp, arm='other_arm',
                    camera='other_camera', keep_axis=True), measurement='fresh.json',
                    output=output, authorization='Reviewed scene', motion_phase='empty_free',
                    lifts=[.04, 0], tilts=[0, 20], yaws=[10], execute=execute,
                    max_measurement_age_s=90.)
            self.assertEqual(r, json.loads((output/'result.json').read_text()))
            return r, planner, mover

    def test_handoff_and_parameters(self):
        r, planner, mover = self.run_case()
        self.assertEqual(r['status'], 'needs_image_review')
        self.assertEqual(mover.call_args.kwargs['candidate'], planner.call_args.kwargs['output']/'candidate0.json')
        self.assertEqual(planner.call_args.kwargs['lifts'], [.04, 0])
        self.assertEqual(planner.call_args.kwargs['tilts'], [0, 20])
        self.assertEqual(planner.call_args.kwargs['yaws'], [10])
        self.assertEqual(planner.call_args.kwargs['max_measurement_age_s'], 90.)
        self.assertEqual(mover.call_args.kwargs['arm'], 'other_arm')
        self.assertEqual(mover.call_args.kwargs['camera'], 'other_camera')
        self.assertEqual(mover.call_args.kwargs['motion_phase'], 'empty_free')
        self.assertEqual(len(r['images']), 2)
        self.assertEqual(planner.call_count, 1)
        self.assertEqual(mover.call_count, 1)

    def test_rejection_and_expired_measurement_never_dispatch(self):
        for kw in (dict(candidates=False), dict(stale_after_plan=True)):
            r, _, mover = self.run_case(**kw)
            mover.assert_not_called()
            self.assertFalse(r['motion_commanded'])

    def test_preview_propagates_no_execute(self):
        r, _, mover = self.run_case(execute=False)
        self.assertEqual(r['status'], 'preview_only')
        self.assertFalse(mover.call_args.kwargs['execute'])

    def test_underreach_and_guard_stop_are_not_success(self):
        r, _, _ = self.run_case(reached=False)
        self.assertEqual(r['status'], 'goal_unconfirmed')
        r, _, mover = self.run_case(interrupted=True)
        self.assertEqual(r['status'], 'interrupted')
        self.assertEqual(mover.call_count, 1)

    def test_capture_failure_preserves_motion_receipt(self):
        r, _, mover = self.run_case(failure='with_receipt')
        self.assertEqual(r['status'], 'movement_error')
        self.assertTrue(r['motion_commanded'])
        self.assertEqual(r['stages']['movement']['report']['after']['q_rad'], [1, 2, 3])
        self.assertEqual(mover.call_count, 1)

    def test_missing_receipt_does_not_claim_no_motion(self):
        r, _, mover = self.run_case(failure='no_receipt')
        self.assertTrue(r['motion_outcome_unknown'])
        self.assertEqual(mover.call_count, 1)

    def test_measurement_contract(self):
        valid = dict(usable_candidate=True, point_robot_m=[0, 0, 0], views=[dict(frame_s=100.)])
        validate_measurement(valid, now_s=110.)
        for kwargs in (dict(now_s=99.), dict(now_s=221.), dict(now_s=110., max_age_s=-1.),
                       dict(now_s=110., max_age_s=float('inf'))):
            with self.assertRaises(ValueError):
                validate_measurement(valid, **kwargs)
        for changed in (dict(usable_candidate=False), dict(views=[]),
                        dict(point_robot_m=[0, float('nan'), 0])):
            with self.assertRaises(ValueError):
                validate_measurement(dict(valid, **changed), now_s=110.)

    def test_existing_output_is_never_reused(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(api, '_landmark_apis') as load:
            planner, mover = Mock(), Mock()
            load.return_value = (planner, mover, validate_measurement)
            with self.assertRaises(FileExistsError):
                api.plan_landmark_and_move(session={}, measurement='unused', output=tmp,
                    authorization='review', motion_phase='approach')
            planner.assert_not_called()
            mover.assert_not_called()

    def test_preview_refusal_and_image_strings(self):
        self.assertEqual(api._movement_verdict(dict(motion_commanded=False,
            path=dict(ok=False)), False), 'rejected')
        self.assertEqual(api._images(dict(images=['/raw.png', '/raw.png'])),
            [dict(path='/raw.png', url=None)])


if __name__ == '__main__':
    unittest.main()
