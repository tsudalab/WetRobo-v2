# Joint-bound recovery required before microscope flask task

Operator explicitly requested recovery, then return toward the morning approach direction and reach straight to the flask cap or body. The pending task remains laying the flask broad face on the microscope. No actuator commands were issued during this recovery investigation.

## Fresh state

At hub timestamp 1792369070.7753747, arm1 was stationary, gripper open at 0.9914, and joint 5 remained at approximately -1.21585 rad. The runtime IK model lower bound is -1.2 rad; the full measured diagnostic gives an excess of 0.0158486843 rad (0.9080627 degrees). Torque headroom was 1.731 Nm. Flange was inside the configured Cartesian workspace.

Exact bound diagnostic: `experiments/camera_near_flask/run11/joint_bounds.json`.
Current settled view: `experiments/camera_near_flask/run12/morning_route_baseline`.
Last executed move: `experiments/camera_near_flask/run11/cap_hover1/report.json`.
That move passed native and articulated preflight but settled beyond the joint 5 model boundary. No cap grasp followed.

## Existing code and missing capability

- `experiments/molmo_er_grasp/validate_pose.py::nominal_commands` includes measured start as its first sample. `plan_pose` checks every sample against runtime model joint ranges. Thus even an inward recovery path is rejected from the current start. This check was not changed or skipped.
- `/home/user/src/google/wetrobo-hub/hub/motion.py::Arm` exposes ordinary Cartesian/pointing movement and guarded joint methods, but no dedicated joint-bound recovery API was found. Direct joint dispatch was not used to avoid the rejected preflight.
- `/home/user/src/google/wetrobo-jev/rollout/right_joint_motion.py::JointPathGuard(recovery=True)` measures violations of the Cartesian workspace, not joint-angle limits. Its recovery switch therefore does not establish authorization or validation for this joint-bound case. It was not invoked.
- `/home/user/src/google/wetrobo-hub/hub/tool_roll.py` rejects a measured start outside joint limits. Wrist roll also requires hardware capability unavailable for this task.

An operator-supported physical recovery or a reviewed hub joint-bound recovery capability is needed. Do not widen limits, clamp the measured start to a fictitious in-range value, bypass the preflight, change gains, reset/home/park blindly, or use a direct RPC command as a substitute.

## Resume after recovery

Recheck measured bounds, own lease, fresh imagery and accepted calibration. Use the morning approach direction requested by the operator. The fixture-image match to the exact morning pose failed (patch shifts [4,1] and [7,0] pixels), so remeasure current target/fixture placement instead of replaying the old coordinates. The wrist currently occludes much of the flask; inspect both fingers before closing. Keep the cap from pointing straight down and verify full broad-face support before releasing.
