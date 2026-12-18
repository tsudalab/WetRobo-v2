"""descend_until_contact must not record the executor's own contact stop as a miss (no bench, no network).

When the executor's ContactStop fires it backs off and *returns* its contact record. Until 2026-11-22 the descent
dropped that return and reported 'contact_not_detected', which placement code reads as "keep descending".
"""
import contextlib
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "hub" / "vision.py").is_file())))
from hub import clearance, contact_seek, leases, motion  # noqa: E402  (hub.contact_seek: this unit's module)


class FakeArm:
    name = "armT"
    profile = {"torque_headroom": {"rise_above_hold_Nm_p99": [0.4] * 6}}
    rpc = None
    torque_limit = np.full(6, 4.0)

    def _fk_pose(self, q):
        raise AssertionError("not reached by these tests")

    def _wait_still(self):
        return True

    def q(self):
        return np.zeros(6)

    def gripper(self):
        return 0.5

    def state(self):
        return {"arm": self.name}

    @contextlib.contextmanager
    def _in_checkout(self):
        yield


def _executor_returning(value):
    class FakeExecutor:
        def __init__(self, rpc, fk, log):
            pass

        def execute(self, *args, **kwargs):
            return value
    return lambda *args, **kwargs: FakeExecutor


@pytest.fixture
def bench(tmp_path, monkeypatch):
    db = tmp_path / "hub.sqlite"
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE events(id INTEGER PRIMARY KEY, unix_s REAL, arm TEXT, kind TEXT, holder TEXT, detail TEXT)")
    (tmp_path / "state" / "motion").mkdir(parents=True)
    monkeypatch.setattr(leases, "DB", db)
    monkeypatch.setattr(motion, "ROOT", tmp_path)
    monkeypatch.setattr(clearance, "tool_parts", lambda opening: (None, np.zeros((2, 3))))
    plan = {"start_q": [0.0] * 6, "target_q": [0.0] * 6, "up": [0, 0, 1], "start_m": [0, 0, 0],
            "opening_ratio": 0.5, "support_robot": {"normal": [0, 0, 1], "offset_m": 0.0}, "sweep": {}}
    monkeypatch.setattr(contact_seek, "plan_contact_descent", lambda *a, **k: dict(plan))
    return monkeypatch


def test_executor_contact_stop_is_reported_as_a_contact(bench):
    record = {"q_at_contact": [0.0] * 6, "torque_at_contact_Nm": [0, 4.2, 0, 0, 0, 0], "during": "step",
              "backed_off_rad": 0.05}
    bench.setattr(contact_seek, "monitored_executor", _executor_returning(record))
    result = contact_seek.descend_until_contact(FakeArm(), 0.02, "side")
    assert result["status"] == "executor_contact_stop"
    assert result["executor_contact"] == record


def test_a_descent_with_no_stop_is_still_a_miss(bench):
    bench.setattr(contact_seek, "monitored_executor", _executor_returning(None))
    result = contact_seek.descend_until_contact(FakeArm(), 0.02, "side")
    assert result["status"] == "contact_not_detected"
    assert "executor_contact" not in result
