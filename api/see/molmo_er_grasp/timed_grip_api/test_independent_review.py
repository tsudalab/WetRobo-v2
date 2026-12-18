"""Offline timing and guard regression review; last checked 2026-10-12.

All transport, time, feedback, and guards are fakes. This file never connects to
an arm. The delayed-response cases protect against premature grasp inference.
"""
import contextlib
import importlib.util
from pathlib import Path
import sqlite3
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import numpy as np

SPEC = importlib.util.spec_from_file_location('reviewed_gripper_motion', Path(__file__).with_name('gripper_motion.py'))
api = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(api)


class Clock:
    def __init__(self): self.t = 0.
    def now(self): return self.t
    def sleep(self, seconds): self.t += seconds


class TimingTests(unittest.TestCase):
    def run_ramp(self, start=.5, target=0., latency=0., feedback=None):
        clock = Clock(); sent = []; measured = [start]
        def send(value):
            sent.append((clock.t, value))
            if feedback is None: measured[0] = value
        def observe(phase):
            clock.sleep(latency)
            return feedback(clock.t, phase, sent) if feedback else measured[0]
        result = api.ramp_and_settle(start, target, 1., 1.2, send, observe, clock.now, clock.sleep)
        return result, sent, clock

    def test_one_second_monotonic_minimum_jerk(self):
        result, sent, _ = self.run_ramp()
        self.assertAlmostEqual(result['command_ramp_elapsed_s'], 1., places=8)
        self.assertEqual(sent[0][1], .5)
        self.assertAlmostEqual(sent[-1][1], 0.)
        self.assertTrue(all(b[1] <= a[1] + 1e-12 for a, b in zip(sent, sent[1:])))
        for t, value in sent:
            self.assertAlmostEqual(value, .5 * (1 - (10*t**3 - 15*t**4 + 6*t**5)), places=8)

    def test_slow_feedback_does_not_generate_catchup_burst(self):
        result, sent, _ = self.run_ramp(latency=.08)
        self.assertTrue(all(b[0]-a[0] >= .08-1e-9 for a, b in zip(sent, sent[1:])))
        self.assertGreaterEqual(result['command_ramp_elapsed_s'], 1.)
        self.assertLess(result['command_count'], 20)

    def test_delayed_final_motion_is_not_certified_before_arrival(self):
        def feedback(now, phase, sent):
            if phase == 'ramp': return .5
            final_time = sent[-1][0]
            return .5 if now < final_time + .6 else 0.
        result, _, _ = self.run_ramp(feedback=feedback)
        self.assertEqual(result['measured'], 0.)
        self.assertGreaterEqual(result['feedback_wait_s'], .6)

    def test_invalid_duration_never_sends(self):
        calls = []
        for duration in (float('nan'), 0., -1., 11.):
            with self.assertRaises(ValueError):
                api.ramp_and_settle(.5, 0., duration, 1.2, calls.append, lambda _: .5)
        self.assertEqual(calls, [])


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
        self.db = self.root / 'leases.db'
        with sqlite3.connect(self.db) as conn:
            conn.execute('CREATE TABLE events (arm TEXT, kind TEXT)')
        self.clock = Clock(); self.commands = []; self.observations = []; self.path_checks = []
        self.fail = None; self.callback = None; self.ratio = .5; self.freeze_ratio = .28
        self.holds = 0; self.follow = True; outer = self
        class Executor:
            def __init__(self, rpc, fk, log):
                self.records = []; self.torque_limit = np.full(6, 4.)
            def record(self, **kw): self.records.append(kw)
            def observe(self, q, phase):
                outer.observations.append(phase)
                self.record(torque_Nm=[0.]*6)
                if outer.fail == phase: raise RuntimeError('native torque stop')
                return q.copy()
        class PathGuard:
            def __init__(self, *args, **kwargs): pass
            def check(self, q):
                outer.path_checks.append(q.copy())
                if outer.fail == 'workspace': raise RuntimeError('workspace rejected')
                return np.zeros(3)
        class Load:
            def add_baseline(self, torque): pass
            def observe(self, torque): pass
            def report(self): return {'mock': True}
        class RPC:
            def set_right_joint_target(self, q, gripper_target, preview_time):
                outer.commands.append((np.array(q), gripper_target))
                if outer.callback: outer.callback()
                if outer.fail == 'lease': raise PermissionError('lease expired')
                if outer.follow: outer.ratio = gripper_target
        class Arm:
            name='arm1'; side='right'; torque_limit=np.full(6, 4.)
            wmin=np.full(3,-1.); wmax=np.full(3,1.)
            profile={'checkout':str(outer.root),'gripper':{'empty_closed_ratio':.0014}}
            rpc=RPC()
            def q(self): return np.zeros(6)
            def gripper(self): return outer.ratio
            def _fk_pose(self, q): return None
            def tabletop_contact(self, phase): return contextlib.nullcontext(Load())
            def hold(self): outer.holds += 1
        self.arm = Arm()
        hub = types.ModuleType('hub')
        hub.leases = types.SimpleNamespace(DB=self.db)
        hub.motion = types.SimpleNamespace(ROOT=self.root)
        rollout = types.ModuleType('rollout'); native = types.ModuleType('rollout.right_joint_motion')
        native.RightJointMotion=Executor; native.JointPathGuard=PathGuard
        self.modules = patch.dict(sys.modules, {'hub':hub, 'rollout':rollout, 'rollout.right_joint_motion':native})
        self.modules.start()
        self.time_patch = patch.object(api, 'time', types.SimpleNamespace(monotonic=self.clock.now, sleep=self.clock.sleep, time_ns=lambda:1))
        self.time_patch.start()
        original_ramp=api.ramp_and_settle
        self.ramp_patch=patch.object(api,'ramp_and_settle',lambda *a, **kw: original_ramp(*a,**kw,now=self.clock.now,sleep=self.clock.sleep))
        self.ramp_patch.start()

    def tearDown(self):
        self.ramp_patch.stop(); self.time_patch.stop(); self.modules.stop(); self.temp.cleanup()

    def test_success_keeps_hold_q_and_runs_guards(self):
        result=api.grip(self.arm,0.)
        self.assertFalse(result['holding_something'])
        self.assertTrue(all(np.array_equal(q,np.zeros(6)) for q,_ in self.commands))
        self.assertGreater(len(self.observations),30)
        self.assertEqual(len(self.path_checks),len(self.observations))

    def test_workspace_refusal_dispatches_nothing(self):
        self.fail='workspace'
        with self.assertRaisesRegex(RuntimeError,'workspace'): api.grip(self.arm,0.)
        self.assertEqual(self.commands,[])

    def test_native_guard_fault_freezes_measured_aperture(self):
        def fail_after_first():
            self.fail='ramp'; self.ratio=self.freeze_ratio; self.follow=False
        self.callback=fail_after_first
        with self.assertRaisesRegex(RuntimeError,'torque stop'): api.grip(self.arm,0.)
        self.assertEqual(self.commands[-1][1], self.freeze_ratio)
        self.assertEqual(self.holds,1)

    def test_external_stop_prevents_further_closing(self):
        def stop_after_first():
            self.callback=None
            with sqlite3.connect(self.db) as conn: conn.execute("INSERT INTO events VALUES ('arm1','stop')")
        self.callback=stop_after_first
        with self.assertRaisesRegex(RuntimeError,'External stop'): api.grip(self.arm,0.)
        self.assertEqual(len(self.commands),2)  # initial aperture + freeze
        self.assertEqual(self.commands[0][1], self.commands[1][1])
        self.assertEqual(self.holds,1)

    def test_lease_failure_is_not_retried_as_closure(self):
        self.fail='lease'
        with self.assertRaisesRegex(PermissionError,'lease expired'): api.grip(self.arm,0.)
        self.assertEqual(len(self.commands),2)  # refused initial + attempted freeze
        self.assertEqual(self.holds,1)

    def test_unchanged_opening_is_not_claimed_as_grasp(self):
        self.follow=False
        with self.assertRaisesRegex(RuntimeError,'did not respond'):
            api.grip(self.arm,0.)
        self.assertEqual(self.commands[-1][1], .5)
        self.assertEqual(self.holds,1)


if __name__=='__main__': unittest.main()
