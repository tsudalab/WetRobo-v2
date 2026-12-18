"""The planner keeps to the arm's own branch for a small move, and inside how far each joint really turns (2026-12-03)."""
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from hub import registry                       # noqa: E402
from hub.motion import Arm, ROOT as HUB_ROOT, SITE_IN_LINK6   # noqa: E402

MJCF = HUB_ROOT / "hub/rt/cone-e-description/robot-welded-base-and-lift.mjcf"


def offline_arm(name, q0, profile=None):
    """The real model and profile, no robot connection."""
    from hub.rt.ik_solver import SingleArmIK
    a = object.__new__(Arm)
    a.name = name
    a.profile = profile or {x["name"]: x for x in registry.arms()}[name]
    a.ik = SingleArmIK(str(MJCF), solver_dt=0.01, joint_names=[f"left_arm_joint{i}" for i in range(1, 7)],
                       ee_frame="left_arm_ee")
    a.ik.init(np.asarray(q0, float))
    a.q = lambda: np.asarray(q0, float).copy()
    a.ee = lambda: np.asarray(a._fk_pose(np.asarray(q0, float)).translation())
    from scipy.spatial.transform import Rotation
    a.tool_axis = lambda: (np.asarray(a._fk_pose(np.asarray(q0, float)).rotation().as_matrix())
                           @ Rotation.from_euler("xyz", SITE_IN_LINK6).as_matrix().T[:, 2])
    return a


pytestmark = pytest.mark.skipif(not MJCF.is_file(), reason="needs the arm model")


def test_a_short_lift_keeping_the_rotation_stays_on_the_arms_branch():
    # arm1, 2026-12-02 close01: lifting 10 cm while keeping the measured rotation swung the shoulder 3.1 rad
    # onto another branch and moved the microscope; the local answer reaches the point a few degrees off.
    q0 = [0.53924, 2.66341, -2.45049, -0.34121, 0.92068, -2.28067]
    a = offline_arm("arm1", q0)
    up = np.asarray(a.profile["frame"]["vertical_m"], float)
    up /= np.linalg.norm(up)
    site = np.asarray(a._fk_pose(np.asarray(q0)).rotation().as_matrix())
    plan = a.plan_path([a.ee() + 0.10 * up], tool_rotations=[site])
    stage = plan["stages"][0]
    assert plan["valid"]
    assert np.max(np.abs(np.subtract(stage["q"], q0))) < 0.6
    assert stage["rotation_error_deg"] < 15


def test_joint_ranges_keep_inside_the_measured_reach():
    profile = dict({x["name"]: x for x in registry.arms()}["arm1"])
    profile["reach_rad"] = {"6": [-2.5, 1.0]}
    a = offline_arm("arm1", [0.0] * 6, profile)
    assert a.joint_ranges()[5].tolist() == [-2.5, 1.0]
    profile.pop("reach_rad")
    assert a.joint_ranges()[5].tolist() == [-3.0, 3.0]
