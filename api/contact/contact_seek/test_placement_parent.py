"""Pure placement-continuation provenance tests; no hardware, 2026-10-13."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


spec = importlib.util.spec_from_file_location('contact_run_placement_parent_tests', Path(__file__).with_name('run.py'))
contact_run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(contact_run)


class PlacementParentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.state = {'arm': 'fixture-arm', 'q_rad': [0.]*6, 'gripper_ratio': .3}
        self.lift = self.root / 'lift.json'; self.carry = self.root / 'carry.json'
        self.lift.write_text(json.dumps({'before': self.state, 'dispatch_attempted': True}))
        self.carry.write_text(json.dumps({'before': self.state, 'dispatch_attempted': True,
                                        'lift_report': str(self.lift)}))
        self.parent = {'before': self.state, 'after': self.state, 'dispatch_attempted': True,
                       'operation': {'status': 'contact_not_detected'},
                       'lift_report': str(self.lift), 'carry_report': str(self.carry)}
        self.path = self.root / 'place.json'

    def invoke(self, parent=None, current=None):
        self.path.write_text(json.dumps(self.parent if parent is None else parent))
        return contact_run.placement_parent_provenance(self.path, self.state if current is None else current)

    def test_preserves_exact_parent_and_same_episode_paths(self):
        result = self.invoke()
        self.assertEqual(result['lift_report'], str(self.lift))
        self.assertEqual(result['carry_report'], str(self.carry))
        provenance = result['placement_parent']
        self.assertEqual(provenance['sha256'], hashlib.sha256(self.path.read_bytes()).hexdigest())
        self.assertEqual(provenance['same_episode_sources']['carry_report']['sha256'],
                         hashlib.sha256(self.carry.read_bytes()).hexdigest())
        self.assertNotIn('support_confirmed', result)

    def test_accepts_small_settling_but_rejects_each_bound(self):
        current = copy.deepcopy(self.state); current['q_rad'][0] = .0049; current['gripper_ratio'] += .009
        self.invoke(current=current)
        for q_change, aperture in ((.0051, .3), (0., .3101), (float('nan'), .3), (0., float('inf'))):
            current = copy.deepcopy(self.state)
            current['q_rad'][0] = q_change; current['gripper_ratio'] = aperture
            with self.subTest(q=q_change, aperture=aperture), self.assertRaises(ValueError):
                self.invoke(current=current)

    def test_wrong_arm_failed_or_uncompleted_parent_rejected(self):
        for patch in ({'error': 'fault'}, {'stop_requested': True}, {'native_guard_fault': True},
                      {'dispatch_attempted': False}, {'after': dict(self.state, arm='other-arm')},
                      {'operation': {'status': 'unknown'}}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.invoke(parent=dict(self.parent, **patch))

    def test_unattributed_or_different_lift_episode_rejected(self):
        parent = dict(self.parent); parent.pop('lift_report')
        with self.assertRaisesRegex(ValueError, 'lacks attributed'):
            self.invoke(parent=parent)
        alternate = self.root / 'different-lift.json'
        alternate.write_bytes(self.lift.read_bytes())
        self.carry.write_text(json.dumps({'before': self.state, 'dispatch_attempted': True,
                                        'lift_report': str(alternate)}))
        with self.assertRaisesRegex(ValueError, 'episode mismatch'):
            self.invoke()

    def partial_parent(self):
        return dict(self.parent, error='Descent geometric path refused',
            operations=[{'status': 'contact_not_detected', 'dispatch_attempted': True}],
            error_report={'dispatch_attempted': False, 'ok': False, 'path': {'ok': False}})

    def test_partial_parent_is_explicitly_attributed_and_keeps_failure(self):
        parent = self.partial_parent()
        result = self.invoke(parent)
        self.assertEqual(result['placement_parent']['parent_outcome'],
                         'partial_descent_then_undispatched_geometric_refusal')
        self.assertEqual(json.loads(self.path.read_text())['error'], parent['error'])

    def test_partial_parent_does_not_accept_dispatched_or_load_failure(self):
        patches = [
            {'error': 'Tracking guard tripped'},
            {'error_report': {'dispatch_attempted': True, 'ok': False, 'path': {'ok': False}}},
            {'error_report': {'dispatch_attempted': False, 'ok': True, 'path': {'ok': False}}},
            {'operations': [{'status': 'load_event_unclassified', 'dispatch_attempted': True}]},
            {'operations': [{'status': 'contact_not_detected', 'dispatch_attempted': False}]},
            {'operations': [{'status': 'contact_not_detected', 'dispatch_attempted': True, 'native_guard_fault': True}]},
        ]
        for patch in patches:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.invoke(dict(self.partial_parent(), **patch))

    def test_chained_continuation_checks_ancestor_hash_and_pose(self):
        provenance = self.invoke(self.partial_parent())
        child = dict(self.parent, **provenance)
        child_path = self.root / 'extra_descent.json'
        child_path.write_text(json.dumps(child))
        result = contact_run.placement_parent_provenance(child_path, self.state)
        self.assertEqual(result['lift_report'], str(self.lift))
        changed = json.loads(self.path.read_text()); changed['error'] = 'new fault'
        self.path.write_text(json.dumps(changed))
        with self.assertRaisesRegex(ValueError, 'ancestor report changed'):
            contact_run.placement_parent_provenance(child_path, self.state)


if __name__ == '__main__':
    unittest.main()
