"""Final-gain baseline hook tests against the native executor, 2026-10-12.

Fake RPC and clock only. Verify deadline placement, native faults, and cleanup;
these tests do not establish physical contact sensitivity or load compensation.
"""
import contextlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_contact_seek import Clock, FakeRPC, KIT, fk
from hub.contact_seek import SignedLoadDetector, LoadEventStop, monitored_executor, assess_held_load
from hub.rt.right_joint_motion import RightJointMotion, HOLD_KP


class GainRPC(FakeRPC):
    def __init__(self,clock):
        super().__init__()
        self.clock = clock
        self.command_times = []
        self.moving_gains = False
        self.extra_load = 0.
    def set_right_gain(self,kp,kd):
        super().set_right_gain(kp,kd)
        self.moving_gains = np.max(kp) > 2.5
    def get_right_joint_torque(self):
        if self.torque is not None:
            return self.torque.copy()
        value = .7 if self.moving_gains else 0.
        if self.q[0] > .001:
            value += self.extra_load
        return np.array([value,0,0,0,0,0])
    def set_right_joint_target(self,q,**kw):
        self.command_times.append(self.clock.value)
        return super().set_right_joint_target(q,**kw)


class MotionBaselineTests(unittest.TestCase):
    def make_session(self, supervisor=None, stop=None, refresh=None, enabled=True):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        tmp = stack.enter_context(tempfile.TemporaryDirectory())
        cwd = Path.cwd()
        os.chdir(KIT)
        stack.callback(os.chdir,cwd)
        clock = Clock()
        stack.enter_context(patch('time.monotonic',clock.monotonic))
        stack.enter_context(patch('time.sleep',clock.sleep))
        stack.enter_context(patch('time.time',lambda:clock.value))
        rpc = GainRPC(clock)
        detector = SignedLoadDetector(np.full(6,.2))
        cls = monitored_executor(RightJointMotion,detector,
              (lambda *args:supervisor(rpc,*args)) if supervisor else lambda *args:None,
              (lambda:stop(rpc)) if stop else lambda:None,
              motion_gain_baseline=enabled)
        session = cls(rpc,fk,Path(tmp)/'log',
                      refresh=(lambda:refresh(rpc)) if refresh else lambda:None)
        return rpc,detector,session

    def test_second_baseline_precedes_stream_deadline_and_retains_comparison(self):
        rpc,d,s = self.make_session()
        target = np.array([.01,0,0,0,0,0])
        s.execute(np.zeros(6),target,duration_s=2.)
        report = d.report()
        self.assertEqual(report['reference_kind'],'stationary_motion_gains')
        self.assertGreaterEqual(report['motion_gain_baseline']['samples'],30)
        self.assertGreaterEqual(report['motion_gain_baseline']['host_span_s'],.9)
        self.assertEqual(report['pre_gain_baseline_signed_Nm'],[0.]*6)
        np.testing.assert_allclose(report['motion_gain_baseline']['delta_from_pre_gain_Nm'],[.7,0,0,0,0,0])
        np.testing.assert_allclose(report['threshold_Nm'],[.2]*6)
        self.assertIsNone(report['event'])
        phases = [r['phase'] for r in s.records]
        self.assertEqual(phases.count('motion_baseline_frozen'),1)
        frozen_index = phases.index('motion_baseline_frozen')
        self.assertLess(frozen_index,phases.index('gain_ramp_displacement'))
        self.assertLess(frozen_index,phases.index('pre_step'))
        steps = [r['unix_s'] for r in s.records if r['phase']=='step']
        self.assertEqual(len(steps),60)
        self.assertGreater(min(np.diff(steps)),.015)
        self.assertGreater(steps[-1]-steps[0],1.8)
        np.testing.assert_allclose(rpc.gains[-1][0],HOLD_KP)

    def test_opt_in_default_does_not_hide_gain_offset(self):
        rpc,d,s = self.make_session(enabled=False)
        with self.assertRaises(LoadEventStop):
            s.execute(np.zeros(6),np.array([.01,0,0,0,0,0]),duration_s=2.)
        self.assertIsNone(d.motion_baseline)
        self.assertEqual(d.report()['reference_kind'],'stationary_pre_gain')

    def test_native_torque_fault_during_baseline_has_cleanup_no_reentry(self):
        refreshes = []
        def refresh(rpc):
            refreshes.append(True)
            if len(refreshes)==2:
                rpc.torque = np.full(6,10.)
        rpc,d,s = self.make_session(refresh=refresh)
        with self.assertRaisesRegex(RuntimeError,'contact: torque'):
            s.execute(np.zeros(6),np.array([.01,0,0,0,0,0]),duration_s=2.)
        self.assertIsNone(d.motion_baseline)
        self.assertFalse(any(r['phase']=='step' for r in s.records))
        self.assertEqual(sum(r['phase']=='motion_baseline' for r in s.records),3)
        self.assertEqual(s.records[-2]['phase'],'hold_measured')
        np.testing.assert_allclose(rpc.gains[-1][0],HOLD_KP)

    def test_stop_is_final_and_stationary_drift_warns(self):
        for reason in ('stop','drift'):
            with self.subTest(reason=reason):
                seen = []
                def supervisor(rpc,q,command,phase):
                    if phase=='motion_baseline':
                        seen.append(True)
                        if reason=='drift' and len(seen)==1:
                            rpc.q[0] += .002
                def stop(rpc):
                    if reason=='stop' and len(seen)>=3:
                        raise RuntimeError('External stop received')
                rpc,d,s = self.make_session(supervisor=supervisor,stop=stop)
                if reason == 'stop':
                    with self.assertRaisesRegex(RuntimeError,'External stop'):
                        s.execute(np.zeros(6),np.array([.01,0,0,0,0,0]),duration_s=2.)
                    self.assertIsNone(d.motion_baseline)
                    self.assertFalse(any(r['phase']=='step' for r in s.records))
                else:
                    s.execute(np.zeros(6),np.array([.01,0,0,0,0,0]),duration_s=2.)
                    self.assertIsNotNone(d.motion_baseline)
                    self.assertTrue(any('stationary baseline' in r.get('text','') for r in s.records))
                np.testing.assert_allclose(rpc.gains[-1][0],HOLD_KP)

    def test_new_load_after_reference_freezes_stops_and_posthold_uses_original(self):
        rpc,d,s = self.make_session()
        rpc.extra_load = .4
        with self.assertRaises(LoadEventStop):
            s.execute(np.zeros(6),np.array([.01,0,0,0,0,0]),duration_s=2.)
        self.assertIsNotNone(d.event)
        self.assertAlmostEqual(d.reference[0],.7)
        self.assertAlmostEqual(d.event['signed_delta_Nm'][0],.4)
        state = {'q_rad':rpc.q.tolist(),'torque_Nm':[0.]*6,'gripper_ratio':.8}
        held = assess_held_load(d.report(),state,[state])
        self.assertEqual(held['comparison_reference'],'stationary_pre_gain')
        np.testing.assert_array_equal(held['held_signed_residual_Nm'],np.zeros(6))
        self.assertEqual(held['classification'],'load_relaxed_contact_unresolved')
        with self.assertRaisesRegex(RuntimeError,'precede all motion'):
            d.use_motion_baseline(s._motion_baseline_records)


if __name__ == '__main__':
    unittest.main()
