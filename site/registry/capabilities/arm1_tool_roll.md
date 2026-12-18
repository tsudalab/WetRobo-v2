# arm1 axial tool rotation: configuration and evidence

Record corrected 2026-10-19 after labowner pointed out prior isolated finger rotation.
The old profile phrase "joint 6 is welded" was an unsupported physical diagnosis.
This document changes no actuator setting, capability gate or guard.

## Current configuration

Read `arms/arm1.json` at runtime. Since 2026-10-23, by the operator's decision,
joint 6 (index 5) is in `driven_joints` **by default**: it is part of normal
control, and `roll_tool` may use it within the registered
command interval (`tool_roll_joint_rad`). Do not treat it as disabled or plan
around it; a profile without index 5 is a mistake to report, not a setting to
respect. (Until 2026-10-23 the profile held indices 0--4 only.)

The 2026-10-23 continuous trial retained a repeatable positive-direction plateau
near -0.94 rad. Runtime `pose_preserve_joints=[5]` now keeps the enabled wrist at
its measured angle during go_zero/go_home/park, rather than driving through that
unqualified region to wrist zero. This does not disable roll. Other joints retain
their normal fixed-pose behavior and all native guards remain active.

Current evidence: `experiments/joint6_continuous/forward45` and `reverse45b`
measured +44.602/-44.236 degrees from single 5-second trajectories, 150 samples
each, no internal command stops, other joints unchanged, wrist peak 0.205/0.211 Nm.
Total API times were 14.263/13.806 seconds including planning and settling.
`continuous30b` reproduced a positive-direction tracking stop; the cause is not
proven mechanical. Full-range or loaded continuous rotation remains unverified.

## Measured capability and failures

Evidence paths below are relative to `workspaces/labowner/work/` in this hub.
Shared method: `methods/operator_qualified_flask_gripper_roll_20261017/method.json`
(also available through the `methods` tool).

| Evidence | Observation | Scope |
| --- | --- | --- |
| `experiments/microscope_stack/run04_roll_trial/trial/report.json` and `positive_trial/report.json` | Requested -0.05/+0.05 rad; measured approximately -0.04304/+0.04479 rad, other five joints unchanged | Small isolated response in the tested empty-hand pose, 2026-10-17 |
| `experiments/microscope_stack/run04_roll_trial/alignment_roll/report.json` and `alignment_finish/report.json` | Approximately +44.548 degrees total measured rotation; re-observation and replanning after a stop around +37.638 degrees | Successful axial rotation, not one uninterrupted command; final target error about 0.452 degrees |
| `experiments/microscope_stack/run06_aligned_body/roll2/report.json` | `insufficient_joint6_progress` | Response was not consistently sufficient across tested poses/conditions |
| `experiments/molmo_er_grasp/run09_alignment/joint6_capability_audit.json` | Normal API exclusion; no independent evidence of mechanical welding | Read-only software audit, not an actuator trial |

The successful experiments used the existing operator-authorized temporary
qualification procedure with public motion guards, then restored the normal
profile. Historical success does not itself register or qualify a new motion.
Do not reinterpret the separate pointing-alignment trial (14.33-degree tilt from
down in `experiments/grasp_alignment/run01/summary.json`) as the axial-roll trial.

## Limits and unknowns

`experiments/molmo_er_grasp/roll_api/limit_profile_proposal.json` proposes a
conservative interval [-2.0944, +2.0944] rad from model/driver bounds. It does not
establish physically tested endpoints or reliable travel throughout that interval.
Do not describe approximately +/-120 degrees as a measured full operating range.
Full physical travel, continuous 360-degree rotation, and
cap turning with a loaded grasp are not established by these records. A sequence
with regrasping also needs its own verified procedure; it is not an achieved result.

## Before answering a capability question

1. Separate current API/configuration, measured success, measured failure, and
   unknowns. Identify which of these actually blocks the requested operation.
2. Search `know`/`methods` for the joint and operation, and inspect both successful
   and failed execution reports. If the operator recalls prior motion, retrieve
   that episode before explaining it as a different kind of motion.
3. Resolve contradictory prose against dated measurements. If it remains
   unresolved, state the uncertainty; neither "physically fixed" nor "fully
   operational" follows from a software flag or one trial.
4. Preserve current capability gates, lease and all motion guards. Correcting
   records does not authorize actuator enablement or a diagnostic movement.
