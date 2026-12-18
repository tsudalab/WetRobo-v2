"""Runner failure and provenance tests; created and last exercised 2026-10-09.

Fakes every bench boundary. Tests ordering, no downstream work after failure,
partial logs, opt-in closure, and separate accounting of verifier revisions.
No connection, lease, physical command or motion is possible in this module.
"""
import contextlib
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

from bench_runner import Blocked, HubBackend, Receipt, diagnostics, main, summarize


class FakeBackend:
    def __init__(self, failure=None):
        self.failure = failure
        self.calls = []

    def __getattr__(self, name):
        def call():
            self.calls.append(name)
            if self.failure == name:
                raise Blocked(name)
            return {'fake': True}
        return call


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_dark_frame_skips_arm_sam_geometry_and_planning(self):
        backend, receipt = FakeBackend('observe'), Receipt(self.root, 'quickcheck')
        with self.assertRaises(Blocked):
            diagnostics(backend, receipt, 'quickcheck')
        self.assertEqual(backend.calls, ['observe'])
        data = json.loads((receipt.directory / 'result.json').read_text())
        self.assertEqual(data['stages'][0]['status'], 'blocked')
        self.assertIn('elapsed_s', data['stages'][0])

    def test_calibration_failure_skips_detection(self):
        backend, receipt = FakeBackend('context'), Receipt(self.root, 'plan')
        with self.assertRaises(Blocked):
            diagnostics(backend, receipt, 'plan')
        self.assertEqual(backend.calls, ['observe', 'context'])

    def test_withdrawn_calibration_is_blocked_before_arm_rpc(self):
        backend = HubBackend.__new__(HubBackend)
        backend.args = SimpleNamespace(arm='test', camera='side')
        backend.i = SimpleNamespace(current_member=lambda: 'test')
        backend.d = SimpleNamespace(live=lambda *_: [])
        backend.v = SimpleNamespace(to_robot=Mock(side_effect=PermissionError('withdrawn')))
        backend.Arm = Mock(side_effect=AssertionError('Arm RPC must not be reached'))
        with self.assertRaisesRegex(Blocked, 'withdrawn'):
            backend.context()
        backend.Arm.assert_not_called()

    def test_quickcheck_order_and_no_execution(self):
        backend, receipt = FakeBackend(), Receipt(self.root, 'quickcheck')
        diagnostics(backend, receipt, 'quickcheck')
        self.assertEqual(backend.calls, ['observe', 'context', 'geometry', 'detect', 'plan'])
        self.assertFalse(receipt.data['motion_ready'])

    def test_unknown_target_skips_planning(self):
        backend, receipt = FakeBackend('detect'), Receipt(self.root, 'plan')
        with self.assertRaises(Blocked):
            diagnostics(backend, receipt, 'plan')
        self.assertNotIn('plan', backend.calls)

    def test_baseline_preview_never_loads_motion_dependencies(self):
        backend = HubBackend.__new__(HubBackend)
        backend.args = SimpleNamespace(execute=False, cycles=3)
        self.assertEqual(backend.baseline()['status'], 'preview')

    def test_baseline_execute_requires_empty_check(self):
        backend = HubBackend.__new__(HubBackend)
        backend.args = SimpleNamespace(execute=True, empty_verified=False)
        with self.assertRaises(Blocked):
            backend.baseline()

    def test_baseline_lease_failure_precedes_arm_creation(self):
        backend = HubBackend.__new__(HubBackend)
        backend.args = SimpleNamespace(execute=True, empty_verified=True, arm='test')
        backend.i = SimpleNamespace(load_token=lambda _: None)
        fake_hub = SimpleNamespace(leases=None, armclient=None)
        with patch.dict('sys.modules', {'hub': fake_hub}), self.assertRaises(Blocked):
            backend.baseline()

    def test_no_execution_option_on_plan(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(['plan', '--execute'])

    def baseline_fixture(self, observation_fails=False, at_zero=True):
        backend = HubBackend.__new__(HubBackend)
        commands, stops = [], []
        backend.args = SimpleNamespace(execute=True, empty_verified=True, arm='test', cycles=2)
        backend.i = SimpleNamespace(load_token=lambda _: 'fake', current_member=lambda: 'test')
        backend.d = SimpleNamespace(live=lambda *_: [])
        backend.log = Receipt(self.root, 'baseline')
        q = np.zeros(6) if at_zero else np.ones(6)
        def grip(ratio):
            commands.append(ratio)
            return {'commanded': ratio, 'measured': ratio or .002}
        arm = SimpleNamespace(q=lambda: q, grip=grip, profile={
            'driven_joints': list(range(5)), 'zero_q_rad': [0.] * 6,
            'gripper': {'open_ratio': .99}})
        backend.arm = arm
        backend.Arm = lambda *a, **kw: arm
        def observe():
            if observation_fails and commands:
                raise Blocked('Lost frame after opening')
        backend.observe = observe
        fake_hub = SimpleNamespace(
            leases=SimpleNamespace(check=lambda *_: True, renew=lambda *_: None),
            armclient=SimpleNamespace(stop=lambda *a, **kw: stops.append(kw)))
        return backend, fake_hub, commands, stops

    def test_baseline_opens_after_success_and_records_empty_distribution(self):
        backend, hub, commands, stops = self.baseline_fixture()
        with patch.dict('sys.modules', {'hub': hub}):
            result = backend.baseline()
        self.assertEqual(commands, [.99, 0., .99, 0., .99])
        self.assertEqual(result['empty_closed_median'], .002)
        self.assertFalse(stops)

    def test_baseline_loss_of_image_holds_without_next_closure(self):
        backend, hub, commands, stops = self.baseline_fixture(observation_fails=True)
        with patch.dict('sys.modules', {'hub': hub}), self.assertRaises(Blocked):
            backend.baseline()
        self.assertEqual(commands, [.99])
        self.assertEqual(len(stops), 1)

    def test_baseline_nonzero_pose_sends_nothing(self):
        backend, hub, commands, stops = self.baseline_fixture(at_zero=False)
        with patch.dict('sys.modules', {'hub': hub}), self.assertRaises(Blocked):
            backend.baseline()
        self.assertFalse(commands)

    def test_new_run_does_not_overwrite_previous_run(self):
        one, two = Receipt(self.root, 'observe'), Receipt(self.root, 'observe')
        self.assertNotEqual(one.directory, two.directory)

    def record(self, outcome, attempts, verifier='v1'):
        policy, spec, evidence = self.root/'policy.py', self.root/'spec.txt', self.root/'frame.txt'
        policy.write_text('frozen policy')
        spec.write_text(verifier)
        evidence.write_text('test-only evidence')
        with contextlib.redirect_stdout(io.StringIO()):
            code = main(['--runs', str(self.root), 'record', '--policy', str(policy),
                '--episode', str(len(list(self.root.glob('*/result.json')))),
                '--verifier', str(spec), '--condition', 'centre', '--outcome', outcome,
                '--attempts', str(attempts), '--elapsed-s', '20', '--evidence', str(evidence),
                '--note', 'synthetic test record'])
        self.assertEqual(code, 0)
        evidence.unlink()

    def test_summary_separates_first_eventual_unknown_and_verifier(self):
        self.record('success', 1)
        self.record('success', 2)
        self.record('unknown', 1)
        self.record('failure', 1, 'v2')
        report = summarize(self.root)
        self.assertEqual(len(report['trial_groups']), 2)
        group = next(g for g in report['trial_groups'] if g['n'] == 3)
        self.assertEqual(group['first_attempt_successes'], 1)
        self.assertEqual(group['eventual_successes'], 2)
        self.assertEqual(group['outcomes']['unknown'], 1)
        for path in self.root.glob('*/result.json'):
            data = json.loads(path.read_text())
            self.assertTrue(Path(data['trial']['evidence']).is_file())

    def test_missing_evidence_cannot_be_counted_as_trial(self):
        with contextlib.redirect_stdout(io.StringIO()):
            result = main(['--runs', str(self.root), 'record', '--policy', 'missing',
                '--episode', 'missing-evidence',
                '--verifier', 'missing', '--condition', 'centre', '--outcome', 'success',
                '--attempts', '1', '--elapsed-s', '10', '--evidence', 'missing', '--note', 'test'])
        self.assertEqual(result, 2)
        self.assertEqual(summarize(self.root)['trial_groups'], [])


if __name__ == '__main__':
    unittest.main()
