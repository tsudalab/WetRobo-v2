# Composed supported-cap trials

Created2026-10-22. These tools retain normal native guards and independent actual
image judgments. They do not establish true-vertical lid opening or body angle
from wrist feedback alone.

`grasp_turn_cycle.advance` combines reviewed TopGrasp closure, postclose capture,
and the existing turn/release/empty-move state machine. Arm and camera come from
the grasp receipt. Session defaults hold repeated arguments; varying inputs are
the run, grasp and contact/turn reviews, signed goal and retreat distance.

Pass `--current-views REPORT --scene-review ACTUAL_REVIEW` instead of
`--grasp-run` to include `review-current-pose` in the same API. Arm/camera come
from the session; pointing acceptance/reason and grasp contact labels are session
policy, optionally overridden explicitly. It creates RUN/grasp, reuses the exact
fresh unchanged images, checks pointing, binds the supplied actual finger review,
closes and captures, then returns the normal postclose review boundary. Failed
pointing never closes. Each preparation decision and timing is in the same result.

If preparation refuses before closure, use the same run's `--observe`, inspect
the fresh sheet, then `--retry-preparation --contact-review REVIEW --scene-review
ACTUAL_REVIEW`. REVIEW adds `source_views` identifying that exact observation.
Retry requires a child receipt proving `hardware_motion=false`, no closure stage,
and no unresolved dispatch. It preserves the failed preparation and creates a
new internal grasp attempt. No possibly executed closure is retried this way.
Live `speed360/combined7` exercised this path after post-approach pose settling;
fresh actual contact review led to one guarded closure and new postclose images.

```bash
python experiments/cap_rotation/grasp_turn_cycle.py --run NEW_RUN \
  --session CYCLE_SESSION --grasp-run REVIEWED_GRASP --contact-review CONTACT_REVIEW

# Include current-pose preparation without a separate TopGrasp command:
python experiments/cap_rotation/grasp_turn_cycle.py --run NEW_RUN \
  --session CYCLE_SESSION --current-views FRESH_REPORT \
  --scene-review ACTUAL_SCENE_REVIEW --contact-review CONTACT_REVIEW
python experiments/cap_rotation/grasp_turn_cycle.py --run NEW_RUN --turn-review ACTUAL_POSTCLOSE_REVIEW
python experiments/cap_rotation/grasp_turn_cycle.py --run NEW_RUN --release-review ACTUAL_SUPPORT_REVIEW
python experiments/cap_rotation/grasp_turn_cycle.py --run NEW_RUN --empty-review ACTUAL_EMPTY_REVIEW
```

Each result includes all stage decisions, measurements, elapsed time and image
links. A reviewer callback can supply actual judgments inside one Python call.
Missing judgments return a review boundary, never predicted successful contact.
Child receipts and durable intent prevent repeated closure after interruption.

While still attached, `--continue-turn --angle-deg REMAINING --turn-review REVIEW`
starts a separately recorded, explicitly reviewed continuation without closing
again. It requires restored physical outcome and no release, and still invokes
the underlying interruption/attachment/native-fault checks. Previous cycle
results are preserved. The caller must supply the remaining measured goal.

`--observe` refreshes the active review boundary without motion, including support
and empty-hand reviews. `--recover-preflight` clears a parent cycle intent only
when the child receipt is byte-for-structure identical to the pre-call result and
has no dispatch intent. A changed child or uncertain physical stage remains
blocked for separate outcome review; this is not an automatic motion retry.

The supported locked-cap wrapper currently accepts an explicit reviewed pointing
tolerance up to21degrees for explicit supported-body trials: combined5 measured
20.061degrees with retained opposing contact, rounded up with the observed
0.531degree held-pose drift. Earlier20degree acceptance was based on postclose
17.480degrees plus the existing2degree held-pose variation budget. An earlier
2degree correction was refused by the public displacement deadband. Default
acceptance is unchanged; this is not permission for oblique threaded lid opening.

`prepare_next_grasp` composes a measured empty rewind with `reach_reference`.
An optional config `vertical_offset_m` passes a task hypothesis to the existing
reference planner, bounded by that planner's80mm range. It is validated before
reset and does not replace fresh final pad/contact review.

`find_and_prepare_grasp.py --output RUN --config CONFIG --turn-receipt TURN
--release RELEASE --reference REFERENCE --reset-angle-deg ANGLE` additionally
owns the preceding hub `find_object` calls for CONFIG.self_labels. It returns
`needs_mask_review`, actual mask images, scores and a fresh three-view snapshot.
Resume `--output RUN --review REVIEW` after inspecting them; REVIEW identifies
the absolute `detection_report` and returned `views`, with the existing actual
empty-sweep/self-part/camera judgments. `--refresh` recaptures at that boundary.
No mask identity is inferred from label names. Changed poses, expired images and
uncertain physical dispatches cannot silently proceed or replay. Each phase's
elapsed time, decisions and images stay in RUN/report.json. A reviewer callback
can supply the actual judgments inside one Python call.

Live evidence on2026-10-22: `speed360/next5b` used the composed detection/review
entry, then measured an empty-59.518degree reset in79.988s and reference approach
in19.767s. This is not bottle rotation and still needs final contact inspection.
That inspection found shallow seating; a separate reviewed10mm descent followed.
`speed360/combined5` then used `--current-views`: preparation1.576s, pointing
17.051degrees under the explicit supported-body20degree task policy, and
closure/capture8.235s. All3 panels and raw side were inspected before turning.
Head/RealSense crop the cap; only side resolved opposing pads. These are measured
component times, not an uninterrupted full-cycle speed claim or threaded opening.

`speed360/next6` exercised the optional-10mm reference offset in one checked
approach; actual all3/raw-side review then accepted opposing upper-wall overlap
without a separate seating move. Its empty reset measured-46.610degrees in63.708s.
`combined6` used the same current-views entry and measured17.192degree preclose
pointing. Offset remains a task hypothesis, with fresh contact checks each time.
Default rewind reverses the last measured loaded call only. After multiple calls
under one grasp, an explicit reviewed `--reset-angle-deg` selects an empty reset
within60degrees; it is not credited to the bottle. `--skip-reset` avoids a rewind
when current wrist travel remains usable, after fresh empty/support/pose checks.
Robot self labels require actual per-label mask evidence in `self_parts` for
the rewind. Full native rotational and approach paths remain mandatory.

`reach_reference` composes fresh capture, fixture correspondence and IK preview,
then one normal guarded Cartesian executor. Preview defers geometry to that
executor to avoid duplicate full path checks. Final contact must be reviewed.
TopGrasp can reuse those exact fresh unchanged images through `--current-views`.

`rotation_journey` accepts `legs:["outbound"]` for a single360degree journey;
the default remains outbound plus return. Only actual reviewed attached-body
motion is credited. Empty resets never count. Reference poses are matched to
fresh images and runtime calibration, never blindly replayed joint arrays.

Physical timing and final task outcome are recorded separately in speed360.
Offline tests establish composition and interruption behavior, not robot success.

`finish_and_prepare_next.py` owns the `grasp_turn_cycle` to
`find_and_prepare_grasp` transition. A reusable session JSON supplies
`regrasp_config` and `reference`; these are paths to runtime policy/evidence,
not embedded robot coordinates. Start with:

```sh
python experiments/cap_rotation/finish_and_prepare_next.py --run TRANSITION \
  --session SESSION --cycle-run PREVIOUS --empty-review ACTUAL_EMPTY_REVIEW
python experiments/cap_rotation/finish_and_prepare_next.py --run TRANSITION \
  --mask-review ACTUAL_MASK_REVIEW
```

The previous cycle may already have completed its empty retreat, in which case
omit `--empty-review`. The wrapper extracts the actual turn and release receipts,
starts detection under `TRANSITION/next`, then returns the existing actual-mask
review boundary. It forwards the reviewed reset and approach without manually
copying receipt paths. Optional `--reset-angle-deg` selects a reviewed reset on
the initial call. `--preparation-run` can attach an existing matching preparation;
receipt, reference, policy and any explicit reset-angle mismatch are refused.
`--observe` refreshes the current boundary; it is not a permanently fixed flag.
`--help` is CLI documentation and never part of the physical sequence.

The single `report.json` retains both child results, decisions, measurements,
elapsed times and snapshot links. Fresh review evidence stays bound to the
child detection report. Completed calls return their receipt without replay;
an interrupted child dispatch remains unresolved until its evidence is audited.
Eight offline tests cover the handoff, review boundaries, matching receipts and
no replay after an uncertain dispatch. Live use is recorded in
`speed360/transition8`, joining `combined7` to `next8`.
That live call completed the empty reset in64.588s and returned `path_refused`
for the subsequent approach before any approach motion: articulated prediction
8.039mm versus10mm task margin, sampling allowance1.452mm. The refusal and its
animation remained in the same combined result; this run does not certify a
completed approach. A separately reviewed approach retry followed without
repeating the already completed empty reset.

The outbound-only speed360 journey subsequently reached359.3039898358263degrees
in15 visually reviewed loaded strokes, residual0.6960101641736856degrees under
the declared1degree endpoint tolerance. Empty resets and the earlier separate
59.475degree task are excluded. `final-journey-audit.json` records the receipt
list; this is encoder accumulation with visually checked body co-rotation, not
independent bottle-angle metrology. Final release and40mm empty retreat images
show the bottle upright and the open gripper separated; the bottle base is
cropped and support is established by no-lift continuity and independent
standing after opening.

For the last11.293degree request, `combined9` used `--current-views` directly
from `combined8`'s supported release, omitting retreat/reset/reapproach because
measured wrist travel remained. Actual preclose and postclose contact checks
still applied. The omitted old retreat is documented in
`combined8/superseded-retreat.json`; do not resume it after the new grasp.
The final measured10.597degree stroke took22.281s in the goal API. Its logged
motor-step phases totaled1.730s; planning, scene refresh, initialization and
settling accounted for much of the remainder. Thus neither a5second360 nor
quick cap opening/closing is demonstrated. Final pointing was20.984degrees
under the explicit21degree supported locked-body policy, not threaded opening.
