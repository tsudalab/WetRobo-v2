# The robot kit's modules, under the kit's own names

Before 2026-10-24 the arm was driven through a separate repository, the robot kit, checked out beside the hub.
The hub has run on its own code since then: what it needed of the kit was copied into `hub/rt/` and is kept
current there. Scripts written before that, and the code records of older units under `api/`, still import the
kit by its own names and take its files by path, through the arm profile's `checkout`:

```python
sys.path.insert(0, profile["checkout"])
from robot.arm.ik_solver import SingleArmIK
from rollout.right_joint_motion import RightJointMotion, JointPathGuard
SingleArmIK(str(Path(profile["checkout"]) / "robot/cone-e-description/robot-welded-base-and-lift.mjcf"), ...)
```

This folder is that checkout, so one clone of the repository is enough. `hub/newsite.py` writes its path into a
new bench's arm profile (`"checkout"`).

| here | what it is |
|---|---|
| `robot/arm/ik_solver.py`, `robot/arm/arm.py`, `robot/arm/native_gripper.py`, `robot/arm/urdf/`, `robot/arm/left_gripper_cal.json`, `robot/cone_e.py`, `robot/rpc.py`, `robot/cone-e-description/`, `rollout/right_joint_motion.py`, `rollout/endpoint_settle.py` | links to the hub's own copies in `hub/rt/`: one file, the current one |
| `src/configs/safety.json` | the kit's file as it was (kit branch, 72fce601, 2026-10-20); old callers pass its path, and nothing in the hub reads it |
| `rollout/__init__.py` | makes `rollout` a package; the kit's own imported its teleoperation controller, which is not here |

Only what a script under `api/` imports or opens is here. The kit's teleoperation, data collection and experiment
folders are not. New code uses the hub's API (`hub.motion.Arm`), not these names.

The linked modules import `hub.rt`, so the repository's root has to be on `sys.path` as well; scripts that take
`--hub-root` already put it there.
