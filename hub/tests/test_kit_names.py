"""One clone is enough: what scripts under api/ take from the robot kit is in vendor/kit (operator, 2026-12-18).

Older scripts put their arm profile's "checkout" on sys.path and import the kit by its own names, or open its
files by path. The folder that comes with the repository has to answer all of that, with the hub's current code.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
KIT = ROOT / "vendor" / "kit"
OPENED = ["robot/cone-e-description/robot-welded-base-and-lift.mjcf", "robot/arm/urdf/piper_description_left.xml",
          "robot/arm/arm.py", "robot/arm/ik_solver.py", "robot/cone_e.py", "rollout/right_joint_motion.py",
          "src/configs/safety.json"]


def test_every_kit_file_a_script_opens_by_path_is_in_the_clone():
    assert [p for p in OPENED if not (KIT / p).is_file()] == []


def test_the_kit_names_are_the_hubs_own_current_files_not_a_second_copy():
    links = [p for p in KIT.rglob("*") if p.is_symlink()]
    assert len(links) >= 10
    for link in links:
        target = link.resolve()
        assert target.exists(), link
        assert (ROOT / "hub" / "rt") in target.parents, f"{link} leaves hub/rt"


def test_the_kit_modules_import_from_the_clone_alone(tmp_path):
    pytest.importorskip("mujoco")
    pytest.importorskip("mink")
    code = ("import sys; sys.path.insert(0, sys.argv[1]); sys.path.insert(0, sys.argv[2])\n"
            "from robot.arm.ik_solver import SingleArmIK\n"
            "from rollout.right_joint_motion import RightJointMotion, JointPathGuard, HOLD_KP\n"
            "ik = SingleArmIK(sys.argv[2] + '/robot/cone-e-description/robot-welded-base-and-lift.mjcf',\n"
            "                 joint_names=[f'left_arm_joint{i}' for i in range(1, 7)])\n"
            "JointPathGuard(ik.forward_kinematics, None, config=sys.argv[2] + '/src/configs/safety.json')\n"
            "print('ok')\n")
    done = subprocess.run([sys.executable, "-c", code, str(ROOT), str(KIT)], cwd=tmp_path, capture_output=True, text=True)
    assert done.stdout.strip() == "ok", done.stderr[-800:]


def test_a_new_bench_is_pointed_at_the_kit_modules_of_its_own_clone(tmp_path):
    from hub import newsite
    (tmp_path / "vendor" / "kit").mkdir(parents=True)
    arms = tmp_path / "site" / "arms"
    arms.mkdir(parents=True)
    for name in ("piper.example.json", "so101.example.json"):
        (arms / name).write_text((ROOT / "site" / "arms" / name).read_text())
    newsite.write(tmp_path, "labz", "piper")
    arm = json.loads((arms / "arm1.json").read_text())
    assert arm["checkout"] == str((tmp_path / "vendor" / "kit").resolve())
    assert newsite.kit_of(tmp_path, "/somewhere/else") == "/somewhere/else"     # a lab's own kit still wins
