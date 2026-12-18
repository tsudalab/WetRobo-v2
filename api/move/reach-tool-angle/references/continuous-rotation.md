# Continuous rotation, physically checked 2026-10-23

`Arm.roll_tool_continuous(angle_deg, camera, duration_s=5)` sends one bounded
minimum-jerk trajectory through the native executor. The full mounted gripper
sweep is checked first. Torque, tracking (0.30 rad), workspace, lease, stale-start,
no-response and fault cleanup remain active. The 0.15 rad bound applies to adjacent
commands in continuous mode; ordinary joint moves retain their total segment cap.
Only an isolated sixth hinge, registered command bounds and a pose validator can
use continuous mode. There is no automatic retry or endpoint correction.

Use the installed hub executor through the public Arm API. The verifier imports
`hub.rt.right_joint_motion`, the same runtime backend used by Arm; no robot-kit
checkout or legacy rollout import is required. On2026-10-28 the old path search
failed before Arm construction. After fixing that reference, labowner's body77_roll
trial reached -59.649degrees for a -60degree empty-hand request. The trial wrapper
also retains child stdout/stderr when startup fails before producing a receipt.
This verifies the empty rotation adapter, not a body grasp or loaded rotation.

Returns measured `achieved_angle_deg`, `remaining_angle_deg`, `reached`, native log,
timings and trajectory samples. Faults retain partial measurements in
`ToolRollRefused.report`. Default endpoint acceptance is 0.5 degrees; up to 1 degree
requires an explicit `endpoint_review`. Acceptance never changes reported travel.
`duration_s` times the command trajectory, not planning, bring-up, settling or
image review. A final read after settling does not dispatch a new command and
therefore does not require the scene to remain younger than the dispatch window.

## One result for capture, review, rotation and final views

```python
from reviewed_trial import run_trial
result = run_trial(session_config, angle_deg=-45, output=run_dir, reviewer=review_images)
```

The callback receives the fresh all-camera snapshot and run directory. It must
inspect every panel, then return the exact observation path, reviewed camera names,
reviewer, notes, `empty_gripper` and `free_rotation_region`. Capture alone is not
approval. The CLI prints the snapshot and waits for that bound `review.json`;
timeout or refusal dispatches nothing. Angle and output change per trial; arm,
calibrated planning camera, camera list, duration and endpoint criterion live in a
session config. Each stage, numerical receipt and image link is in one report.

```sh
python move/reach-tool-angle/scripts/reviewed_trial.py --config SESSION.json \
  --angle-deg -45 --output RUN
```

Labowner's short bench alias is
`move/joint6_continuous/reviewed_trial.py --angle-deg -45 --output RUN`.
The wrapper was used for reverse45, forward45 and reverse45b. It never retries a
fault or silently revisits an existing output directory.

## Measured scope and important limitation

In `move/joint6_continuous/forward45` and `reverse45b`, requested +45/-45
degrees produced +44.602/-44.236 degrees. Each had 150 command samples spanning
4.965/4.966 seconds, without internal command holds. Maximum sample gaps were
38.45/36.77 ms. Full API calls took 14.263/13.806 seconds, excluding wrapper image
review. Other five encoder readings were unchanged. Wrist peak absolute torque
was 0.205/0.211 Nm, and maximum tracking error was 0.0590/0.0640 rad.
All-three-view images showed an empty gripper rotating clear of fixtures.
Angles are encoder measurements, not independent optical angle metrology.

Positive travel around q6=-0.94 rad stalled and tripped the unchanged tracking
guard in continuous30b. This reproduces earlier directional plateau evidence;
its mechanical/firmware cause remains unresolved. Do not command repeated motion
through it or call the model interval +/-2.0944 rad a proven physical range.
45-degree strokes were tested in a region away from that plateau. Single-direction
360 degrees cannot fit the registered command interval and was not attempted.
Loaded rotation and a 360-degree bottle regrasp loop remain separate validation.

The arm remains registered with all six joints driven. This bench's
`pose_preserve_joints=[5]` retains the enabled wrist in go_home/park because travel
to wrist zero crosses the unresolved plateau. This is a fixed-pose policy, not an
actuator disable. The policy has a regression test and was physically used for
parking; joints 1-5 ended near zero with 0.0546 rad worst residual, so exact zero
was not achieved. Another bench must derive its own configuration and evidence.

Fast start: reuse accepted camera registration, own a lease, inspect the fresh
empty free region, read current wrist limits and known directional faults, then
call the combined trial. No measured coordinates or joint angles are replayed.
