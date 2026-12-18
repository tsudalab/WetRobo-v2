"""Arm.watching: an observer sees every cycle of a move and may end it there (2026-12-05, for
api/contact/touch-height). It adds no guard and changes none: the executor's own reading comes first."""
import contextlib

import numpy as np

from hub import motion


class Base:
    """Stands in for the executor: records what it observed, as the real one does."""
    def __init__(self):
        self.records = []

    def observe(self, command, phase):
        q = np.asarray(command, float) - 0.01
        self.records.append({"phase": phase, "q": q.tolist(), "torque_Nm": [0.1] * 6})
        self.records.append({"phase": "warning", "text": "tracking"})     # the real one may append one after
        return q


def test_the_observer_sees_measured_joints_command_and_torque():
    seen = []
    executor = motion.watched_executor(Base, lambda q, command, torque, phase: seen.append((q, command, torque, phase)))()
    out = executor.observe(np.ones(6), "step")
    assert np.allclose(out, 0.99)
    q, command, torque, phase = seen[0]
    assert np.allclose(q, 0.99) and np.allclose(command, 1.0) and np.allclose(torque, 0.1) and phase == "step"


def test_an_observer_may_end_the_move():
    def observer(q, command, torque, phase):
        raise motion.WatchStop("far enough")
    executor = motion.watched_executor(Base, observer)()
    try:
        executor.observe(np.ones(6), "step")
    except motion.WatchStop as stop:
        assert str(stop) == "far enough"
    else:
        raise AssertionError("the stop did not come through")
    assert not issubclass(motion.WatchStop, RuntimeError)       # never taken for a fault or a guard


def test_watching_is_set_for_the_block_and_restored_after():
    arm = object.__new__(motion.Arm)
    assert getattr(arm, "_watcher", None) is None
    first, second = object(), object()
    with motion.Arm.watching(arm, first):
        assert arm._watcher is first
        with motion.Arm.watching(arm, second):
            assert arm._watcher is second
        assert arm._watcher is first
    assert arm._watcher is None
