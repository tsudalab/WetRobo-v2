# Held tube to another rack hole

For a held lying body placed on a table, use `carry_held_lying_to_table` in the
same module (`--table`). It takes a freshly measured held middle, target table
xy, and explicit resting-height hypothesis, then composes carry, descent and
reviewed release/withdrawal at the current full orientation. See SKILL.md for
the2026-12-08 successful10mm-error run and its limits. The interactive tool
host uses `continueTransferReview` to wait for each handoff before capturing.

`transfer_held_tube.py::transfer_held_tube(arm, config, output, review)` composes
an extraction, this unit's existing `seat`, `check_insertion`, and the cap unit's
supported release/retreat. It runs under the caller's lease and native aperture
monitor. The caller has already verified a cap grasp. `--dry-run` plans the
extraction without motion; destination planning uses fresh post-lift landmarks.
Extraction now observes aperture without closing again. `holding.gripper_ratio`
and `holding.change_ratio` are measurements, not a fresh grasp verdict; retain
the initial close's `holding_something` and width with the current images.

After the lift, `label_the_lift(arm, cfg, report)` writes what this grasp did into
the lab's labelled set of wrist pictures (`grasp/wrist-grasp-outcome`) as
`report['wrist_outcome']`: it confirms the close's record (`cfg['grasp_record']`,
the id `grip_cap` returned) with `label_source='lift'`, and again with
`'image review'` when the `lifted` review returns `held`. The lift is the first
word on the grasp that the jaw width did not decide, which is the only kind of
label a held-versus-empty classifier can be trained on — the reader's point under
the 12-08 video. `holding` is unchanged and still carries no verdict; this is
recording only, and it never stops, repeats or refuses a motion. Without a wrist
camera, a record id or a writable `state/`, it returns `{}` and nothing else changes.

The config supplies the arm, hub root, extraction distance, measured destination
`hole`, current stereo `points`, length, and optional entry/insertion distances.
No task pose, camera, hole, length, or wrist orientation is embedded in the API.
`review(label, receipt)` returns config updates after `lifted`, `seated`, and
`checked`; the last selects `action: release` or `retry`. A retry invokes the same
existing seat function using updated measurements. The CLI asks for JSON paths
at these handoffs. These are agent image reviews, not requests for a person.

`measure_transfer_landmarks(config, output)` calls tip-in-cameras for normalized
upright landmark picks, saves marked originals and enlarged details, and supplies
raw normalized points for the lower seating API. A visible tip takes precedence
over a hidden endpoint inferred from a short body-axis segment. Its measured
top-to-tip length and axis can feed `rack_holes.insertion` directly. Optional
`semantic_cap.near_m` finds the cap in both cameras; `reference_cap` reports the
final displacement from a prior measured cap JSON. All numeric results retain
ray gaps. Picks, inferred endpoints, and a detector's vacancy proposal still need
review against the actual images.

At `seated`, return this measurement receipt directly from the review callback.
The transfer passes its `measurements` to `insertion_from_measurements`, retaining
the visible tip and avoiding recapture of already selected points. `held_body`
is unnecessary when `held_top` and `held_tip` are visible. Without a visible tip,
use `held_body` and a supplied `length_mm`. Only the current seated review's
measurements are consumed; lift measurements are not a post-carry observation.
The lower `check_insertion` entry uses the same calculation when it captures
points itself. This handoff change has offline validation only (2026-12-08).

`reviewed_phase.js::reviewedPhase` accepts `runner: transfer`, `phase: measure`,
the script/config/output paths and `captureBefore: true` to capture and measure
in one call. `interactive: true` returns the live transfer session for its named
handoffs. This extends the existing wrapper instead of copying capture logic.
The measurement wrapper now omits a redundant post-measurement snapshot by
default: inspect the measurement's saved marked source images. A separate
`captureAfter:true` overview remains available. Standalone release calls with
`target` now return a named-point lookup after the retreat, retaining failures
alongside motion evidence. These wrapper defaults await physical validation.

The December10 temporary tabletop release lost the target tube's location.
Resolve the `released` review before switching to a rack manipulation: identify
the actual tube on its support and retain its point/image. If the tube is
unseen, continue recovery from its last sighting; empty jaws or a commanded
low release do not establish where it landed. See the dated SKILL.md Hindsight.

## Physical evidence, 2026-12-08

`transfer_20261208_codex/` used arm4 only. Camera-height grasp closed at39.7mm;
after86.51mm extraction it read39.5mm and holding_something=true. The transfer
kept449 aperture samples with maximum ratio change0.001 and no warning. It moved
to the measured free hole front-2, opened to68.8mm and retreated50mm; subsequent
images showed the tube independently standing in the different hole.

The first empty approach shifted/rotated the rack and both tubes. Exact contact
was unconfirmed; the wrist cable crossed the rack. Therefore the complete task
is partial, because the15mL tube did not retain its original table position.
No tube fell out. Rack motion was logged immediately, and cap/hole positions were
remeasured before descent. This is a successful reviewed transfer continuation,
not a clean full-task benchmark or an autonomous local-model replay.

Parking shifted/tilted the rack again; both tubes stayed in their holes. This was
also marked and reported. Arm3's before/after joint readings were unchanged.
Arm4 was visibly folded; park reported reached=false with0.0553rad residual,
similar to the0.056rad folded-start residual. Final semantic front/side cap
localization gave1.9mm ray gap and64.40mm net displacement from the initial
measurement (3.0mm initial ray gap). This net displacement includes rack motion
and tube lean; it is not the hole spacing. The final table-frame cap delta was
7.94mm forward,60.73mm right and19.89mm upward.

Initial rack detection found no fitting free hole while the rack was inclined.
After it settled, front-2 measured31.9mm, and independent stereo gave its deck
height54.45mm and0.2mm ray gap. The initial hidden-bottom estimate was shallow;
corrected visible endpoint picks gave1.6/2.6mm ray gaps and44.0mm insertion.
The final release review is saved separately in `release_review.json` and
`visible_tip_check/measurements.json`; it supersedes the earlier shallow estimate
without changing the insertion unit's numeric criteria. The rack's thin deck
allows lean: the continuous-channel tilt formula is advisory, not evidence that
an otherwise visibly inserted tube rests only on its rim.

## Fast start in a new place

### Composed measurement and preview

`transfer_held_tube.py --config CONFIG --measure-plan --output NEW_DIR` calls
`measure_transfer_landmarks` and the existing righting, approach, seating or
insertion-check phase. Set `planning.phase`, `planning.config` and optionally
`planning.bindings` (argument name to measured landmark name). For seating or
insertion checks, the default passes the current
raw image points, measured hole, length and body direction. The resulting
`planned_config.json` is the handoff to the reviewed execution wrapper.
`before_phase` optionally calls a preceding read-only phase such as `free_holes`.
The default can be overridden with `planning.use_transfer_measurements=false`.
Insertion verification reuses the measured capture instead of capturing the
same selected pixels a second time. These look-back changes await a bench trial.
These calls preview motion; they do not certify image correspondence. Inspect
the marked detail views before using their numbers. `semantic_cap.near_table`
accepts a seed in the current arm's TableFrame; optional `reach` with `depth_m`
and `lean_deg` calls top-down-reach on the measured cap. It is model evidence.

### Right-table physical evidence, 2026-12-09

`stand_right_20261209/` recovered the capped 50 mL tube initially beside the
purple rack, using arm2 only for manipulation. Existing body grasp, lying carry,
rack relocation, cap grasp, righting, seat and release phases were reused.
The rack was moved nearer arm2. Cables and failed approaches shifted/rotated it
and rolled the lying target several times; it was remeasured. No new tube fell
off the table. The other capped tube remained by the microscope base.

Default grasp roll repeatedly missed. An explicit +90 degree grasp-roll
candidate aligned the physical pads across the cap; closure measured 39.7 mm,
followed by a verified 100 mm lift. This is a task argument, not a correction
to global mounting or camera calibration. A camera-aim hover attempt had only
one usable finger view and failed; its experimental wrapper was removed.

The composed current-landmark/yaw preview led to a successful righting hover.
`seat_measure02` then composed fresh stereo landmarks with a seating preview;
the reviewed execution seated the tube and release withdrew the empty hand
100 mm. Hidden-cap picks initially gave a misleading outside result. Reviewed
visible top/tip picks and fresh images gave insertion verdict `in`: 44.2 mm
below the deck. After release and parking the tube remained independently
standing, still capped, with approximately 13 degrees lean. Final semantic
cap localization had 1.0 mm ray gap. Final hole was the large hole at the
arm2-facing end, selected as head-6 (detector numbering is not stable).

Final measured cap TableFrame coordinates were [0.34527, 0.02275, 0.12010] m;
these are evidence, not replay targets. At 12 mm grip depth, top-down-reach
reported radius 0.346 m and reachable with 15 degree lean (minimum modeled
lean 5 degrees). No cap-turn or top-grip trial was performed after placement.
Both arms were visibly folded using park, whose receipts reported reached=false
with 0.0561/0.0543 rad residuals. Preserve these receipts rather than claiming
exact zero. Six transfer tests passed. This is a visually reviewed recovery,
not a clean autonomous replay or a timing benchmark.

Check current camera registration and tool geometry. Measure cap and fitting free
hole; review vacancy. Use grip-cap-from-above's open camera-height approach where
touch would tilt a loose tube. Verify grasp, invoke this transfer function, supply
fresh held landmarks, preview the selected attitude at full insertion depth,
review insertion, release and verify standing. Include the wrist cable in the
existing approach/retreat review. Fold the
empty arm and release its lease. Keep scene selection and review time separate
from controller durations. No clean cross-bench runtime has been measured.

Bench dependencies are accepted stereo views, visible tube landmarks, rack deck
geometry, cap grip quality, and cable layout. Do not replay this run's positions.

Offline checks: `python -m pytest -q test_transfer_held_tube.py` and
`node --test test_reviewed_phase.js` from this directory.
