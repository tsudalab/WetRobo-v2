---
name: two-arm-threaded-cap
description: Compose fresh stereo localization, current relative-arm measurement, low body holding, loose-cap handling and CapLoop into open_cap and close_cap calls with ordered cleanup.
---

Status: **interrupted and unsuccessful**. Neither entry is verified end to end.
The first close_cap run (`recap01/live`) established a 32 mm low body hold after
one empty closure, but never grasped the loose cap and never entered CapLoop.
Cap approaches displaced and then caught the blue rack, tilting it and its capped
tube. The other lying tube shifted too. Arm1 was stopped at unix 1796210906 after
J1 torque reached 4.049 Nm. The operator subsequently freed and folded both arms
at 21:12–21:20; this is operator-reported recovery, not an API success. Do not replay the approach
parameters from this run. This is not evidence for promotion or autonomous use.

Entry: `scripts/threaded_cap.py::open_cap` and `close_cap`, keyword arguments
`config`, `run`, `bridge`, `dry_run=False`. The bridge provides fresh MCP captures
and attributed image reviews. `FileBridge(run/bridge)` exposes numbered JSON
requests and responses for a tool host; it does not direct robot motion itself.
Every motion goes through NativeCapPhases/public Arm with supplied lease tokens.

The caller supplies holder/turner arm names and tokens, calibrated measurement camera names,
two-view mouth/base/cap and current holder jaw/shaft points, cap/body diameters,
both grip efforts, low body grasp fraction, approach geometry, stroke and total
angle, and optional stop predicate. Open additionally needs a reviewed tabletop
`cap_destination`. Current holder jaw/shaft measurements establish the relative
transform anew; they are not camera registration and never update calibration.
`reference_arm` names the arm with accepted camera transforms (defaults to the
turner). The other role's current jaw/shaft establish its relative frame, so
holder and turner assignments are arguments. The swapped-role path is untested
on hardware. A review can return `stopped_roles` and `terminate` to preserve an
explicit stop through cleanup; this handles the lab's existing stop rule.

`close_cap(config=current_config, run=new_run, bridge=host_bridge, dry_run=True)`
measures and plans without actuator commands. Remove `dry_run=True` for execution.
CLI: `python scripts/threaded_cap.py close --config CURRENT.json --run NEW_RUN`.

Body hold is established before cap-arm approach. The true runtime vertical
determines clockwise/anticlockwise sign. The existing CapLoop owns turns, release,
lift, rewind and regrasp. Its new `run_until` callback records task-specific stops.
Opening never lets go of a cap that may be free. After every stroke, still holding the cap, the turner lifts 3 mm (`PROBE_LIFT_M`) and measures how far it rose and how much the shoulder/elbow load rose: a cap still on its threads hardly rises and the load goes up, so the hand goes back down and CapLoop lets go and turns again (a threaded cap cannot fall); a cap that rose freely is kept, lifted clear (`open_lift_m`) and confirmed in the pictures, then carried to its place. Only a free probe asks for a picture review. Added 2026-12-03 from a collaborator's comment on the opening video: a cap that comes free near the end of a stroke and is let go rolls off. `PROBE_FREE_RISE` (0.7 of the lift) and `PROBE_LOAD_RISE_NM` (0.6) are first guesses, not guards: each decision records `probe` (commanded, rose, load rise) for tuning; not yet run on the bench. Closing requires angular
shortfall plus rising wrist load, with image review of seated threads and a still
body; a wrist travel-limit stall does not establish snugness.

SNUG_SHORTFALL_DEG=3 and SNUG_WRIST_RISE_NM=0.45 are initial hypotheses, not guards.
Today's opening strokes undertravelled 0.400--1.276 degrees with wrist peaks
0.279--0.386 Nm. No positive snug example has yet validated these settings.
Review actual native trajectory measurements, retain any adjusted parameters in
the run, and distinguish undertravel at a hardware wrist limit from thread load.
`wrist_load_from_receipt` reads native baseline/active samples through the existing
contact receipt reader. The first run did not reach tightening, so these snug
parameters remain unvalidated hypotheses.

Cleanup releases/lifts the turning fingers first, then releases/retreats the
holder, parking each, after any reviewed contact disengagement. Both effort
settings attempt to reset to 1000 in finally; an explicit stop can prevent this. Reports
retain native partial receipts, image reviews, corrections, and cleanup failures.
Any operator stop remains final; do not resume a stopped process without a new
operator instruction. Leases remain the caller's and are released with MCP after
the final photographs. Dry runs do not reset efforts or park.

## Fast start in a new place

1. Read runtime arm facts and empirical-image-calibration readiness. Use accepted
   transforms unchanged. Acquire just the needed arms with MCP.
2. Capture the site's full camera set using `snapshot_all(arm=...)`. Identify
   mouth/base, cap rim, and relative jaw/shaft in accepted calibrated views only.
   Use the other views to inspect the complete fingers, rack deck/underside,
   tubes and approach sweep. A clear cap centre is not a clear hand route.
3. Supply measured diameters, stroke geometry, efforts and tokens in config.
   The first scene review chooses a workable pickup/assembly area before the
   body hold. If obstructed, rearrange first, then remeasure. Run dry mode and
   inspect plans and measurement overlays; a reachable endpoint is not a clear sweep.
4. Call close_cap/open_cap once. Service image review callbacks; supply corrections
   through those callbacks and fix the API if a phase fails. Never repeat an
   uncertain dispatch outside the API.
5. Review independent upright support and cap state after both arms retreat.
   Release leases, report outcome and measured timing. Promote only a successful
   real run. Bring-up duration remains unmeasured until completion.

## What depends on this bench

Hindsight from the failed first run: `go_home` changed the wrist, so a subsequent
150-degree empty rewind was refused. `reserve_roll` now calls the existing native
maximum-travel selector after home. A 59.538-degree corrected empty rewind worked.
Native Cartesian and full-orientation calls sometimes returned 26--28 mm short
without raising an exception. One repeated correction barely moved: a finger
overlapped the displaced rack. A valid endpoint plan did not establish sweep
clearance, and a returned phase did not establish a reached pose. The cap stayed
on the table throughout. The unsuccessful push and tilted-rim search helpers
were removed; their run receipts remain evidence, not runnable recovery defaults.

## Defaults and bridge contract after review

- `jaw_clearance_m` defaults to **0.007 m total extra gap**, applied to the
  supplied object diameter and the runtime gripper maximum. A 39 mm cap on a
  100 mm gripper therefore requests 46 mm, not full opening. This commissioning
  margin is adjustable and not a measured successful-grasp tolerance. The old
  run explicitly supplied 25 mm; do not reuse its config. Regrasp release and
  ordinary cleanup use the same object-sized opening. No new aperture clamp,
  geometric limit or refusal threshold is introduced.
- Capture requests omit `cameras` by default. The bridge host must forward that
  omission to MCP `snapshot_all(arm=...)`, which now includes head, phone5,
  realsense and laptop here. `review_cameras` is an explicit optional override.
  `native.cameras` remains the accepted **measurement** camera list; extra RGB
  views do not acquire a calibration by appearing in a review.
- The first scene review occurs before body holding; each grasp also reviews the
  full tool sweep before approach, at hover before descent, and before closing.
  Reviews receive the object width, intended gap, runtime tool profile and current
  target. Review actual finger bodies and housing, not a circle of half the gap.
- A review's `finger_over_obstacle`, `non_target_contact` or `rearrange` selects
  scene rearrangement **instead of** its proposed position corrections. The
  `scene_plan` request offers moving an allowed obstacle, relocating the upright
  held container, or lifting and relocating an accessible cap. It asks for current
  geometry and preserves task constraints on other objects. It does not infer
  permission to displace tubes that the task says to leave unchanged.
- `scene_plan` returns `strategy`, `rationale`, optional preparation `phases`,
  optional `transfer`, and optional `finish_phases`. Each phase is
  `{role, action, held_after?}` and calls NativeCapPhases. A transfer is
  `{role, target_report, lift_m, jaw_above_m?}` for an **already held** object;
  target_report is a fresh destination jaw point in that arm's frame. The API
  composes lift → cross above destination → lower, preserving pointing and hold.
  Supply any grasp/disengagement before it and supported release/regrasp after it.
  A deliberate rack slide, if appropriate and authorized, is an explicit reviewed
  phase sequence; a cap push is no longer a built-in recovery search.
- Every relocation phase returns to image review. On completion, stereo points
  and relative-arm correspondence are remeasured into a new numbered directory.
  The next cap approach resolves its landmark again and restarts at hover if the
  scene changed; a released holder re-establishes the low body grasp first.
  Dry runs only plan phases and mark post-relocation measurement as conditional.
- Ordinary Cartesian moves and `align_reviewed_point` use one pass by default.
  Additional passes remain explicit caller choices, not a new robot restriction.
  A correction batch executes its first phase and returns its actual receipt to
  fresh review; remaining phases are suggestions, not automatically dispatched.

The bridge is a perception/review adapter, not an automatic obstacle classifier.
It must inspect the supplied pictures and populate the observed contact fields.
These changes make the correct sequence callable; they do not prove that a new
route will clear the rack. Real re-capping remains unverified.

## Hindsight

### 2026-12-02 — first re-capping attempt and operator recovery

The repeated contacts came from planning around a cap point and reachable end
poses while leaving the obstruction in place. After the first collision changed
the scene, the API allowed a long chain of pose changes and position corrections
against the old cap report. The two-view reviews did not resolve the whole finger
sweep or the rack underside. Evidence below is from `recap01/live/report.json`
and its numbered `bridge/*.response.json`; the operator's later recovery is
identified separately rather than attributed to the original pictures.

| Hypothesis / failure | What the record establishes | What to do instead |
|---|---|---|
| Cap beside rack and outside straight-down reach; 120 mm push caused displacement | Step 16 rejected the **chosen** cap-hover pose before motion: 7.84 mm positional residual and 25.66° axis error. This is not a measurement of all arm1's reachable poses. Bridge 0022 explicitly proposed a 120 mm surface push as an exception to lift-before-translate. Only the closed-gripper approach ran (steps 17–18); it swept into the rack. The contact and slide never ran. Bridge 0024 and the pictures show rack/tube displacement. | Remove the failed push planner. Review both pickup reach and whole-hand access before approaching. Rearrange the scene and remeasure; use lifted transport for a held object. Do not describe the unexecuted slide as the collision itself. |
| Fingers opened to 0.99 for a 35 mm cap | Incorrect for this run. Config used a 39 mm cap diameter estimate and 25 mm extra gap; step 15 requested 0.64. Later requests were 0.50 then 0.46; the final approach measured 45.7 mm opening. The first rack collision occurred with the fingers commanded closed. Near-full 0.98 requests were cleanup, not cap approaches. A finger's outer reach also includes its thickness/length and orientation. | Default to diameter plus an explicit modest margin for approaches and release. Still inspect the complete fingers and sweep: reduced opening alone would not have prevented the closed-hand collision. Do not claim the rack was inevitably within a measured 50 mm finger reach. |
| Position correction pushed down again on the rack edge | Supported with qualification. Step 27 requested 105 mm downward with three passes. Bridge 0038 then requested the already planned final pose again after 27.08 mm underreach (step 31). Later imagery/review identified overlap with the displaced rack. The record does not establish contact at every internal pass. | One-pass approach/alignment by default, review actual endpoint and contact. Observed non-target contact routes to disengagement/rearrangement, not another downward correction. Review each correction before choosing its successor. |
| Rotating the grasp hooked under the top deck and lifted the rack | Step 35 used the alternate rim orientation at 0.46 opening; final pictures show the rack lifted and J1 load reached 4.049 Nm. The original views did not establish which surface was hooked. The operator later confirmed a finger **under the top deck**. | Remove the failed tilted-rim search helper. Review deck underside and the complete sweep in close and wide views; change the scene before trying another orientation beside the same rack. |
| Moving the rack or held tube was not considered | No such relocation appears in this re-capping run's action sequence. The alternatives tried were cap pushing and cap rim pickup. | Make scene rearrangement the first decision. Move an allowed obstacle or relocate the upright held tube where useful, maintaining low support before threading. Moving the tube alone cannot make an unreachable loose cap reachable; choose a plan that solves pickup as well as assembly. Preserve explicit instructions about other tubes. |
| Only head and phone5 were reviewed | Confirmed by the run config and saved review frame lists. The original record cannot tell us whether realsense/laptop would certainly have exposed the hook. The operator now identifies useful close and wide views there. | Default to the hub's full task-camera set for contact review; keep calibrated triangulation separate. |
| Opening/lifting did not free a hooked rack; cleanup did not finish | The API stop prevented arm1 cleanup, and arm2's park ended short of zero. Operator recovery at 21:12–21:20 reports that opening arm1 did not free it; lowering 25 mm set the rack flat, pulling 20 mm toward the base disengaged the finger, then lifting freed it. Both arms were folded by the operator. | Distinguish a hooked finger from an ordinary grasp. First restore support and withdraw out from under the deck, then lift. These distances describe that recovery only, not reusable default coordinates. Preserve an explicit stop; do not reauthenticate around it. |

Other failures: an empty low body closure was corrected using new jaw measurement
(about 38 mm correction, then about 32 mm body closure). Re-measure actual tool
landmarks after a missed grasp. Home changed wrist angle, so a requested -150°
empty rewind was refused; existing `reserve_roll` now measures available travel.
No cap lift or tightening occurred, so neither more squeeze nor the snug-load
classifier was validated by this attempt.

The code-only revision took no lease and moved no arm. Tests exercise the new
defaults and recovery routing with fake backends; hardware verification is still
outstanding. Validation: 18 unit tests passed; the supported-cap-loop script
suite passed 87 tests with one skipped. `git diff --check` passed.

Only arm1 has accepted head/phone5 transforms here. arm2 uses current relative
tool landmarks. This lab's native positive wrist command range exceeded observed
physical travel in the opening run. Finger opening follows link6 x on these 2026
grippers; inspect actual jaw direction, especially for a low horizontal body hold.
The detached cap previously pivoted to a shallow face grasp and dropped at effort
1000; inspect a rim grip and lift, and measure whether increased effort helps.

Offline tests: `python -m unittest discover -s cap/two-arm-threaded-cap/scripts`.
The dependency CapLoop tests should also pass after changes to run_until.

First-run final cleanup: the explicit arm1 stop invalidated its motion client;
turner release/park and effort reset were refused. Do not reauthenticate to defeat
that stop. Arm2 released the upright tube and reset effort to 1000, but its park
encountered J5 load about -3.15 Nm and ended short of zero (J5 0.310 rad,
J6 0.493 rad). Final head/phone5 images show the tube open, loose cap top-up,
the blue rack caught/tilted at arm1, and both other tubes disturbed. No cap pickup,
seating or tightening succeeded. Offline validation passed eight unit tests and
58 dependency tests; those results do not validate physical recapping.
