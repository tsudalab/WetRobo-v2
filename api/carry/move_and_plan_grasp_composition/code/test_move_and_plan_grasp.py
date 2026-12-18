"""Exercise composition, interruption and durable receipts without robot motion."""
import json
from pathlib import Path
import tempfile
from types import ModuleType
import unittest
from unittest.mock import Mock, patch

from move_and_plan_grasp import move_and_plan_grasp


class CompositionTests(unittest.TestCase):
    def run_case(self, *, valid=True, execute=True, move_error=False,
                 capture_error=False, grasp_error=False):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/'run'
            planner = ModuleType('plan_vertical_translation')
            planner.plan_vertical_translation = Mock(return_value={'plan': {'valid': valid}})
            mover = ModuleType('move_reviewed')
            moved = dict(motion_commanded=execute, after={'q_rad': [1, 2, 3]},
                         multiview={'snapshot': {'image': '/scene.png', 'url': 'http://lab/scene.png'}})
            if move_error:
                moved['error'] = 'tracking stop'
            mover.move_reviewed = Mock(return_value=moved)
            if capture_error:
                def fail_capture(**kwargs):
                    path = kwargs['output']; path.mkdir()
                    (path/'report.json').write_text(json.dumps(moved))
                    raise RuntimeError('camera unavailable after motion')
                mover.move_reviewed.side_effect = fail_capture
            measurer = ModuleType('measure_and_plan_grasp')
            measurer.measure_and_plan_grasp = Mock(return_value={
                'status': 'candidates_ready', 'stages': {'planning': {'candidate_paths': ['next.json']}},
                'images': [{'path': '/cap.png', 'url': 'http://lab/cap.png'}]})
            if grasp_error:
                measurer.measure_and_plan_grasp.side_effect = RuntimeError('depth missing')
            modules = dict(plan_vertical_translation=planner, move_reviewed=mover,
                           measure_and_plan_grasp=measurer)
            config = dict(hub_root=tmp, workspace_root=tmp, arm='armX', camera='cameraX',
                          solver='position_axis', grasp_lifts=[0.], grasp_yaws=[0.])
            with patch.dict('sys.modules', modules):
                result = move_and_plan_grasp(session=config, points='points.json', output=out,
                    distance_m=.04, lateral_delta=[.01, 0, 0], yaw_deg=-10,
                    motion_phase='empty_free', authorization='Reviewed current empty pose',
                    execute=execute, target='source.json', tilts=[80, 90])
            self.assertEqual(result, json.loads((out/'result.json').read_text()))
            return result, planner.plan_vertical_translation, mover.move_reviewed, measurer.measure_and_plan_grasp

    def test_handoff_and_combined_evidence(self):
        r, p, m, g = self.run_case()
        self.assertEqual(r['status'], 'candidates_ready')
        self.assertEqual(m.call_args.kwargs['candidate'], p.call_args.kwargs['output'])
        self.assertEqual(m.call_args.kwargs['arm'], 'armX')
        self.assertEqual(m.call_args.kwargs['camera'], 'cameraX')
        self.assertEqual(p.call_args.kwargs['yaw_deg'], -10)
        self.assertEqual(g.call_args.kwargs['target'], 'source.json')
        self.assertEqual(g.call_args.kwargs['lifts'], [0.])
        self.assertEqual(g.call_args.kwargs['yaws'], [0.])
        self.assertEqual(g.call_args.kwargs['tilts'], [80, 90])
        self.assertEqual(len(r['images']), 2)
        self.assertEqual(r['stages']['movement']['report']['after']['q_rad'], [1, 2, 3])
        for api in (p, m, g): self.assertEqual(api.call_count, 1)

    def test_invalid_plan_does_not_move_or_measure(self):
        r, _, m, g = self.run_case(valid=False)
        self.assertEqual(r['status'], 'translation_rejected')
        m.assert_not_called(); g.assert_not_called()

    def test_interrupted_move_is_not_repeated_or_followed(self):
        r, _, m, g = self.run_case(move_error=True)
        self.assertEqual(r['status'], 'movement_interrupted')
        self.assertTrue(r['motion_commanded']); self.assertEqual(m.call_count, 1)
        g.assert_not_called()

    def test_preview_does_not_measure_unchanged_scene_as_postmove(self):
        r, _, m, g = self.run_case(execute=False)
        self.assertEqual(r['status'], 'preview_only')
        self.assertFalse(m.call_args.kwargs['execute']); g.assert_not_called()

    def test_capture_exception_preserves_actual_move(self):
        r, _, m, g = self.run_case(capture_error=True)
        self.assertEqual(r['status'], 'movement_error')
        self.assertTrue(r['motion_commanded'])
        self.assertEqual(r['stages']['movement']['report']['after']['q_rad'], [1, 2, 3])
        self.assertEqual(m.call_count, 1); g.assert_not_called()

    def test_measurement_error_keeps_prior_success(self):
        r, _, _, _ = self.run_case(grasp_error=True)
        self.assertEqual(r['status'], 'grasp_error')
        self.assertEqual(r['stages']['movement']['verdict'], 'completed')
        self.assertTrue(r['motion_commanded'])


if __name__ == '__main__': unittest.main()
