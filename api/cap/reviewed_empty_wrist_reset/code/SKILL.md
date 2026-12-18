---
name: reviewed-cap-turn
description: Execute one reviewed supported-cap turn and return measured rotation status plus all-camera images together, retaining common policy and attachment history between calls.
---

Read current robot facts, calibration readiness, grasp-from-above and
reach-tool-angle prerequisites. Obtain an actual reviewed top grasp first.
`turn_supported_cap.py` already captures all grasp cameras after each attempted
rotation, including interruptions. Do not manually capture after its current
returned snapshot. This session API combines configuration, history and results.

## Fast start in a new place

1. Create session JSON `config` with current `hub_root`, reviewed
   `precision_policy` file, `pointing_tolerance_deg`, `pointing_review`,
   `planning_margin_m`, and `margin_review`. Optional adapter options are
   `closure_settle_tolerance_rad`, `closure_settle_review`, `max_angle_deg`,
   and `range_review`. These are reviewed task choices, not hardware-limit edits.
2. Set `state.grasp` to the checked closure receipt and `state.views` to its
   post-close snapshot source. A continuation uses `state.previous_turn` for
   its immediate reviewed receipt; an attached correction uses
   `attachment_motion` instead. Never supply both attachment histories.
3. Inspect every actual camera image and supply the existing interpretation
   schema with `views` exactly matching session state. Native faults require
   diagnosis; this wrapper does not authorize retries.
4. Invoke with only changing arguments:

```bash
python experiments/cap_rotation/turn_and_review.py \
  --session session.json --angle-deg -20 --review actual-review.json
```

Python entry: `turn(session, angle_deg=-20, review=review_path)`.
The adapter reserves `<output>.log` for backend diagnostics. If saving CLI
stdout, use a different filename such as `<output>.stdout.json`. A log-name
collision refuses before recording dispatch intent; interruption after process
launch still retains the unresolved marker and must never be retried blindly.
The result includes `review`, `rotation`, `capture`, and `next`: actual wrist
angle, remaining angle, reached flag, failure criteria, final measured state,
combined snapshot and all original image links. Output directory is generated
unless `--output` is supplied. State advances to this receipt and its snapshot;
the next call needs only the new angle and actual review. The API never declares
bottle rotation verified or counts wrist motion as bottle travel automatically.

### Ordered outbound/return accounting in the same call

Set optional `config.journey` to an ordered journey manifest accepted by
`rotation_journey.py`. Each turn result now also contains `journey.verified`
(reviewed actual totals, remaining angles, phase and completion) and
`journey.pending` (this attempted turn and its image links, not yet credited).
The next ordinary turn review includes `journey_credit` for that exact pending
receipt, with `receipt`, `views`, `body_corotation_reviewed: true`, a concrete
`image_evidence` description, and every camera name in `reviewed_cameras`.
Supply this only after inspecting the actual returned images. A wrist angle is
not an independent bottle-angle measurement; record any visibility limitations.
The next turn call credits that reviewed result and returns the updated totals
along with its own motion and images. Do not run a separate journey audit command
after each turn or edit the ledger by hand.

For the final stroke, or before an intervening release/regrasp, finish the
review with the same API without robot motion:

```bash
python experiments/cap_rotation/turn_and_review.py \
  --session session.json --record-reviewed --review actual-body-review.json
```

Unreviewed pending motion blocks another loaded turn. Missing images cannot be
silently approved. Ordered-leg validation and empty-reset exclusion use the
existing journey auditor; exact receipt matching and idempotent credit prevent
double counting after interruption between the ledger and session writes.
The manifest must be owned by one session; external concurrent ledger writers
are not supported. This integration is independent of robot hardware and stores
no reusable pose or joint-angle constants.

Pass `--grasp NEW_RECEIPT` once after a new grasp; its post-close views replace
old attachment history. After a checked local correction use
`--attachment-motion RECEIPT --views CURRENT_VIEWS`. Explicit `--previous-turn`
and `--views` can seed an existing reviewed trial.
Additional explicit native object labels can be supplied with repeated
`--contact-label` after inspecting their actual segmentation masks. These labels
remain for this grasp and reset on a new grasp. Never use a label as a broad
exemption; target contact or actual robot-self identity must be reviewed again
in the current images. Ordinary obstacle and native actuator checks remain.

If the backend refuses before dispatch because a review is stale, the same call
captures current views and returns the original refusal without retrying motion.
Prior attachment history is preserved; an uncreated receipt is never inserted.
Diagnosed endpoint stops `correction_no_bounded_progress` and
`no_trackable_backoff_in_original_interval` can precede a newly reviewed goal
when the receipt confirms completed hold, a task-level ToolRollRefused and no
attachment fault. Explicit interruption diagnosis, current all-camera review,
fresh sweeps and unchanged native guards still apply. This allows a reverse
goal after a satisfactory journey endpoint without an unnecessary release.
For a deliberate read-only refresh, use `--session SESSION --observe`.
Inspect new views before turning; observation
never supplies visual judgments. Inspect originals when reduced/cropped panels
leave contact uncertain. Do not refresh routinely after a current snapshot.

An exclusive session lock and durable `inflight` marker prevent duplicate
dispatch. Process interruption or failed profile restoration preserves that
marker and prohibits another turn. Inspect the backend receipt, live state and
profile before explicit recovery; do not clear it just to repeat a command.

## Evidence and dependencies

Created2026-10-22. Seven offline tests cover partial progress with capture,
interruption/no replay, camera failure, mismatched review, history forwarding,
and pre-dispatch refusal followed by capture without retry or fake history.
First live integration `run11/outbound32_6_api`: native geometry refused before
motion, achieved0deg; the same call returned the failure and fresh side/head/RS
snapshot. This proves refusal reporting/capture, not successful bottle rotation.
Subsequent `run11/outbound32_6d_api` passed the native sweep with minimum39.53mm
clearance after independently reviewing an actual robot-housing identity. It
measured-17.571degrees before task pose precision stopped the requested-32.9deg
turn; the same call returned partial progress, actual final state and all3camera
images. No complete angle goal or independent bottle-angle metrology is claimed.
Dependencies are the existing turn adapter, its reviewed commissioning wrapper,
and `hub.multiview`; all native guards remain. No raw joint commands or stored
robot poses are introduced. Full360out/360back and clean replay duration remain
separate claims requiring physical evidence.

The integrated journey extension was used on run11/return52_3_api: actual
+13.916005degrees before a fresh-sweep refusal, all3images returned with the
uncredited stroke. After actual image review, `--record-reviewed` updated return
total to112.834015degrees without another motion or manual ledger edit. Late
sweep failures now replace the initial passing path verdict in the combined
result and include the actual refusal video. Outbound359.703006degrees and
return112.834015degrees are still an incomplete360-out/360-back journey.

### Empty reset and actual robot-part masks

After independently supported release and checked empty lift, the existing
`rewind_empty_wrist.py` accepts optional repeated `--self-label` values. For each,
the actual current native mask must be inspected and `review.self_parts[label]`
must contain `robot_part: true`, `mask_reviewed: true`, and concrete `evidence`.
Only these explicit labels are forwarded to native geometric self exclusion;
the bottle/cap and other external objects remain obstacles. Never relabel an
external object or cable as robot self to clear a refusal. Default is no added
exclusions. All fresh sweeps and actuator guards remain in force.

Run11/empty_reset11 stopped after-14.049degrees on a fresh geometric sweep:
5.391mm minimum versus5mm margin plus1mm sampling allowance. The refusal image
located the point on the actual black attached finger root. A new native finger
mask was inspected and excluded only that robot part. The reviewed continuation
empty_reset11b passed its sweeps and measured-37.325degrees with profile restored,
then stopped on endpoint correction underreach. All3post-images showed empty
fingers and unchanged self-standing bottle. Neither reset counts as bottle travel.
Six offline tests cover missing mask evidence and explicit-only forwarding.
