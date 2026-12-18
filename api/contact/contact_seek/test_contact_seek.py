"""Offline signed-event/native-executor contracts, reviewed 2026-10-12.

Uses fake RPC, fake time, and disabled CAN refresh. No robot connection is made.
Tests fault precedence and cleanup, not real contact sensitivity or force accuracy.
"""
import contextlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
HUB = Path(__import__('os').environ.get('WETROBO_HUB_ROOT') or next(p for p in HERE.parents if (p/'hub'/'__init__.py').is_file()))
KIT = HUB  # Compatibility fixture name; execution is the hub's native adapter.
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(KIT))
import mink
import numpy as np
from hub.contact_seek import SignedLoadDetector, LoadEventStop, monitored_executor
from hub.rt.right_joint_motion import RightJointMotion, HOLD_KP


class Clock:
    def __init__(self):
        self.value = 1.
    def monotonic(self):
        self.value += .001
        return self.value
    def sleep(self, duration):
        self.value += max(0, duration)


class FakeRPC:
    right_only = True
    def __init__(self):
        self.q = np.zeros(6)
        self.commands, self.gains = [], []
        self.torque = None
        self.active = False
        self.cleanup_fail = None
        self.fail_cleanup = False
    def get_right_joint_positions(self):
        return self.q.copy()
    def get_right_joint_torque(self):
        return (self.torque.copy() if self.torque is not None else
                np.array([.7 if self.active else 0, 0, 0, 0, 0, 0]))
    def set_right_joint_target(self, q, **kwargs):
        if self.fail_cleanup and self.cleanup_fail == 'hold':
            raise RuntimeError('cleanup hold rejected')
        self.q = np.asarray(q).copy()
        self.active = self.active or self.q[0] > .0001
        self.commands.append(self.q.copy())
    def set_right_gain(self, kp, kd):
        self.gains.append((kp.copy(), kd.copy()))
        if self.fail_cleanup and self.cleanup_fail == 'gains':
            raise RuntimeError('cleanup gains rejected')


def fk(q):
    return mink.SE3(np.r_[1., 0., 0., 0., q[:3] + [.2, 0, .8]])


def frozen_detector():
    detector = SignedLoadDetector(np.full(6, .2))
    for _ in range(30):
        detector.add_baseline(np.zeros(6))
    detector.freeze()
    return detector


class SignedDetectorTests(unittest.TestCase):
    def test_positive_and_negative_signed_change_need_real_dwell(self):
        for sign in (-1, 1):
            with self.subTest(sign=sign):
                d = frozen_detector()
                tau = np.array([sign*.3, 0, 0, 0, 0, 0])
                self.assertIsNone(d.observe(tau, 1.))
                self.assertIsNone(d.observe(tau, 1.09))
                event = d.observe(tau, 1.11)
                self.assertEqual(event['joint_indices'], [0])
                self.assertEqual(np.sign(event['signed_delta_Nm'][0]), sign)

    def test_sign_flip_transient_and_gap_reset_dwell(self):
        for kind in ('sign', 'quiet', 'gap'):
            with self.subTest(kind=kind):
                d = frozen_detector()
                positive = np.array([.3, 0, 0, 0, 0, 0])
                d.observe(positive, 1.)
                if kind == 'sign':
                    self.assertIsNone(d.observe(-positive, 1.09))
                    self.assertIsNone(d.observe(-positive, 1.11))
                elif kind == 'quiet':
                    self.assertIsNone(d.observe(np.zeros(6), 1.09))
                    self.assertIsNone(d.observe(positive, 1.11))
                else:
                    self.assertIsNone(d.observe(positive, 1.3))
                    self.assertIsNone(d.observe(positive, 1.31))

    def test_clock_and_feedback_invalid_are_rejected(self):
        d = frozen_detector()
        d.observe(np.zeros(6), 2.)
        with self.assertRaisesRegex(RuntimeError, 'clock'):
            d.observe(np.zeros(6), 1.)
        with self.assertRaises(ValueError):
            d.observe([0]*5+[np.nan], 3.)


class NativeWrapperTests(unittest.TestCase):
    def test_native_torque_wins_but_tracking_warning_retains_load_sample(self):
        for fault in ('tracking', 'torque'):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as tmp:
                rpc = FakeRPC()
                d = frozen_detector()
                calls = []
                d.observe = lambda *args: calls.append(True) or {'event': True}
                cls = monitored_executor(RightJointMotion, d, lambda *a: None, lambda: None)
                session = cls(rpc, fk, Path(tmp)/'log', refresh=lambda: None)
                if fault == 'tracking':
                    command = np.full(6, .31)
                else:
                    command = np.zeros(6)
                    rpc.torque = np.full(6, 10.)
                    session.strikes = 2
                with self.assertRaisesRegex(RuntimeError, 'Sustained signed load' if fault == 'tracking' else 'contact: torque'):
                    session.observe(command, 'step')
                self.assertEqual(calls, [True] if fault == 'tracking' else [])

    def test_gain_ramp_and_holding_do_not_start_contact_dwell(self):
        with tempfile.TemporaryDirectory() as tmp:
            rpc, d = FakeRPC(), frozen_detector()
            rpc.torque = np.full(6, .7)
            cls = monitored_executor(RightJointMotion, d, lambda *a: None, lambda: None)
            session = cls(rpc, fk, Path(tmp)/'log', refresh=lambda: None)
            for phase in ('holding', 'mit_refresh', 'gain_ramp'):
                session.observe(np.zeros(6), phase)
            self.assertIsNone(d.last_time)
            self.assertIsNone(d.event)

    def run_execute(self, cleanup_fail=None, external_stop=False):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        tmp = stack.enter_context(tempfile.TemporaryDirectory())
        old_cwd = Path.cwd()
        os.chdir(KIT)
        stack.callback(os.chdir, old_cwd)
        clock = Clock()
        stack.enter_context(patch('time.monotonic', clock.monotonic))
        stack.enter_context(patch('time.sleep', clock.sleep))
        rpc = FakeRPC()
        rpc.cleanup_fail = cleanup_fail
        detector = SignedLoadDetector(np.full(6, .2))
        original = detector.observe
        def observe(*args):
            event = original(*args)
            if event:
                rpc.fail_cleanup = True
            return event
        detector.observe = observe
        def stop():
            if external_stop and rpc.active:
                raise RuntimeError('External stop received')
        cls = monitored_executor(RightJointMotion, detector, lambda *a: None, stop)
        session = cls(rpc, fk, Path(tmp)/'log', refresh=lambda: None)
        return rpc, detector, session

    def test_load_event_runs_native_cleanup_and_stops_before_endpoint(self):
        rpc, detector, session = self.run_execute()
        goal = np.array([.01, 0, 0, 0, 0, 0])
        with self.assertRaises(LoadEventStop):
            session.execute(np.zeros(6), goal, duration_s=2.)
        self.assertIsNotNone(detector.event)
        self.assertLess(rpc.q[0], goal[0])
        np.testing.assert_array_equal(rpc.commands[-1], rpc.q)
        np.testing.assert_array_equal(rpc.gains[-1][0], HOLD_KP)
        self.assertTrue(session.faulted)
        self.assertEqual(session.records[-2]['phase'], 'hold_measured')
        self.assertEqual(session.records[-1]['phase'], 'holding_gains')

    def test_cleanup_failure_is_not_successful_contact(self):
        for failure in ('hold', 'gains'):
            with self.subTest(failure=failure):
                rpc, detector, session = self.run_execute(cleanup_fail=failure)
                with self.assertRaisesRegex(RuntimeError, 'cleanup '+failure+' rejected') as caught:
                    session.execute(np.zeros(6), np.array([.01,0,0,0,0,0]), duration_s=2.)
                self.assertNotIsInstance(caught.exception, LoadEventStop)
                self.assertIsNotNone(detector.event)
                np.testing.assert_array_equal(rpc.gains[-1][0], HOLD_KP)

    def test_external_stop_propagates_and_cleans_up(self):
        rpc, detector, session = self.run_execute(external_stop=True)
        with self.assertRaisesRegex(RuntimeError, 'External stop'):
            session.execute(np.zeros(6), np.array([.01,0,0,0,0,0]), duration_s=2.)
        self.assertIsNone(detector.event)
        np.testing.assert_array_equal(rpc.commands[-1], rpc.q)
        np.testing.assert_array_equal(rpc.gains[-1][0], HOLD_KP)


if __name__ == '__main__':
    unittest.main()
