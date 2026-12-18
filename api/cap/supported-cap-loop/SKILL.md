---
name: supported-cap-loop
description: Repeat a supported locked-cap rotation using one measured grasp pose and a fixed wrist interval, with individual phase APIs and an evidence-gated start/end-only visual review mode.
---

## Threaded-tube commissioning adapter (2026-12-02)

`scripts/native_cap_phases.py::run(config, actions, output, dry_run=False)`
extends this unit with reviewed positioning and recovery phases, while inheriting
the existing `HubBackend` turn/rewind implementation. It calls the shared
`carry/right-bottle-from-reviewed-cap/right_capped_tube.py` for recovery and
triangulation; it does not implement a second cap-turn loop. Pair each physical
phase with `reviewed_phase.js::reviewedPhase` from that carry unit for MCP
before/after snapshots. The shell cannot publish into the hub analysis directory.

All poses, landmarks and lease tokens are current run inputs. `relative_target`
uses an observed tool axis and jaw centre in one arm's accepted camera frame to
estimate a local displacement for the other arm. Re-measure the actual jaw gap
after the approach: the first arm2 estimate in this run required a substantial
correction. This does not register or approve a camera calibration.
`surface_point` records assumed object heights separately from the measured table
plane. Its projection is a correspondence hypothesis, not proof of object identity.

Observed evidence is under `right_tube_20261202/`: arm2 closed at34.8mm, lifted
the tube and transferred it to another tabletop point; `arm2_release01` shows it
remaining upright after opening. Arm2's public roll API refused because verified runtime
roll limits were absent; do not substitute another arm's limits. Arm1's positive
wrist motion stalled near1.34rad twice during recovery. Untimed public grip calls
worked; timed calls failed before dispatch when the shell could not read the stop
database's WAL. All public lease and controller protections remained in use.

The subsequent two-arm trial removed the cap. Arm2 held the lower body at31.3mm;
arm1 held the cap at about39mm from above (approximately4–5 degrees from vertical).
One supported88.724-degree stroke and three supported149.577/149.547/149.600-degree
strokes total537.448 degrees of measured wrist rotation. This is not independent
cap-angle metrology. The cap was visibly loose and tilted after `two_arm_reset150_03`;
`remove_loose_cap01` and subsequent head/phone5 images showed the exposed mouth.
`tube_release_retreat01` showed the open tube standing independently.

This was not a clean handling demonstration: the initial target toppled after
incorrect stereo correspondence; an attempted side hold struck arm1's wrist;
one cap closure was empty; the removed cap pivoted from a rim grasp to a14.8mm
face grasp and dropped during carry. It landed top-up, verified in both views.
Controlled cap placement remains unproven. One earlier tube remained capped and
lying beside the blue rack. The arms' public park operations folded them but
retained roughly0.055rad zero residuals after their built-in corrections.

Establish the low body hold while the cap arm is clear, then approach the cap.
The failed opposite ordering intersected the arms during travel despite a valid
endpoint preview. Review the actual opening direction and both contact faces.
`delta_reports=[observed_tip_report, target_report]` applies the measured visual
offset to a move; `pose_report` reuses a reviewed same-session flange/axis for the
empty reset return. `recover_bounds` calls the existing public recovery method.
The existing turn/rewind methods retain their native partial-angle receipts.
An empty rewind is not cap rotation. Re-measure after a changed grasp or scene.

### Fast start in a new place

1. Read the cap area entry, runtime arm facts and accepted camera status. Reuse
   the empirical-image-calibration prerequisite; this run did not recalibrate.
2. Capture both views; identify the same tube and actual fingertips. Use the
   existing triangulation and relative-tool correspondence phases where needed.
3. Establish upright tabletop support and a low body hold, then review the cap
   grasp from above. Supply current lease tokens and measurements in config.
4. Call `run` with explicit reviewed phases, paired with the existing MCP
   `reviewedPhase` wrapper. Reuse turn/release/empty rewind/regrasp, inspecting
   thread separation rather than counting wrist angle as success.
5. Verify the detached cap, independent upright tube, final cap orientation and
   folded arms in fresh images. Report handling failures as well as the endpoint.

This bring-up took over two hours with recovery and manual image review. It is
an experimental callable composition, not a fast autonomous replay or a portable
timing claim. Cap placement and reliable exact-zero settling need further work.

The relative-frame calculation has offline tests:
`python -m unittest discover -s cap/supported-cap-loop/scripts -p test_relative_tool_target.py`.
The adapter requires image review between contact phases; it is not an autonomous
opening skill or a clean replay claim. Camera placement, tube/rack geometry and
the physically available wrist travel must be established anew at another bench.
Use after the bottle is supported and a directly-above grasp has actually been
reviewed. This skill starts at that grasp; localization and initial alignment
remain the existing grasp-from-above workflow. Read the workspace protocol and
verify calibration readiness through empirical-image-calibration first.

To take a cap off, use `cap/two-arm-threaded-cap` `open_cap`: it runs this loop with a check after every stroke that keeps a cap that has come free instead of letting go of it (2026-12-03). `run_to_angle` alone lets go after every stroke.

The API is `scripts/cap_loop.py::CapLoop`. Its phases are:

1. `turn_to_limit()` — rotate to the permitted forward endpoint, shortening the
   last stroke to the remaining requested angle.
2. `release_and_lift()` — open on the support, verify opening, then raise the
   empty gripper to the measured retreat height.
3. `rewind_to_limit()` — return the empty wrist to the fixed reverse endpoint.
4. `lower_and_regrasp()` — descend to the original measured grasp pose and close.
5. `run_to_angle()` — compose the phases until the measured goal is reached,
   then open and lift clear. Return all phase decisions, measurements, times,
   images and failure receipts in one durable `report.json`.

The endpoints define the currently reviewed interval. With the default 360 degree
ceiling they use the two runtime command limits; the first stroke starts at the
actual measured angle. A smaller reviewed ceiling narrows that interval.
The API does not push into a mechanical stop. Both angles and vertical positions come from current feedback;
it does not replay yesterday's coordinates or rediscover the target each cycle.
Empty rewinds never contribute to accumulated loaded rotation.

Read [the API reference](references/api.md) for configuration and review fields.
`HubBackend` calls public `Arm.roll_tool_by`, timed `grip`, and Cartesian
`move_to`, reusing the kit's native and articulated geometry checks. It retains
torque, tracking, workspace, lease and attachment monitoring. Its normal
roll goal call retains the public API's measured underreach corrections; a
native guard stop is not retried by this orchestrator. Its
execution does not enable an excluded wrist or modify any hardware profile.
The arm must already have the authorized runtime roll capability and own lease.
On firstbench, previous trials used a separate temporary commissioning wrapper;
those trials do not register permanent wrist enablement.

There are two visual-review modes:

- `observed`: inspect the initial three-view snapshot and actual self-part masks,
  then the returned image after every phase. A Python reviewer callback may
  supply actual judgments in the same function call. Without a reviewer, the
  API returns `needs_review`; resume the same run with the actual review.
  Use `observe()` to refresh an aged pending image at an unchanged pose.
  It can also recover a capture-only failure after a recorded successful stage:
  the completed motion is never repeated, and a fresh stationary image is still
  required. Native motion failures do not use this recovery.
  After three complete physical reset/turn cycles in this same unchanged run,
  `--batch-stable-cycles-review` can continue under all numeric/native guards
  with only the final normal image. Actual lower, close and body-turn reviews
  must cover all three cycles; motion repairs and interrupted strokes disqualify
  them. This 15-minute continuation is distinct from a reusable certificate.
- `endpoints`: inspect only the initial and final review snapshots during normal
  execution. It requires a certificate derived from at least three complete,
  recent, matching physical `observed` replays with every phase reviewed and no
  faults. Scene, calibration, runtime profile, original pose, aperture, cycle
  count and angular envelope remain bounded. Any exception holds, captures and
  stops. Native geometry may still acquire depth frames internally; this mode
  reduces model/human photo reviews, not native sensing or guards.

Three replays and one-hour certificate validity are initial qualification policy,
not measured reliability guarantees. Start/end images cannot independently
measure all intervening bottle slip. Report wrist accumulation and actual visible
attachment separately. A moved bottle, changed scene or calibration, native stop,
or exceeded pose/aperture envelope requires a new observed run. An unresolved
dispatch is never automatically repeated; inspect its receipt and current state.

For actual lid opening/closing, keep the operator's directly-above requirement.
The earlier 21 degree exception was only for locked-cap supported-body trials.
It is not a qualification for threaded opening or this new stable-loop mode.

## Fast start in a new place

1. Verify runtime arm/tool/camera facts, accepted motion-camera calibration and
   public wrist capability. Acquire the normal own lease through the site's
   protocol. Establish and review the supported grasp.
2. Supply scene identity, current cap/self labels, reviewed stroke ceiling and
   retreat height. Create a new run with `start`; review its actual initial
   snapshot and every self-part mask, then run the observed loop.
3. Inspect phase results and end state. Reuse the same pose only while measured
   continuity and the actual scene remain valid. Qualify from complete replays
   before selecting `endpoints`.

## Evidence and dependencies

### Hardware result, 2026-10-23 (supersedes the earlier unmeasured status below)

`experiments/bottle_inward/continuous-loop13/report.json` completed a 360 degree
goal at **359.7580724 degrees measured loaded wrist accumulation**, with nine
regrasps and ten loaded strokes. All three camera panels were reviewed before
each close, after each close and each loaded turn. Actual bottle label/footprint
rotation was visible; this is not independent precise bottle-angle metrology.
Final `views-57-final/snapshot.png` shows the capped bottle upright on the table
and the open empty hand raised clear. The cap remained locked throughout.

Continuous strokes used a three-second trajectory. The first successful stroke
had 90 samples over 2.9648 seconds, with maximum gap 0.0369 seconds; complete
public calls took about 9.3–10.2 seconds including startup and settling. The full
development run took 2641 seconds including reviews and repairs, so fast complete
360 degree operation is **not** established. Four aperture-seating interruptions
were preserved and credited only after current visual review and settled feedback.
Cycle-axis settling and an undispatched supported-release width refusal also
needed explicit recovery. This run cannot qualify endpoint-only review.

After the first complete regrasp, release/lift/empty rewind were batched without
intermediate model turns; final alignment/contact/loaded-result reviews remain.
The empty hover planner compensated the jaw point while tilting five degrees away
from down because a fixed-axis lift was infeasible near the pointing joint limit.
These are observed task settings, not portable coordinates or universal limits.
See the API reference for the narrow recovery entry points and their evidence.
Focused validation: 78 tests passed, one skipped; hardware replay evidence above
is separate from the simulated tests. Shared continuous-roll deployment source is
maintained in `move/reach-tool-angle/references/hub/continuous_roll.py`.

Created 2026-10-22. Offline tests cover sequencing, partial final strokes, empty
rewind accounting, review binding, physical-fault stopping, no replay, native
geometry gates, and exactly two normal review captures in qualified mode. These
are software tests, not a clean physical replay of this new orchestrator.

`audit_recorded_turns.py` inspected speed360's 15 legacy strokes: 13 had an
interruption/error record; wrist sum 359.3039898358263 degrees. These old records
cannot qualify start/end-only review because they do not prove fault-free
complete regrasp loops. No real endpoint-only certificate has been issued.

Depends on shared hub motion/multiview/clearance and
`see/molmo_er_grasp/validate_pose.py` for the same articulated prediction
used by `move_reviewed.py`. The skill belongs in the kit, not a bench-only rewrite.
No new-bench bring-up time or physical speedup of this orchestrator is measured.

## What depends on this bench

The runtime wrist capability, accepted calibration, camera coverage, self/cap
labels, support geometry and observed grip width belong to the current setup.
Supply and verify them at each site. No stored pose or previous site's
qualification transfers to a changed scene. The kit's `validate_pose` dependency
must be available in the configured workspace checkout.

## Integration corrections, 2026-10-23

Native integration found two startup/transition defects hidden by the original
mocked tests: the calibration probe used a single 3-vector where `to_robot`
requires an Nx3 batch, and the Cartesian planner rejected a driven axial wrist
even though roll requires it. The probe now uses the native shape. The shared
position-axis solver and pose predictor now accept both supported layouts while
preserving measured wrist angle; no actuator registration changes. The hub change
is retained in [hub-pointing.patch](references/hub-pointing.patch).
Deploy that shared hub change together with the updated kit pose predictor;
the loop does not patch the runtime or enable a wrist automatically.

Rejected recognition candidates no longer count as accepted self masks. Review
cameras must be explicit and match the context binding. Qualification now checks
distinct run IDs and revalidates stored observation/contact/camera/time evidence.
Initial camera failures return a durable fault receipt, without motion replay.

The live read-only audit at `cap/cap_loop_validation/runtime03/report.json`
passed the accepted side-camera transform and both modeled Cartesian layouts,
preserving measured q6. Runtime q6 was still excluded, so normal public roll was
correctly refused. No loaded loop was dispatched or endpoint mode qualified.
Actual bottle rotation speed and repeated regrasp stability remain unmeasured.
