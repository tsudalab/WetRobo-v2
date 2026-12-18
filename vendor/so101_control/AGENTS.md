This directory operates a REAL SO-101 through its native LeRobot serial backend.

## Preferred execution: minimize LLM decisions

The user says LLM thinking is the main delay and almost no correction is needed
until the final approach. Use the resident API at http://127.0.0.1:8091:

    from api_client import Arm
    arm = Arm()
    view = arm.prepare_grasp("フラスコ 横置き")  # RGB/depth + relevant knowledge
    arm.resume()               # after scene review, only if STOP needs clearing
    result = arm.approach(reviewed_moves, idempotency_key="unique-stable-key")
    # Review result["overview"] once, at the final approach.
    view = arm.prepare_grasp("フラスコ 把持")  # final pose
    # Interpret each actual finger from this image to create judgment.
    result = arm.grasp_reviewed(view, judgment,
                               idempotency_key="another-stable-key")
    # Verify that the OBJECT followed the lift in result["overview"].
    arm.stop("Finished; holding torque preserved")

Read API.md for units/options when needed. Python client is stdlib only.
For a new manipulation or failure, use arm.knowhow(task_or_failure) or
`python knowhow.py 'フラスコ 空振り'` BEFORE inventing another procedure.
This reads metadata from 65 Piper methods + 25 skills and returns a few adapted
lessons with source hashes. Indexing/retrieval is not full-source reading or
physical validation. Read a source when detail is needed or its hash changed.
Ten adapted lessons are in piper_knowhow.json. Do not execute Piper bring-up,
CAN, leases, old coordinates, opening ratios or calibration against this SO101.

Piper lessons that apply now:
- Review each actual finger against opposing target sides, height overlap and
  the gap. Projected parallel lines, a midpoint and total load are insufficient.
- A tilted closing axis and a rotating jaw can change contact height on closure.
  keep_pitch does not hold the physical jaw contact points fixed.
- After empty closure/one-sided contact/object displacement, invalidate the old
  goal. Lift physically clear before lateral correction; relocalize and review.
  Do not repeat the in-place close that already pushed the flask.
- Local image fit needs held-out and independent physical validation in its
  current region/orientation. visual_cap_align.py is a historical experiment
  with scene-specific pixels, a tracking-reference bug and no independent
  validation. Do not use it as a production grasp controller.
- Contact candidate is not object lift. Verify the same object follows.
grasp_reviewed packages explicit image interpretation; it adds no LLM call and
does not ask the user for routine approval. Unknown/one-sided geometry returns
review_required without dispatch. Raw phase/grasp_lift remain available for
already reviewed sequences; their availability is not a geometry check.

Arm.phase(steps, idempotency_key=...) handles general reviewed sequences.
Each phase executes/polls/captures locally without intermediate LLM calls and
returns a compact result. If a contact/residual gate interrupts a phase, the
synchronous helper captures a terminal image itself. Do not inspect/reason after
every small move. Coarse Cartesian approach defaults to one pass, 20 mm MODEL
tolerance; displacements within tolerance are skipped. Specify tighter tolerance
for small final corrections. Grasp/lift stops before ascent if contact is absent.
Contact candidate and model ascent are NOT verified object grasp/lift.
Helpers never automatically retry motion or clear STOP.
When using the tool orchestrator, execute/poll the phase and forward its overview
with view_image within the SAME functions.exec call; avoid an extra model turn
just to interpret an image path.

API calls have durable idempotency keys. After a timeout query the SAME job/key;
do not duplicate motion. The API owns arm.lock, serial and RGB/RGB-D camera workers.
Do not run legacy serial/camera scripts concurrently. STOP is independent of the
motion worker. API resume only checks/clears STOP; it never enables a motor.
Current state: Arm.state(); overview: Arm.observe(); logs/jobs/STOP:
/home/user/.local/state/so101-control/. Do not assume historical poses are current.

## Persistent hardware constraints

- User authorized action-angle clipping to remain disabled:
  max_relative_target and reference_lead_limit_degrees are null in
  control_policy.json. Do not silently restore them. Preserve actual hardware
  fault, current, thermal, travel and reviewed-workspace protections.
- Hands-clear confirmation already received. Do not ask again without NEW
  evidence of touching or entering the movement area. Inspect current views and
  telemetry before a newly reviewed motion.
- Never robot.connect/configure, reset calibration, unlock EEPROM, or use the
  Piper/WetRobo/CAN/RPC backend. Original holding goals survive startup.
  Temporary gains/profiles must be restored after segments. Never disable torque
  without considering gravity/support, or clear a hardware fault by a new goal.
- Positive wrist-roll repeatedly stalls near -96 degrees. Reverse tested to
  -155.736 (near URDF bound, not physical maximum). API blocks positive crossing
  of -98. Do not push through or increase force; resistance remains unresolved.
- Original unloaded gripper binding resolved after disassembly/reassembly;
  mounted motion near 0.8..32% works. Full servo travel is not certified.
  All six motors now hold; never use old torque-off/zero-goal recovery procedures
  unless a NEW diagnosis requires them. Re-enabling a motor always needs a
  verified current-position holding goal first.
- Raw temperature has checksum-valid intermittent spikes. User independently
  reports no warmth. thermal-monitor=firmware verifies manufacturer's unloading
  bit 2 and max <=70 C, preserves hardware fault checking, logs raw readings and
  omits only the extra raw-temperature cutoff. Do not change manufacturer
  protections. Default standalone mode remains temperature.
- Absolute model finger/camera alignment has centimeter-scale error. Wrist camera
  was remounted and both external cameras/rack moved repeatedly. Old absolute
  target coordinates and camera extrinsics are
  stale. move_by is relative robot_model metres, NOT calibrated grasp-center
  motion. By default it preserves wrist joint angles, NOT tool orientation.
  move_by keep_pitch:true compensates wrist flex to preserve pitch; pure vertical
  translation preserves the tool axis. Horizontal yaw may change. Joint limits
  still apply; use preview. Current wrist flex is near its upper bound.
- Gripper percent is 0 closed, 40 currently allowed upper range. Joint units are
  degrees, not Piper radians. Slow closing/contact preload options are documented
  in API.md; never raise force to mask misalignment.

Use uv with /home/user/miniforge3/envs/lerobot/bin/python for server/controller
work. Tests use unittest and do not open hardware. move_compliant.py and
gripper_contact.py are the controllers shared by the API and legacy CLIs.
State/configuration are persistent; no reset/recalibration is needed for API use.

## Depth observations

Arm.observe()/prepare_grasp now return depth, depth_overview and camera_capabilities.
RealSense D405 uses its SDK for RGB + aligned metric stereo depth. Record3D uses
one subprocess in ~/.local/share/so101-control/record3d-env, with Record3D 1.4
and NumPy 1.26.4 (requirements-record3d.txt); NumPy 2 caused SDK frame errors.
LiDAR is device_type 1, TrueDepth 0, read from each received frame.
An attached iPhone without an app USB stream is reported unavailable; it is never
replaced by old frames. The two UVC front/wrist cameras are RGB-only. Do not call
their images measured depth or invent a depth map.
Only the API owns these cameras. Do not launch a competing Record3D session or
RealSense pipeline. Source identities are in depth_devices.json. Raw depth is
saved in metres; zero/nonfinite is missing. No inpainting is applied.
Depth frames remain in their camera coordinates. No accepted camera-to-robot
registration exists for the changed scene; a depth value alone is not a robot
motion target. Transparent flask walls can return background/missing depth.

## Evidence, only read when relevant

Historical chronology (including superseded torque-off states):
evidence/operation_history_before_fast_phases_20261020.md.
Hardware repair: repair_results.json, reassembly_grasp_review.json.
API benchmarks and original 71-test validation: api_validation.json.
The latest fast-phase retry is recorded in fast_phase_validation.json.
Earlier tube grasp: new_cameras_grasp_review.json verifies a short following lift,
not full rack extraction. The tube was subsequently returned and released for
the flask task (job 87ef277dfdb94ffd9415e9786dad0e01).
LATEST 2026-10-20: flask grasp remains unachieved. Three closes reached the empty
baseline and pushed/rotated the flask. Empty hand is open and has retreated.
User redirected work to Piper knowledge reuse and real depth observations.
Robot is STOPped, all six torques enabled, no fault flags, NO object held.
Positions: pan -19.3846, shoulder 23.7363, elbow -15.6484, wrist flex 85.0989,
wrist roll -110.9890 degrees, gripper 31.0918 percent. Always refresh state/images.
Flask receipts: evidence/flask_20261020/. Knowledge audit:
evidence/piper_knowhow_review_20261020.json. RGB-D restart preserved holding goals
and torque: evidence/depth_api_restart_20261020.json. Forty related offline tests
passed. Record3D reception was repaired by isolating the SDK from NumPy 2;
evidence/record3d_receiver_fix_20261020.json records the actual frames.
Read current camera_capabilities and depth_source; a connected phone or a
changed RGB viewpoint alone does not verify rear LiDAR mode.
Rear LiDAR subsequently VERIFIED after the user stopped streaming, switched
camera and restarted it: device_type 1, depth 192x256, RGB and metric depth
received through Arm.observe(). Current evidence:
evidence/depth_lidar_20261020_01/frames.json and depth_preview.mp4.
The phone was moved during this setup; robot-frame extrinsics remain unknown.
Fast-FoundationStereo is installed separately in ffs-env with official source
/home/user/src/Fast-FoundationStereo. fast_stereo.py runs saved pairs only.
CPU demo verified ~1.82 s/pair at 480x270, 4 iterations, max_disp 192; no CUDA GPU
on this PC. Evidence: evidence/fast_stereo_demo_20261020_02/. This is an official
sample, NOT live robot data or ground-truth accuracy. At the trial D405 was absent
from USB enumeration and observe failed for missing RealSense frames.
Stereo capture support was added in source, but is NOT active or hardware-tested:
realsense_stereo defaults false. After reconnect, enable it in depth_devices.json,
restart preserving holding state, then verify synchronized stereo_pairs in observe.
Never pass front/wrist RGB as if they were a calibrated D405 stereo pair.

Before this grasp, user's "default position" request was interpreted explicitly
as the pre-approach standby pose, reached and verified in
default_return_validation.json. It is not encoder zero or a calibrated home.
To return while holding an object, first review where it can be supported and
released; do not blindly replay a return with a payload.

## Latest 2026-10-21 tube retry
D405 is intentionally elsewhere. depth_devices.json realsense_optional=true allows
fresh front/wrist RGB and Record3D LiDAR without it. USB IDs/extrinsics unchanged.
API restarted preserving all holding goals and torque; sole owner remains API.
Tube attempt FAILED: one full close reached empty baseline but hooked cap and
tilted rack; release restored support. Repositioned partial closes to 18 and 12%
detected no contact, so no trial ascent ran. Wrist projected overlap falsely
suggested bilateral contact; side view showed fingers offset from cap. Do not
repeat those judgments or coordinates. Camera receipt skew sometimes >200ms
causes observation failure/STOP even after completed movement; query job and
recapture, never replay the movement. Final open hand retreated upward, STOPped,
all torque retained; tube remains supported in rack. No object lift verified.
Evidence and current pose: evidence/tube_retry_20261021/final-state.json.
