"""Pure gap/readiness geometry tests; no hub or camera, 2026-10-11."""
import unittest
import numpy as np
from assess_pregrasp import assess_geometry, fresh_point_hit, pad_span_geometry, candidate_jaw_goal, intended_goal_metrics


class GeometryTests(unittest.TestCase):
    def test_fit_is_conditional_not_close_readiness(self):
        report = assess_geometry(np.zeros((2, 3)), np.zeros(3), np.eye(3), np.array([0, 0, 1]), .5, .035)
        self.assertTrue(report['geometric_close_candidate'])
        self.assertNotIn('close_ready', report)
        self.assertEqual(report['closing_axis_from_level_deg'], 0)

    def test_fixed_10mm_offset_exceeds_current_gap(self):
        report = assess_geometry([[0, .01, 0], [0, .01, 0]], np.zeros(3), np.eye(3), np.array([0, 0, 1]), .5, .035)
        self.assertFalse(report['cap_inside_model_gap'])
        self.assertFalse(report['geometric_close_candidate'])

    def test_repeatability_can_invalidate_fit(self):
        report = assess_geometry([[.006, -.004, 0], [-.006, .004, 0]], np.zeros(3), np.eye(3), np.array([0, 0, 1]), .5, .035)
        self.assertTrue(report['cap_inside_model_gap'])
        self.assertFalse(report['inside_gap_after_repeatability_allowance'])

    def test_scatter_not_counted_twice(self):
        report = assess_geometry([[0, -.004, 0], [0, .004, 0]], np.zeros(3), np.eye(3), np.array([0, 0, 1]), .5, .035)
        self.assertTrue(report['inside_gap_after_repeatability_allowance'])


class FreshPointTests(unittest.TestCase):
    def test_negative_label_order_and_raw_mapping(self):
        rgb=np.zeros((100,200,3),np.uint8);mask=np.zeros((100,200),bool)
        mask[48:52,78:82]=True
        def segment(image,points,part,labels):
            self.assertEqual(points,[[80.,50.],[90.,50.]])
            self.assertEqual(labels,[1,0]);self.assertTrue(part)
            return {'masks':[mask],'scores':[.92]}
        hit=fresh_point_hit(rgb,[.4,.5],segment,[.45,.5])
        self.assertEqual(hit['negative_prompt_uv_raw'],[90.,50.])
        self.assertEqual(hit['prompt_labels'],[1,0])

    def test_invalid_or_coincident_negative_never_calls_sam(self):
        def forbidden(*args,**kwargs):self.fail('SAM called for invalid negative prompt')
        for negative in ([float('nan'),.5],[1,.5],[-.1,.5],[.2],[.4,.5],[.4001,.5]):
            with self.subTest(negative=negative),self.assertRaises(ValueError):
                fresh_point_hit(np.zeros((100,200,3)),[.4,.5],forbidden,negative)

    def test_raw_fraction_mapping_and_before_only_point_unchanged(self):
        rgb = np.zeros((100, 200, 3), np.uint8)
        mask = np.zeros((100, 200), bool)
        mask[48:52, 78:82] = True
        point = [.4, .5]
        def segment(image, points, part):
            self.assertEqual(points, [[80., 50.]])
            self.assertTrue(part)
            return {'masks': [mask], 'scores': [.92]}
        for _ in range(2):
            hit = fresh_point_hit(rgb, point, segment)
            self.assertEqual(hit['box_rgb_xyxy'], [78, 48, 81, 51])
        self.assertEqual(point, [.4, .5])

    def test_invalid_fraction_never_calls_sam(self):
        def forbidden(*args, **kwargs):
            self.fail('SAM must not run for invalid input')
        for point in ([1, .5], [-.1, .5], [float('nan'), .5], [.5]):
            with self.assertRaises(ValueError):
                fresh_point_hit(np.zeros((100, 200, 3)), point, forbidden)

    def test_uncertain_large_and_wrong_shape_masks_rejected(self):
        rgb = np.zeros((100, 200, 3))
        for result in ({'masks': [], 'scores': []},
                       {'masks': [np.zeros((100, 200))], 'scores': [.84]},
                       {'masks': [np.zeros((200, 100))], 'scores': [.99]},
                       {'masks': [np.ones((100, 200))], 'scores': [.99]},
                       {'masks': [np.zeros((100, 200))], 'scores': [.99]}):
            with self.assertRaises(RuntimeError):
                fresh_point_hit(rgb, [.5, .5], lambda *args, **kwargs: result)


class IntendedJawGoalTests(unittest.TestCase):
    def evaluate(self, jaw, targets=None):
        targets = np.zeros((2, 3)) if targets is None else np.asarray(targets)
        jaw = np.asarray(jaw)
        rotation = np.diag([1., -1., -1.])
        up = np.array([0., 0., 1.])
        geometry = assess_geometry(targets, jaw, rotation, up, .5, .035)
        geometry.update(pad_span_geometry(targets, jaw, rotation, [0, 0, .121], [0, 0, .1358]))
        return geometry, intended_goal_metrics(jaw, targets, jaw, up, geometry)

    def test_intentional_6mm_offset_not_cap_center_error(self):
        geometry, intended = self.evaluate([0, 0, .006])
        self.assertFalse(geometry['jaw_error_within_2mm'])
        self.assertFalse(geometry['geometric_close_candidate'])
        self.assertTrue(intended['actual_jaw_within_2mm_of_intended_goal'])
        self.assertTrue(intended['geometric_candidate_at_intended_goal_under_priors'])
        self.assertAlmostEqual(intended['intended_goal_true_up_offset_from_fresh_cap_center_m'], .006)
        np.testing.assert_allclose(geometry['target_axial_offset_from_jaw_m_each_frame'], [.006, .006])

    def test_achieved_goal_does_not_override_cap_outside_gap(self):
        geometry, intended = self.evaluate([0, .01, .006])
        self.assertFalse(geometry['inside_gap_after_repeatability_allowance'])
        self.assertFalse(intended['geometric_candidate_at_intended_goal_under_priors'])

    def test_axial_cap_outside_pad_is_reported(self):
        geometry, intended = self.evaluate([0, 0, .020])
        self.assertTrue(geometry['inside_gap_after_repeatability_allowance'])
        self.assertFalse(geometry['cap_centre_inside_inferred_pad_span_with_repeatability'])
        self.assertFalse(intended['geometric_candidate_at_intended_goal_under_priors'])

    def test_pair_jitter_does_not_disappear_with_goal_override(self):
        _, intended = self.evaluate([0, 0, .006], [[-.007, 0, 0], [.007, 0, 0]])
        self.assertFalse(intended['geometric_candidate_at_intended_goal_under_priors'])

    def test_candidate_binding_and_grasp_phase(self):
        candidate = {'observation_sha256': 'source', 'waypoints': [
            {'model_waypoint': {'phase': 'approach'}, 'robot_jaw_xyz_m': [0, 0, 1]},
            {'model_waypoint': {'phase': 'grasp'}, 'robot_jaw_xyz_m': [0, 0, .006]}]}
        self.assertEqual(candidate_jaw_goal(candidate, 1, 'source')['robot_m'], [0., 0., .006])
        for step, sha in [(0, 'source'), (1, 'other'), (-1, 'source'), (2, 'source')]:
            with self.assertRaises(ValueError):
                candidate_jaw_goal(candidate, step, sha)


if __name__ == '__main__':
    unittest.main()
