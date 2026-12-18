SO-101 control repair — 2026-10-20

Current entrypoint: resident API at http://127.0.0.1:8091; read AGENTS.md and API.md.
It owns the serial bus and cameras. Do not run a standalone runner concurrently.
Arm.prepare_grasp retrieves fresh RGB/available metric depth and relevant Piper
knowledge; Arm.grasp_reviewed uses explicit per-finger image interpretation.
The standalone repair-runner notes below are historical/controller reference.

Supported runner: move_compliant.py (read-only preview unless --execute is given).
This connects through the existing native LeRobot bus without robot.configure.
Saved calibration and hardware fault/current/thermal/range protections remain in
use. All motors must already be enabled and holding. Torque stays enabled at
exit. No EEPROM persistence is unlocked.

Persistent software preferences are in control_policy.json. Per the user's
2026-10-20 request, max_relative_target is null: ACTION_LIMIT_DEG and the old
reference-lead angle cap are disabled. Both the supported motion runner and the
diagnostic script use this policy. This preference applies to these controllers;
it does not change unrelated programs or motor firmware.

Operational profile: P32, D32, I0; servo velocity 100, acceleration 2. Existing
holding goals are preserved to avoid gravity-induced drift from repeatedly
capturing the actual position. Duration scales with the requested movement,
with a nominal peak trajectory speed of 5 degrees/s and a 1.5 s minimum.
Single-joint 4-degree segments take 1.5 s of planned trajectory time, previously
10 s. Completion allows 2.5 degrees of tracking error and waits 0.25 s.
Reviewed segments may be up to 24 degrees and 100 mm of tool displacement.
Wrist roll permits up to 45 degrees per reviewed segment at the same speed;
4- and 12-degree wrist-roll moves completed. Long wrist-roll attempts have not
completed: temperature anomalies and then a current guard interrupted them.
Simultaneous shoulder/elbow 24-degree motion completed in 9.27 s, with measured
movement of +24.26/-22.59 degrees.
These are geometric planning bounds, not relative command-error clipping.
When needed, elbow motion creates 5 mm clearance before the shoulder starts.
The default is an upward/horizontal envelope. --simultaneous permits coordinated
shoulder/elbow motion after path review. --tip-floor-z-m supplies an explicit
reviewed lower height boundary in robot coordinates, checked both along the
planned path and against measured positions. Neither option removes the spatial
envelope or hardware checks. A grasp needs its own contact-aware controller.

Each run restores original servo gain/profile registers. A completed run keeps
its final position target. The profile is applied per move, not saved to motor
EEPROM. The earlier integral-control experiment remains diagnostic only;
startup transients make PD the operational profile.

Strict packet validation rejects incorrect IDs, lengths and hardware error bits.
One validated 15-byte feedback block per motor supplies control telemetry.

Runtime:
/home/user/miniforge3/envs/lerobot/bin/python
Execute with uv run --no-project --python using that runtime; wrap with
sg dialout -c for serial access from this session.

Offline checks, from this directory:
uv run --no-project --python /home/user/miniforge3/envs/lerobot/bin/python -m unittest test_control_fixes test_strict_telemetry test_startup test_action_policy test_temperature_verification test_firmware_monitor

Shared lock, STOP file and new run reports:
/home/user/.local/state/so101-control/
Create STOP there to stop the controller loop. Hardware faults are preserved;
new position commands are never used to clear them. Do not access the serial
device from another program while this controller owns the arm.

repair_results.json distinguishes measured results from pending verification.
Coarse camera registration has independent motion evidence. Its uncertainty
still requires visual refinement for contact. The tube has not been lifted.

Temperature telemetry: isolated high values (68/91 C base, 86/150 C wrist) occur
in checksum-valid packets and quickly return to normal. A 500-sample read-only
followup showed base 34-36 C and no hardware faults. The user independently
reported no warmth. The root cause is unconfirmed; high readings remain logged.
inspect_telemetry.py provides a read-only, packet-recorded diagnostic.

The default temperature monitor stops at 10 C below the hardware limit. An
abrupt spike after a cool baseline can receive a one-second read-only check;
another high reading or hardware fault stops the run. The current task uses
--thermal-monitor firmware instead: every motor must have thermal unloading
enabled and a hardware maximum temperature <=70 C. Hardware fault flags,
current/load, voltage, encoder and geometric checks still apply. This mode
omits only the extra raw-temperature threshold, not manufacturer protection.
No EEPROM/protection configuration has been changed. All raw readings remain
in reports; firmware mode is explicitly selected, not the default.

Wrist roll subsequently stalled near -96 degrees and exceeded the extra
50-raw current guard. The user sees no cable tension or pinch. Shoulder/elbow
motion succeeded with the wrist held. Wrist diagnosis is still in progress.
Reverse wrist motion of 7.82 degrees succeeded with peak current 3 raw. A
forward retest stopped at -96.13 degrees with current 51 raw and no hardware
fault. After stopping, 60 read-only samples showed wrist current 1-2 raw and
all hardware status flags zero. Visual inspection of housing/mount contact is
pending; do not force another positive rotation through this angle.
Original servo settings are restored; the empty arm remains enabled/holding.

Manufacturer register source:
https://ftservo.github.io/ftservo-wiki/reference/parameter/memory-sts/

Latest reverse-range test: -45 and -14.3 degree commands completed. Actual
wrist rotation was -58.90 degrees, from -96.835 to -155.736 degrees. The
reviewed endpoint is near the URDF lower bound (-157.21 degrees); no physical
end stop was probed. Positive-direction resistance near -96 degrees remains
unresolved. The empty arm is holding; original settings were restored.

Grasp attempt and current state:
The gripper opening command produced no useful opening. Software load guard
stopped at 184 raw PWM and 16 raw current; all manufacturer fault flags were
zero. Gripper gains/profile were restored. Wrist rotation to -110.989 degrees
completed. At the user request, release_gripper.py disabled only motor 6; all
five arm motors remain enabled. The user then reported that the unpowered
gripper catches/does not open by hand and confirmed hands removed. A 1000-sample
read-only trace recorded only 2020-2036 encoder ticks (1.41 degrees span).
STOP remains and gripper torque remains off pending physical inspection. Do
not command a grasp or re-enable against a stale target. The tube was not
touched, grasped or lifted. Latest image shows a person close to the arm.

gripper_contact.py is a preview-by-default opening/closing controller with
load/current/stall contact detection. Its five offline contact tests passed.
Actual grasp contact detection and holding have NOT been validated on an
object because the gripper could not open. Its contact candidate result is
not proof of a grasp; camera verification and a short test lift are required.

Detached-servo followup: after user disassembly and supported placement,
test_detached_servo.py completed a 12-degree outward/return request. Measured
-11.69/+11.16 degrees, current <=1 raw, drive <=52 raw, all status flags zero.
Four offline priming tests passed, including stale-zero-goal, hardware-fault,
readback-mismatch and moving-servo cases. Motor 6 was disabled again and other
five holding goals remained unchanged. Assembly/mounting interference is a
candidate; full travel and the original blocked sector have not been tested.
The gripper and wrist camera mount are currently detached. Keep STOP until
the next reviewed test or verified reassembly; no grasp is currently possible.

FINAL STATE AFTER REASSEMBLY/GRASP FOLLOWUP (supersedes earlier latest notes):
Mounted gripper motion is working, including closing near 0.8% and reopening
32%; no repeat of the original unloaded binding. Wrist flex advanced from
about 41.8 to 85.8 degrees without hardware faults. Wrist roll remained near
-111 degrees; the old positive-roll stall near -96 degrees is NOT resolved.
Several tube grasp/lift attempts failed to establish stable retention. Contact
and rack displacement were visible. One closing attempt stopped on the extra
load guard at 196 raw / 24 current raw, hardware flags zero. Later contact
preload and slower closing did not produce a confirmed stable lift. Do not
claim the tube was lifted. Both tubes are in the rack in final images.
Gripper was opened to 32% and the arm retreated upward. All six motors retain
holding torque, all gains/profiles are restored to baseline, hardware fault
flags are zero, and STOP is present. There are no running motion jobs.
Final positions: pan 24.5714, shoulder 28.9231, elbow -62.1538,
wrist flex 85.8022, wrist roll -111.0769 degrees, gripper 31.3087%.
Final strict snapshot: state-readonly-1792476015948437223.json.
Evidence and results: reassembly_grasp_review.json and final_retreat camera
images under /tmp/tube-lift-20261020. All previous target coordinates are stale
because the rack moved. Absolute model finger pose has centimeter-scale error;
review hand-eye/finger geometry before another grasp. Existing user authority
covers further appropriate diagnosis; this does not add an approval rule.
Gripper CLI now has --contact-preload-percent in [0.2,2], default 0.8, and
--speed-percent-s in [1,8], default 8. Actual current/load/fault limits remain.
Relative action-angle clipping remains disabled per the persisted user policy.
Preferred interface (2026-10-20): persistent native SO101 API
----------------------------------------------------------
See API.md for Python and HTTP usage. api_server.py keeps the serial link,
kinematics and three RGB cameras resident; api_client.Arm offers state(),
observe(), move_by(), move_joints(), grip(), run([...]), stop() and resume().
Run reviewed sequences in one call; low-level interpolation and measured
residual correction require no per-step model inference. Existing motion
controllers and hardware protections are reused.

Server: http://127.0.0.1:8091
Logs/jobs/observations: /home/user/.local/state/so101-control/
Do not launch standalone serial or camera clients while the API server owns
those devices. The API remains readable with STOP set.

Measured: state 3.47 s fresh-process -> 11.7 ms persistent median;
three-camera capture 6.75 s -> 197 ms persistent median. A real upward move,
gripper close/open and observation batch ran in 8.03 s. This does not establish
an object grasp. See api_validation.json for evidence and limitations.

