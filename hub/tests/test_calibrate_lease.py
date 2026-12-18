"""A calibration that fails before its pose loop gives the arm's lease back (2026-11-06: one that
crashed at go_zero kept the arm leased for 30 minutes and blocked every session in that time)."""
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import calibrate  # noqa: E402


def test_lease_given_back_when_arm_fails_before_pose_loop(monkeypatch):
    given = []
    fake_registry = types.SimpleNamespace(published_cameras=lambda: [{"name": "side", "streaming": True}])
    monkeypatch.setitem(sys.modules, "hub.registry", fake_registry)
    import hub
    monkeypatch.setattr(hub, "registry", fake_registry, raising=False)

    class Boom:
        def __init__(self, *a, **k):
            pass

        def go_zero(self):
            raise PermissionError("an arm file is unreadable")

    fake_motion = types.SimpleNamespace(Arm=Boom, MotionRefused=RuntimeError)
    monkeypatch.setitem(sys.modules, "hub.motion", fake_motion)
    monkeypatch.setattr(calibrate, "bench_brightness", lambda camera: 255)
    monkeypatch.setattr(calibrate, "_take_arm", lambda arm, purpose, ttl: ("token", True))
    monkeypatch.setattr(calibrate, "_give_back", lambda arm, token, ours: given.append((arm, token, ours)))
    with pytest.raises(PermissionError):
        calibrate.calibrate("arm1", ["side"])
    assert given == [("arm1", "token", True)]


def test_ee_rotation_without_a_full_pose_is_a_proper_frame_on_the_tool_axis():
    import numpy as np
    from hub import calibrate

    class NoRpcArm:                       # like the SO-101 driver: no rpc, only the tool axis
        def __getattr__(self, item):
            raise AttributeError(item)

        def tool_axis(self):
            return np.array([0.2, 0.1, -0.97])

    r = calibrate.ee_rotation(NoRpcArm())
    assert np.allclose(r.T @ r, np.eye(3), atol=1e-9) and np.isclose(np.linalg.det(r), 1.0)
    axis = np.array([0.2, 0.1, -0.97]) / np.linalg.norm([0.2, 0.1, -0.97])
    assert np.allclose(r[:, 2], axis)


def test_arm_vertical_of_an_arm_without_the_piper_model_is_its_base_z():
    import numpy as np
    from hub import calibrate

    class SO101Like:
        profile = {}

        def __getattr__(self, item):
            raise AttributeError(item)

    assert np.allclose(calibrate.arm_vertical(SO101Like()), [0, 0, 1])
    tilted = SO101Like()
    tilted.profile = {"frame": {"vertical_m": [0, 0.707, 0.707]}}
    assert np.allclose(calibrate.arm_vertical(tilted), [0, 0.7071, 0.7071], atol=1e-3)


def test_a_run_that_took_the_arm_itself_leaves_it_folded_and_a_callers_arm_at_its_start():
    """2026-12-16: four recalibrations by the watcher left two arms stretched out, unleased, for hours."""
    from hub import calibrate

    class Arm:
        def __init__(self, fold_fails=False, back_fails=False):
            self.did, self.fold_fails, self.back_fails = [], fold_fails, back_fails

        def move_to(self, xyz):
            if self.back_fails:
                raise RuntimeError("tracking")
            self.did.append("start")

        def to_zero(self):
            if self.fold_fails:
                raise RuntimeError("no tracking response")
            self.did.append("zero")

        def hold(self):
            self.did.append("hold")

    arm = Arm()
    calibrate._leave(arm, [0.3, 0.0, 0.8], ours=True)
    assert arm.did == ["start", "zero"]
    arm = Arm()
    calibrate._leave(arm, [0.3, 0.0, 0.8], ours=False)
    assert arm.did == ["start", "hold"]                        # the caller goes on from where it was
    arm = Arm(back_fails=True)
    calibrate._leave(arm, [0.3, 0.0, 0.8], ours=True)
    assert arm.did == ["zero"]                                 # the last pose's move failed: still folded
    arm = Arm(fold_fails=True)
    calibrate._leave(arm, [0.3, 0.0, 0.8], ours=True)
    assert arm.did == ["start", "hold"]
