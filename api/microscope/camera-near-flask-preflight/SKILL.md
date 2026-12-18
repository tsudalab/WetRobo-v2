---
name: camera-near-flask-preflight
description: Inspect a camera-near flask and microscope support, verify a cap grasp and lift, and audit cap-safe carry hypotheses. Full placement remains unproven.
---

# Camera-near flask preflight

For proximity to the microscope or intended flask contact, apply
[reviewed-fixture-contact](../reviewed-fixture-contact/SKILL.md). Labowner's standing
policy is to proceed with public load monitoring rather than repeatedly delaying
for geometric proximity alone. The 2026-10-19 run14 flask fell behind the microscope
(operator report); its apparent horizontal pose was not verified stage support.
Do not continue from run14's old object target or record the placement as successful.

This includes a verified pickup continuation and an interrupted carry, not a proven transfer skill.

## Fast start in a new place

1. Read the workspace protocol, runtime facts and empirical calibration skill.
   Identify the requested flask from fresh images; a familiar tag or object name
   does not establish dimensions or identify the intended flask among similar ones.
2. Reuse accepted camera calibration only after current checks. Acquire an own
   lease for any native startup or clearance motion. Preserve all native guards.
3. Capture the full source and its base plus the destination support. If the
   source extends outside all available views, obtain missing geometry before
   claiming a complete payload envelope. Distinguish numerical hypotheses from
   an approved motion route.
4. Use `microscope/camera_near_flask/measure_regions.py` with fresh normalized
   boxes to inspect depth spread. Example: `python microscope/camera_near_flask/measure_regions.py --help`.
   The script publishes actual-image annotations and robot-frame medians; it
   neither validates transparent surfaces nor commands motion.
5. Measure support regions with the existing `stage_depth.py`, preview source
   reach and use `pair_targets.py` plus `search_flat_placement.py` for coupled
   endpoint hypotheses. Geometry assumptions must remain explicitly labelled.
   Validate full carried-object orientation, footprint and connecting path next.
6. Once those checks pass, use existing contact/grasp, carry and supported-release
   adapters. Stop/review unclassified loads; never equate them with support.
   Observe a real lift and supported release before declaring completion.

The current operator constraint permits any grip while forbidding a downward
cap direction. `check_cap_orientation.py` checks nominal orientation samples,
but the initial cap axis is a reviewed hypothesis until measured. Recompute
from the actual grasp before any loaded motion and inspect the real object.
Do not restrict the grasp to the cap merely because the initial search did so.

## What depends on this bench

The current diagnostic uses the native five-driven-joint Piper pose predictor,
side RGB-D camera, runtime mount and registered vertical. No coordinates, image
boxes or dimensions from the source run are transferable. New-site setup time
and end-to-end success are unmeasured.

## Evidence

2026-10-18: source-cap and support measurements plus numerical endpoint searches
completed; source bottom was outside the available camera image. No grasp or
object motion. See `microscope/camera_near_flask/README.md` and `run01/`.

Run02 approached with an empty hand, found one-sided cap alignment, and withheld
closure. Local image-calibration collection refused before its first move.
Actual-tool overlays and a native non-recording mount measurement did not resolve
physical tool/model correspondence. A bounded empty upward recovery and public
park completed; the flask remained upright at its source. This concrete blocker
must be resolved before carrying. The new retreat review is separately recorded
in `move/review_empty_upward_retreat/SKILL.md`; it does not authorize a grasp.

Run03 followed the admin's native CAD marker-offset calibration fix
(`168b08d4edb8c4a7a92a4b1d444cf391cfc04e84`). Ordinary empty approach checks
passed. Hash-bound per-finger review, a one-second closure, and actual images
verified a 48.013 mm lift with the cap upward. The initial lift required a
reviewed occupied-grasp geometric departure: native minimum 14.9 mm,
articulated minimum 13.336 mm, ordinary endpoint clearance restored. This is
not a general reduction in collision margins; torque, tracking, workspace,
lease and stop guards remained unchanged. Grasp was registered against tag 11.

The first loaded carry passed native, articulated and whole-payload checks,
including a predicted minimum cap elevation of 54.69 degrees. The client then
exited 143 partway through motion. The assistant held the arm; a fresh image
showed the flask still held with its cap upward. No microscope placement or
release occurred. See `run03/outcome.json` for interruption evidence, never
reuse its coordinates as a target. A user stop clarification was requested;
do not resume automatically, home, park or reopen while a payload is held.

Run04: the user explicitly said to continue, authorizing resumption. A fresh
own lease with reset disabled preserved the held flask. The remaining upward
carry reached its intended flange goal within 1.23 mm, followed by actual-image
verification of cap-up retention. Subsequent route work uses reviewed carried
part identities; see `see/review-carried-parts/SKILL.md`. Placement is pending.

Run04 continued with two additional cap-up carries and a jaw-retaining viewing
change, all through public guarded motion and complete tool/payload previews.
The flask remained visibly held. Precise base placement is blocked: the
transported support-plane base and a newly measured face base do not project
onto the actual current outline. Stationary transparent-face depth gave base
point estimates spanning about 60 mm despite approximately 1--2.5 mm within-frame
plane residuals. After the changed view, five consecutive end-face measurements
had fewer than 12 foreground points; the overhead camera had no fresh stream.
Do not use either rejected base model for release. The arm remains holding,
with no open, home or park command. See `run04/outcome.json` and current live
state before resuming. This blocker requires better object/support evidence,
not renewed user authorization for the already requested task.

## Run05: inward carry and microscope contact candidate

The operator authorized moving much farther inward and treating pressure during
lowering as possible microscope contact. Four additional approximately 100 mm
flange carries, a measured approximately 35 mm lift, an upward pointing change,
and a further 60 mm inward jaw hypothesis executed through the public adapter.
Actual images retained the flask with its cap above its body. One pointing move
stopped partway on the native 0.15-rad segment guard; fresh measured-pose planning
continued without changing that guard. The undriven wrist shifted about 0.05 rad;
its actual readback was used, and stale pose-bound reviews were rejected.

Native contact15 descended 18.976 mm without a load event. Contact16 stopped after
another 5.187 mm with joint 3 signed load change +0.569 Nm. This is pressure-proxy
evidence, not calibrated force. The native result is `load_event_unclassified`:
post-hold feedback changed by 0.00865 rad and same-sign load did not persist.
The image places the flask's lower edge near the stage front edge. Stable support
and release remain unverified; the flask is still held. Further inward route
hypotheses encountered stage/illuminator clearance conflicts. No release, reset,
home or park occurred. See `run05/outcome.json`; a continuation remains authorized.

When transparent payload overlaps equipment in the image, do not exclude the
equipment depth behind the glass. Run05 switched to opaque cap/card exclusions
only. A broad wrist SAM mask also included the microscope cylinder; the preview
was rejected and tighter separate robot boxes preserved that cylinder. Inspect
each mask again after pose changes, especially when arm and fixture overlap.

`plan_jaw_carry.py` generates native Cartesian/pointing hypotheses from a newly
measured support, runtime jaw offset, actual attachment and vertical. It cannot
actuate. Optional spherical pointing samples expand a blocked endpoint search;
every selected move still needs fresh full tool/payload checks. Twenty-second
example: `python microscope/camera_near_flask/plan_jaw_carry.py --help`.
`payload_support_projection.py` visualizes a carried-envelope footprint on the
measured support. Its full-envelope projection is a diagnostic, not a measured
base plane or release certificate. `body_contact.py` now accepts the same
pose-bound robot and opaque-payload reviews around the native descent API; all
native load, tracking, workspace and lease guards remain enforced.

## Reusable pickup and carry checks

- `finish_grasp.py --cap-axis-source ...` audits every nominal initial-lift
  orientation against a 10-degree cap elevation margin. This predicts rigid
  attachment and requires actual-image review after motion.
- `lifted_envelope.py` handles a source image clipped at the flask bottom:
  use the complete lifted silhouette, measured source support and explicit
  height/depth uncertainty hypotheses. It produces flange-local vertices;
  it does not invent missing surface measurements.
- `carry_candidates.py` searches native Cartesian/pointing hypotheses without
  commands. Every selected path still needs fresh tool and payload sweeps.
- `bind_attachment_review.py` binds the reviewed complete silhouette and no-slip
  judgement to an exact fresh image. The carry adapter permits small aperture
  settling only with this review and conservative padding; visible slip or pivot
  invalidates the attachment regardless of aperture.
- `read_interruption_events.py` audits native public stop events without motion.

Twenty-second non-motion example: `python microscope/camera_near_flask/lifted_envelope.py --help`.
Physical execution time is not bounded by that example. Run03 source detection
and self-image classification needed substantial manual review; end-to-end
automation and clean zero-start replay remain unproven.
