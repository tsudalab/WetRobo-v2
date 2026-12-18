---
name: microscope-imaging-cycle
description: Commission a level-jaw culture-flask microscopy cycle with measured stage localization, deterministic pose replay, PC imaging completion, and fixed tabletop unloading. Current implementation contains commissioning diagnostics; full autonomous transfer is not yet proven.
---

# Microscope imaging cycle

Status 2026-10-28: commissioning in progress. No complete autonomous sample cycle
has been executed. Do not treat the diagnostics below as a transfer controller.

## Task contract

Pick a table sample, return holding it to the measured initial pose in one API
call, place it at the illuminated centre of the stage, call `hub.imaging.request`
and `hub.imaging.wait_done`, regrasp, then unload at the configured tabletop spot.
Repeat until no unprocessed samples remain. The completed pile is not new input.
Keep the finger-to-finger closing line horizontal throughout manipulation.

After initial localization, steps from stage placement through unloading replay
saved Cartesian poses without LLM calls. Automatically relocalize after target
movement greater than 0.03 m or substantial scene change. This is an explicit
exception to general workspace advice against pose replay. Record poses as
site/run data, never embed them in portable control code. The current user's
Firstbench unloading reference is the table point below flange x=0.264 m,
y=0.030 m from the October24 release; its full reference and table intersection
still need verification. It is not a portable default.

Localize the stage without touching the microscope. A light stage-disc touch is
authorized, but the objective about 0.05 m above the disc must remain clear.
Those dimensions are the user's description, not new physical measurements.

## Current commissioning tools

1. Follow `empirical-image-calibration`, read robot facts and inspect all current
   camera panels with `hub.multiview.snapshot_all`. Use only passing camera
   registrations for robot-frame metric measurements.
2. Reuse `experiments/bottle_to_front/measure_scene.py` for reviewed opaque
   stage/target landmarks. It retains raw images, measured depth, table planes,
   explicit hypotheses, and the exact source exposure. Transparent depth can be
   background. A stage-edge point is not automatically its centre.
3. Use `align-grasp-direction` and `reach-tool-angle` to establish a level empty
   starting posture in free space. If roll stalls, inspect the actual receipt and
   use `experiments/empty_jaw_relief/plan.py --rank-level --angles-deg ...` to
   compare fixed-jaw pointing alternatives. That extension calls existing
   `rank_closing_alignment.alignment`; it does not change motion limits.
4. `scripts/inspect_route.py --hub-root HUB --arm ARM --output RESULT` records
   measured start feedback and model-predicted closing-line tilt. Add `--route`
   with JSON keys `waypoints_m`, `duration_s`, `rate_hz` to evaluate all samples
   of the native interpolation. The route is a hypothesis, never motion authority.
   It calls existing planning, sampler, geometry and alignment APIs.
   `scripts/prepare_approach.py` composes a fresh multiview capture, that existing
   named-point measurement, `clearance.grasp_target`, and route inspection. It
   accepts explicit retreat/standoff hypotheses and never dispatches motion.
5. Public `Arm.move_path(..., preserve_rotation=True)` is one route call without
   an LLM. It currently preserves a rotation objective at knots, not exact
   horizontal jaws between knots. Resolve that limitation before claiming the
   task's continuous-level condition. Use `review-grasp-contact` for physical
   contact and lift evidence and verify actual support before release.

## Fast start in a new place

Read that lab's runtime arm, tool and camera configuration. Measure stage centre,
objective envelope, sample dimensions and support plane there. Establish a level
initial pose and evaluate the entire planned route. Keep arm-specific poses,
limits and geometry in site configuration. SO-101 needs its own supported public
arm adapter; current Piper-specific internals are not evidence of SO-101 support.
New-site bring-up time and successful replay time remain unmeasured.

## Evidence and open work

Current run data is under `experiments/microscope_imaging_cycle/`. Stage-edge
RealSense depth samples measured about0.182–0.187m above the table; centre identity
is unresolved. At startup, the tool was empty and the operator confirmed the
flask already on the stage was imaged and should be removed first.

The initial modeled jaw tilt was30.480deg. `level01` requested+30.557deg and
measured+20.692deg before no-response. `level02` continuous correction requested
the remaining9.865deg and measured only+0.005deg. This matches the documented
positive wrist plateau near-0.94rad; do not repeat that direction. These are
observations, not a new imposed wrist limit or mechanical-range certification.

Pending: actual level starting posture, verified first removal, measured complete
stage/drop recipes, deterministic PC wait and resume, automatic moved-scene
localization, remaining-sample inventory, all physical cycles, and promotion
after a real successful integrated run. Tests alone do not complete these items.

`level03_pointing` subsequently used the existing public fixed-jaw pointing
adapter with a7deg direction change. Its final measured-state model tilt was
0.782deg; all-camera images showed empty fingers clear of the microscope.
`approach_plan01` did not execute: the full-rotation native interpolation predicted
3.714deg maximum jaw tilt and wrist goals on the far side of the observed
positive-roll plateau. A public path mode that maintains closing-axis levelness
while allowing pointing to vary with the wrist held is not currently available.
This is the current physical-execution blocker, not evidence of impossible arm
reach. No stop, gain, limit, camera transform, or collision policy was changed.
