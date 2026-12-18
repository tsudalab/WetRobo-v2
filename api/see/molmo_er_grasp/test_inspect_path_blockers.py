"""Pure archived-refusal schema selection tests; checked 2026-10-13."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('blocker_inspector', Path(__file__).with_name('inspect_path_blockers.py'))
inspector = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inspector)


class RefusalArchiveTests(unittest.TestCase):
    def test_reviewed_path_wrapper_selects_actual_refused_sweep(self):
        sweep = {'ok': False, 'refusal_evidence': {'arrays_path': 'frozen.npz'},
                 'margin_m': .02, 'required_clearance_m': .020529}
        plan = {'path': {'ok': False, 'source': 'reviewed_cloud'}, 'sweep': sweep}
        self.assertIs(inspector.refusal_geometry(plan), sweep)
        self.assertEqual(inspector.required_gap(sweep), .020529)

    def test_original_path_archive_is_preserved(self):
        path = {'ok': False, 'refusal_evidence': {'arrays_path': 'original.npz'}}
        self.assertIs(inspector.refusal_geometry({'path': path}), path)

    def test_missing_archive_refuses_and_margin_accounts_for_motion(self):
        with self.assertRaises(ValueError):
            inspector.refusal_geometry({'path': {'ok': False}})
        self.assertAlmostEqual(inspector.required_gap(
            {'margin_m': .02, 'sampled_vertex_travel_allowance_m': .00053}), .02053)
        self.assertAlmostEqual(inspector.required_gap(
            {'margin_m': .02, 'rotational_sampling_allowance_m': .001}), .021)


if __name__ == '__main__':
    unittest.main()
