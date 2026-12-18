---
name: right-bottle-from-reviewed-cap
description: Recover a tilted or fallen capped bottle using opposing deep cap contact, monitored carrying, separate body-upright review, and independently verified supported release.
---

This is a visually supervised recovery, verified once on 2026-10-22. It is not a
zero-start replay or a cap-opening procedure. Opening/closing still requires the
operator's true-top approach and separate opposing-finger review.

## Capped tubes and rack placement (2026-12-02 extension)

For moving an already held tube from its hole to another hole, use
`transfer_held_tube.py::transfer_held_tube`; see `TRANSFER.md` for its measured
extraction/seating/release handoffs and the December8 physical result. It calls
this unit's `seat` and `check_insertion`, with current images reviewed by the agent.

### Held lying object to a table point (2026-12-08, physically verified)

Start with `right_capped_tube.py --phase measure_lying_objects` using
`cameras` (the task's accepted views), `text`, `height_m`, and any supplied
`expected_table_xy` / `target_table_xy`, plus `hub_root` and `arm`. This
observation-only call needs no lease/token. It captures the requested views
together, runs upright detection, and draws the supplied start hypothesis and
target on the first images. Review those images to establish object identity;
an empty detection list is not proof that the object is absent. Full measurements
remain in `report.json`; the CLI prints compact summaries and image paths.
Use the existing overview for surrounding obstacles. Do not manually repeat
raw-image text prompts or measure the same scene camera by camera first.

`transfer_held_tube.py::carry_held_lying_to_table(config, output, review)`
composes this unit's `move` and `release` phases. It preserves the current
full tool orientation, carries above the destination, lowers to the supplied
resting centre height, and opens/withdraws only after the caller reviews support.
Use `--table` on its CLI, or `reviewedPhase` with `runner: 'transfer'`,
`transferMode: 'table'`, `interactive: true`. At each printed review handoff,
capture current views and submit a JSON review path; actions are `continue`
after carry, `release` after verified support, or `hold` for further review.
The caller folds/releases the arm and remeasures the object after folding.

Required run inputs: `hub_root`, `arm`, own `token`, current observed
`held_middle_m`, `target_table_xy` (forward, left), `resting_height_m`,
`clearance_m`, `retreat_m`, `open_ratio`; optional `duration_s`.
The runtime `TableFrame` converts coordinates; current flange feedback and
observed held middle define this grasp's attachment offset. Height assumptions
must be labeled as such. A slip or turn requires a fresh held-middle measurement.
`--dry-run` previews both phases from current state and never opens the gripper.
Physical task completion still requires retained-grasp evidence and independent
post-release object measurement. Tests verify tilted-frame and changing-grasp
geometry. The later `move_tube_20261208_codex/` run physically verified this mode:
uncapped tube held at32.8mm, carried and released, final middle10mm from target
after folding. The earlier search failure remains recorded below.

For interactive handoffs, `reviewed_phase.js::continueTransferReview(tools,
{sessionId, reviewPath, arm, cameras})` sends the agent's saved image review to
the existing process, waits for its next review prompt or exit, then captures.
This avoids capturing while a carry is still settling. It was exercised for
the descent and release in that run; failures are retained without replay.
The measurement report includes `target_distance_m` when `target_table_xy`
is supplied (distance uses table coordinates rounded to1mm).

`right_capped_tube.py --phase measure_lying_objects` optionally segments an
upright image when the native `marks` raw orientation yields no masks. Config:
`camera`, `text`, `height_m`, or a normalized upright `box` for an already
identified object, plus `hub_root` and `arm`. It calls existing SAM,
`tip-in-cameras.long_axis` and `point_on_table`, saving marked images, details,
middle/end measurements and the explicit height hypothesis. Optional
`table_references: {label: [forward,left,height]}` annotates supplied reference
points; these are not detections. Always distinguish mask identity from geometry.

For a lying-body **pickup and same-place return**, start with observation and
current two-view localization (`semantic_body_measure`), preview the complete
top-down body approach, then use `approach` → wrist/across-pad review → `close`
→ closure review → `lift` (with the requested `lift_m` and `hold_s`) → lift
review → `move` to that lift receipt's `before.ee_xyz_m` → table-support review
→ `release`. Inspect the final tube and empty retreat, restore the wrist as
needed, park and release the lease. Rack finding, seating and righting are
not part of this task. Read the dated body-hold evidence under Hindsight;
its coordinates and height hypothesis are not defaults for a new target.

Start with the observation-only `reviewedPhase(tools, {arm})` and read the
acquisition readiness items for the phase being used. Missing
`torque_model.firm_rise_Nm` leaves native contact handling at its defaults;
retain that behavior and report the fallback. Inability to write a commissioning
record is not by itself a reason to abandon a grasp. Diagnose actual runtime
refusals or observed obstruction; do not change native guards. Accepted camera
registration and actual finger/object correspondence remain separate questions.

`right_capped_tube.py` extends this unit with importable `run(config, phase,
output, dry_run=False)`, `measure`, `upright_turn`, `tip_at_insertion`, and
`plane_correspondence`. `reviewed_phase.js::reviewedPhase(tools,args)` composes
MCP outcome snapshots with the Python phase. Its continuation accepts a
`reviewedEvent` and evidence after visual review, calling the hub event recorder
without replaying a motion. It can also return a following API search.

The configuration supplies `hub_root`, `arm`, the caller's lease `token`, and
current measured targets. Runtime tool offsets, vertical and current pose come
from `Arm`; camera transformations always specify that arm. No calibration or
hub configuration is changed. The default opening convention is the mounted
physical finger-travel axis (link6 y in the hub's stock tool model), transformed
using the current arm's mounting record. Historical configs that compensated
the old unmounted-x convention need `grasp_reference: "unmounted_x"` to retain
their old meaning; they are evidence, not poses to replay in a changed scene.

Phases are `measure`, `measure_depth`, `plane_correspondence`, `approach`, `close`, `close_lift`, `right`,
`preview_yaws`, `move`, `lift`, `place_tip`, `seat`, `grip`, `release`, `home`, and `park`,
and two that move nothing: `free_holes` and `check_insertion`.

For a visually confirmed empty closure, `grip_before_ratio` optionally reopens
the fingers before the planned corrective movement in that same call. Its
receipt is retained beside the move receipt. Reducing aperture in `close`,
`grip`, or this optional pre-move action uses the public `Arm.pressing()`
context; ordinary reaches retain the native firm-rise response. On 2026-12-06
this reopening/correction composition ran on arm2, but the correction stopped
on firm resistance near the microscope. It did not establish a flask grasp.
See `microscope/microscope_imaging_cycle/run_stage_to_table_1` for the failed
stage-removal attempt. Neither a valid approach plan nor a nonempty-looking
projection establishes opposing physical finger contact.

**To put a held tube into a rack hole, use `seat`** (below): its first step measures
the current tip in two views, then translates at the current gripper orientation.
Review support in the resulting images and use `release`. This is also a valid
rack workflow through `place_tip`; it was the successful placement continuation
in the partial microtube trial. Automatic template correction is opt-in.

For a **lying tube that must first be righted**, start the righting plan with
`preview_yaws` at the eventual measured insertion target: supply current
`observed_cap_m`, `observed_tip_m`, `body_direction`, and either `tip_target_m`
or `insertion_hole_m` with `insertion_depth_m`. A convenient free-space jaw
destination alone does not test whether that orientation can later enter the
rack. The preview defaults to six yaw hypotheses and returns the best native
validity/orientation/position result first. `yaw_candidates_deg` overrides the
search hypotheses. These are read-only proposals, not measured poses or cable
clearance. Select the actual sweep from fixed views, right the retained tube
above the rack, remeasure its tip, then translate into the selected hole with
`seat`/`place_tip`. Do not execute an insertion-level preview as an unreviewed
rotation through the rack.

Without an explicit roll/yaw adjustment, `approach` plans the grasp both ways round (the asked roll, and half a turn about the tool axis, which is the
same grasp with the fingers swapped) and takes the one the arm reaches with less joint travel; the report's
`half_turn` says which. `grasp_half_turn: false` keeps the asked roll. Added 2026-12-03: arm1's wrist stops
at +1.336 rad (its profile's `reach_rad`, which the planner now keeps inside), and grasps that needed more
stalled half-turned on 2026-12-02.

An explicit `grasp_tool_roll_deg` or `grasp_yaw_deg` now preserves that selected
orientation by default, including an explicit zero. Use `grasp_half_turn: "auto"`
to request alternatives in that case. Equivalent endpoint finger lines do not
mean equivalent wrist sweeps near a fixture. The selected preview is reused;
the public motion adapter still plans execution from current state. Zero hover
uses one endpoint, without a duplicate waypoint.

### Start with observation; close and review before choosing a lift

For a rack rim/deck, begin with `measure_depth` configured with the rack's
registry name, for example `rack: "blue_rack"`, and `depth_points` containing
only reviewed deck/rim landmarks. A named rack now selects its recorded deck
plane automatically via `see/rack-holes` facts and the runtime arm table reference.
Each named result includes `point_robot_m`, plane provenance and `target_report`
ready for NativeCapPhases. Raw depth remains diagnostic in `readings`; it is
not the rack target. No hole detection, object diameter, copied hole-centre
coordinate or manually supplied deck height is needed for this measurement.
`plane_correspondence` also accepts `rack` in place of `plane_normal` and
`plane_point_m`. These are ray/recorded-plane hypotheses, not proof of contact.
Measure tube caps/bodies separately: they are not on the rack deck plane.

`reviewedPhase(tools, {arm})` observes only, using all cameras configured
by the hub for that arm. A named `target` keeps this same table-only default.
Inspect that coverage before leasing. If the target is missing or clipped, use
`reviewedPhase(tools, {arm, target: operatorTargetDescription, phase: 'search'})`:
it captures the table views, reads the runtime camera registry and captures every
remaining camera. A failed
composite falls back to individual captures, retaining usable images alongside
each camera's error. Look at camera coverage before concluding where an object is.
The report does not classify objects or infer absence from missing views.
If the task already says the target is clipped, start with `phase: 'search'`
directly, without a separate table snapshot first.

Motion calls capture the outcome once by default. Use the preceding reviewed
observation as the before evidence; `captureBefore: true` requests another when
starting a separate phase. A dry run only calls the planner. `cameras` remains
an optional explicit override, with no front/side-only default. Fallback images
are in `observation.additional`; the normal MCP receipt remains in `after`.

After `approach`, the recommended phase is `close`. It closes without a lift,
returns the measured aperture, and captures the result through `reviewedPhase`.
For a tube already supported in a rack, first assess whether this contact has
straightened it in place. Then choose supported release/retreat or a separately
reviewed lift. `close_lift` remains an explicit combined operation for cases
where that sequence is already justified; it is not the routine rack sequence.
All gripping phases inherit the public gripper's ordinary timing unless
`grip_duration_s` is explicitly supplied; no special null override is needed.

### Into a rack: which hole, and is it in before letting go

The second tube of 2026-12-02 was pushed at one of the blue rack's small holes for half an hour (the rack
has two hole sizes and nothing said which), then let go twice resting a few millimetres into a hole on its
rim, and fell both times. Two phases answer those questions; neither refuses anything, the caller decides.

- `free_holes` (config: `arm`, `object_dia_mm`, optional `rack`, `cameras`) calls `see/rack-holes`
  (`diameter_mm`, the lower API's spelling, is also accepted; explicit
  `object_dia_mm` takes precedence, and no diameter is guessed).
  `free_holes`: the rack's holes grouped by size, the kind that fits the tube, and the free ones of that
  kind with `centre_m` on the top deck (use it as `hole_m` of `place_tip`), plus a top-down picture of the
  deck per camera (green free, red something stands in it). Look at the picture before choosing. The blue
  rack's facts (colour, deck 54.8 mm above the table) are in the object registry as `blue_rack`; a rack
  not yet there is recorded once with the hub tool `describe_object(name, rack={colour, deck_height_mm})`.
- `check_insertion` (config: `hole` = one entry of `free`, `points` with `held_top` and `held_body`
  picked in two current images, `length_mm` from the picked top point to the tube's bottom,
  `object_dia_mm`) triangulates the two points and calls `see/rack-holes` `insertion`: verdict `in`,
  `shallow`, `above` or `outside` (the axis meets the deck outside the hole: resting on the rim), the depth
  below the deck and the tilt. Run it after `place_tip` and before `release`; on anything but `in`, lift,
  re-centre and lower again rather than opening. The bottom is hidden once in the hole, so it is placed on
  the measured axis, `length_mm` below the top: a 50 mL conical tube with its cap is about 115 mm long.
- `seat` defaults to the same measured translation as `place_tip`. Supply `hole`,
  `points.held_tip` selected in two current images, `insertion_m`, and optionally
  `entry_clearance_m`. It retains the measured gripper rotation and returns
  `insertion_attempted` with the motion receipt; this is not a seating verdict.
  If the tip is hidden, supply `held_top`, `held_body` and `length_mm` instead.
  A visible `held_tip` takes precedence over the inferred endpoint. The existing
  support review, `release`, retreat and final image follow. No stored pre-lift
  flange pose, yaw search or template match is needed for this default.
- `seat` with explicit `seat_mode: "tracked"` is the experimental automatic loop
  (config: `hole`, `points` with `held_top` and `held_body` picked in two current images while the
  tube is held above the rack, `length_mm`, `object_dia_mm`; optional `insertion_m`, `entry_clearance_m`,
  `tries` (3), `open_ratio` (0.6), `retreat_m` (0.08)) does the three steps as one, up to `tries` rounds:
  bottom 3 cm above the hole, lowered along the tube's own axis to just above the rack's base, then the
  check. For the check the cap top picked before is followed in each camera (`see/rack-holes` `follow`:
  the same patch, searched where the arm's motion says it went) and triangulated, so a tube pushed up in
  the fingers by the rim is seen as such; if fewer than two cameras find it, the arm's own estimate is used
  and `check.by` says so. `in`: it opens and rises. Anything else: it rises, aims by the measured offset
  (5 mm deeper if it stopped short) and tries again. After the last round the tube stays held 3 cm above
  the hole and the report has every check picture (yellow = where the arm puts the cap top, green = where
  it was found). Added 2026-12-03 after the right table: the check said `outside` twice, the tube was moved
  to another hole and let go without one, and it fell across the rack. In the
  microtube trial this tracker matched background, so this mode is no longer
  the default. Its verdicts and slip corrections are hypotheses requiring review.

`--dry-run` calls the existing public planner without moving. Each output folder
contains the plan, measured state, results or traceback. Example with a freshly
prepared configuration (never copy an archived run's targets or token):

```bash
python carry/right-bottle-from-reviewed-cap/right_capped_tube.py \
  --config "$CURRENT_CONFIG" --phase approach --dry-run --output "$NEW_PLAN"
python -m unittest discover -s carry/right-bottle-from-reviewed-cap \
  -p test_right_capped_tube.py
```

For a motion, use the JavaScript composition and inspect the task-camera originals.
An immediate front snapshot occasionally retained the previous image despite a
new timestamp in this run; a subsequent snapshot showed the actual pose. An
unchanged picture is not evidence that a commanded motion did not happen.

The shortest intended sequence is: measure current cap/body and an appropriately
sized free hole; approach across the cap; inspect opposing pads; close and review;
lift only when needed for the transfer;
review the actual body axis; measure the current tip and hole; seat; inspect support;
open/retreat; verify standing; park and release the lease. The first tube completed
this sequence with arm4 in `run_tubes_resume_20261202/release01` and remained in
the rack during subsequent work. This session is exploration, not a certified
automatic replay or measured fast-start time.

## Hindsight

### 2026-12-08 — uncapped lying tube moved to a table target

`move_tube_20261208_codex/` completed with arm1 only. Phone5 text `clear tube`
found nothing; head `transparent tube` found distractors. Fresh phone5 box SAM
identified the uncapped tube at table(0.190,0.308)m, using the caller's14mm
centre-height hypothesis. The box/axis result is an observation, not a reusable
pixel or nominal tube length. The blue-capped tube and racks were untouched.

Top-down body approach residual3.58mm, rotation error0.74deg; closure32.8mm
and holding_something=true. A60mm lift achieved56.8mm, with32.8mm retained
through a2.002s dwell and independent fixed-camera lift images. Current stereo
held-middle picks had6.3mm ray gap. Carry and lowering used
`carry_held_lying_to_table`, preserving rotation: carry283 aperture samples
with zero change, lowering282 with maximum0.002 ratio change. Native carry,
lowering and withdrawal each took about12.3s, excluding reviews and setup.
The single-call transfer includes agent image handoffs; it is not autonomous
local-model performance. Its current targets are fixed for that attachment;
if the object slips, return hold and remeasure before starting a new transfer.

After support review, opening to84.3mm and70mm requested withdrawal left the
tube independently lying. After folding, fresh phone5 SAM measured middle
(0.200,0.050)m against target(0.210,0.050)m:10.0mm error. Three overlapping
mask proposals gave9.2–10.1mm; these are not independent measurements.
Arm2 before/after joint vectors were identical. No new fallen objects.
Park reported reached=false, residual0.0543rad; images show folded posture,
similar to the0.0535rad initial reset residual. Preserve both facts.

Fast start: accepted camera check; current uncapped-tube box/semantic identity;
body approach, close and lift reviews; current held-middle measurement; call
the transfer; review support, release, park, remeasure against requested target.
No local image calibration was needed. Setup depends on accepted camera/table
registration and a visible transparent body; height remains a stated hypothesis.
Use the same prompts, criteria and public APIs for comparison trials, and
report scene reset and model-review time separately from native motion time.

### 2026-12-08 — arm4 transfer to another rack hole, partial

Reviewed session `00000000-0000-7000-8000-000000000007` from the task through
release. The tube stood independently in front-2, but the rack moved during
empty approach and parking, moving the 15 mL tube too. The wrist cable crossed
the rack; the exact contact cause was not established. Include the cable and
whole rack in the existing approach/retreat image review, remeasure after rack
motion, and report collateral movement even when the intended transfer works.
No guessed cable envelope or new motion refusal was added.

Repeated insertion measurements cost turns because `check_insertion` discarded
the visible tip and used the earlier length and a short body-axis segment.
Initial 118.6 mm length was superseded by reviewed cap-top/tip stereo points
measuring 127.6 mm; those endpoints gave 44.0 mm insertion. Start with visible
top and tip in the same seated images when available. The shared
`insertion_from_measurements` now defaults to those endpoints for both length
and axis; hidden-tip cases retain body-axis plus supplied length. It calls the
existing rack calculation without changing its criteria.

Return the current `measure_transfer_landmarks` receipt from the `seated`
review. The transfer now consumes those measurements directly, saves them in
`insertion/check.json`, and avoids another capture/triangulation handoff. It
does not reuse measurements from the extraction or an earlier seating round.
The code changes have offline tests only since this hindsight edit; the prior
physical release used a separate reviewed endpoint calculation. Leave them for
validation by the next authorized bench task.

No new missing arm value was found in this run. Existing `needs.json` already
declares the table reference and the baseline needed only for optional timed
gripping; ordinary closure remains the demonstrated default.

### 2026-12-08 — move_lying_tube_to_table_target, stopped at target identification

Reviewed the full session `00000000-0000-7000-8000-000000000008` from the
original task through cleanup. No pickup, carry or placement occurred.

- Three raw phone5 text searches (including a lower score threshold and shorter
  prompt) returned no masks. Upright segmentation found a blue-capped tube.
  Start with the existing upright measurement phase for this workflow; do not
  spend turns changing prompts before checking rotation and the actual scene.
  This observation explains detection of that capped tube, not absence of an
  uncapped tube.
- Projecting the supplied start and destination came too late, after several
  searches and inspection of an unrelated clear rectangular object. The
  measurement phase now accepts all task cameras and both table references in
  one call. Supplied start coordinates are labeled a hypothesis; neither these
  coordinates nor a semantic match replace visual identity review. Preserve
  empty views and measurements rather than choosing a different object just
  because it is detected. In this run the matching uncapped tube remained
  unidentified; the clearly visible capped tube was around forward 0.49 m,
  left 0.274 m using a **14 mm height hypothesis**.
- The first measurement invocation reached the motion dispatcher and raised
  `KeyError: token`: the new phase branch had been inserted into the wrong
  function. It was corrected before any lease or manipulation. The regression
  test now invokes `run(..., 'measure_lying_objects')` without a token and with
  two mocked cameras; measurement stays ahead of actuator construction.
- Long, combined skill/source reads were truncated; inspect the unit's task
  entry first and read only needed implementation sections. Measurement CLI
  output is now compact, with the full report retained on disk.
- Acquisition for final cleanup surfaced pre-existing fallen-tube records.
  They are history, not proof that the current target fell. No new fall was
  observed. The leased zero handover visibly folded arm1 but reported
  `at_zero=false`, worst joint residual 0.0548 rad. Preserve both the receipt
  and folded image; do not repeat folding solely to chase numerical zero.
- No new missing arm-profile value was found. Accepted head/phone5 records
  and the table height were present. `needs.json` already names the table
  height and calibration dependencies; a missing task object is not a missing
  commissioning parameter and adds no readiness refusal.
- The new table-transfer function had offline tests only. The look-back adds
  batched measurement/regression coverage, also offline only. Keep these code
  edits local until their own next physical use is evaluated. This run is not
  a successful transfer baseline for comparing agents.

### 2026-12-08 — look-back on hold_tube_1207-2105-1

Reviewed session `00000000-0000-7000-8000-000000000009` from its original
request through the final report. The first approach, closure, lift and return
worked. Keep those physical phases and the native guards unchanged.

- The wrapper's post-lift advice unconditionally sent the caller to tube-tip
  and rack-hole measurement. That belongs to rack placement, not a body hold.
  It now leads with attachment/rise/dwell review and a same-place return using
  the current lift's saved pre-lift position; rack measurement is conditional
  on the requested destination. This is guidance only: no automatic return,
  release or new refusal check. The wrapper change has offline tests only and
  awaits its next real use before sharing as a confirmed code change.
- Startup wasted reads on the obsolete `skills/empirical-image-calibration`
  path and on long righting/insertion history. Use the current
  `calibrate/empirical-image-calibration/SKILL.md` and the pickup/return start
  sequence above. The attempt to add another measurement script was rejected
  by reuse discovery; extending this unit with `semantic_body_measure` worked.
  Reuse that phase rather than writing another triangulation wrapper.
- Home and park were slow; home ultimately reached, while park returned
  `reached=false` at 0.0545 rad despite the physically folded arm. The cause
  of that residual was not diagnosed. Preserve native status and image evidence
  separately; do not replay park merely to chase numerical zero. Home restored
  the turned wrist, so this run does not establish that skipping it is safe.
- Direct `git add` failed because `.git` was read-only. The normal lease
  release committed the work. Leave look-back edits for the hub's stop hook;
  do not use `submit_work` to work around the filesystem or claim a new replay.
- Acquisition reported no missing arm requirements: table height, firm-rise
  data and accepted head/phone5 registrations were available. No new entry in
  `needs.json` is warranted by this run. Wrist evidence still needs the fixed
  across-finger views; its closing-line overlay alone has no depth.

### 2026-12-08 — lying-body pickup, short hold and same-place return

`hold_tube_20261208_trial2/` exercised the existing `approach`, `close`,
`lift`, `move`, and `release` phases on arm1, with head/phone5 localization
and module3 pad review. The tube body closed at 33.2 mm; the 30 mm requested
lift measured 27.51 mm along registered vertical. `holding_something` stayed
true at 33.2 mm during a measured 2.0019 s dwell. Return targeted the measured
pre-lift flange pose and ended 1.92 mm away; opening and upward withdrawal
left the tube independently lying on the table. These are reviewed live
results, not a replay certification or permission to reuse the run's targets.

For this variation, `semantic_body_measure` composes `tip-in-cameras`'s
`point_from_picks` (current normalized upright cap/body/tip landmarks) and
`point_of` (SAM 3 blue-cap identification near the reviewed cap estimate).
Supply `cameras` and `picks` in the configuration. It saves annotated raw
images, ray gaps and the semantic result, without moving. Inspect these;
the manual body point and proposed pad height remain hypotheses. This run's
semantic cap ray gap was 3.9 mm. Registered table height plus an explicit
22 mm jaw-height hypothesis kept the tips above the table for body pickup.

`lift` and `close_lift` accept optional `hold_s`. After their normal public
move they obtain a fresh public `grip(0, expect='object')` receipt, retain
before/after dwell states and elapsed monotonic time, then return for the
usual image review. This optional dwell never runs on a return/release phase.
Use separate reviewed closure, lift and return; a commanded lift is not proof
of attachment. Acquire/runtime table and camera records are destination data.

Fast start: verify current registration, identify the lying target in both
fixed views, measure cap/body direction, preview the complete body-height
approach, execute and review module wrist plus fixed across-finger views,
close, lift/hold, return to this run's pre-lift pose, review support, release
and retreat. The physical approach took 12.49 s; lift and return took 8.28
and 8.31 s. These exclude model review and capture time.

Cleanup reached home (worst joint residual 0.0141 rad), restoring wrist
orientation, then physically folded arm1. Native park returned `reached=false`
at 0.0545 rad worst residual, similar to the initial folded reading; final
images confirmed the folded posture. Do not report encoder-exact zero.
Arm2 remained folded throughout. Final snapshot: `1796666864797488354`.

### 2026-12-08 — hold-tube attempt abandoned on an advisory readiness item

Session `00000000-0000-7000-8000-000000000010`, task
`hold_tube_1207-2105-1`: no approach, closure or lift was attempted. The agent
treated missing `torque_model.firm_rise_Nm` and inability to write the site
profile as a mandatory calibration blocker. This was an agent decision, not a
hub refusal. `hub/readiness.py` says its list is advisory, and this unit's
existing `needs.json` already said to retain native behavior until measured.
The initial observation response now makes that continuation explicit, without
extra calls, motion, thresholds or an automatic retry.

- Head/phone5 registration checks passed (0.12/1.70 degrees table-normal error;
  recorded fit RMS 2.5/1.2 mm). Reuse valid registration and proceed to fresh
  target measurement; no image-position correction need was demonstrated.
  Avoid reading unrelated righting/insertion history as a prerequisite to a
  body pickup and return. Use this unit's approach, separate close and lift
  phases, with current wrist and across-pad review. That sequence was not tested
  by this attempt and is not newly certified here.
- Cleanup `park` returned `reached=false`, worst error 0.0544 rad and zero
  measured joint change. The arm was already visually folded, remained
  stationary, and was released. Preserve both facts; do not label the native
  goal reached or turn this numerical result into evidence that a grasp failed.
  The cause of the residual was not diagnosed. Before/after snapshots are
  `1796660602489667131` and `1796660714942019729`; local cleanup receipt is
  `hold_tube_20261208_codex/park/report.json`.
- The 2026-12-07 `c5fd9a9` change ranked insertion-yaw previews and added
  `needs.json`. No preview or insertion ran here. Keep that change: the warning
  was misinterpreted, not a new runtime refusal. The logged unit failure concerns
  only native parking, not the unexercised grasp or insertion code.
- The missing profile value was already declared in `needs.json`; its wording
  now distinguishes commissioning from execution and includes the measurement
  script's required `--spot` argument. Do not copy another arm's measurements.

This look-back changes guidance only, not actuator behavior. Offline tests do
not establish a physical pickup or validate the revised guidance on the bench.

### 2026-12-07 — evening left-table cleanup: tube restored, rack left displaced

Reviewed session `00000000-0000-7000-8000-000000000011` from the original
request and phase receipts in `tidy_left_20261207/`. The capped 50 mL tube
remained independently upright after release and withdrawal (final snapshot
`1796641516403825440`). The green rack was not touched: a safe grasp and cable
route around its open microtubes was not established. Its fallen entry remains.
This was a supervised partial cleanup, not an autonomous replay.

- **Pickup geometry:** arm4 cap-end previews had large orientation errors;
  arm3's oblique near-cap body grasp closed to 33.0 mm and lifted about 59 mm.
  The 18 mm cap inset was a run-specific proposal, not a new default. Plan grip
  and eventual insertion posture together; use an across-pad view and measured
  closure before a separate lift. Own-wrist overlap alone is insufficient.
- **Repeated insertion/righting detour:** a free-area upright pose did not
  remain reachable at the rack. Two descents encountered load and backed off;
  subsequent translations changed the tube's attitude and stopped short.
  Surface identity was not established by load. The existing yaw preview at
  the insertion target finally found a near-exact orientation at -60 degrees
  in that measured state; reorientation above the rack then enabled insertion.
  Begin with the goal-position preview described above. The preview now supplies
  default search hypotheses and ranks orientation error before position error;
  no new acceptance threshold or automatic motion was added. Do not replay -60
  degrees, the old goal, or the old grasp after the scene changes.
- **Rack measurements:** `free_holes` mislabeled an occupied hole and later
  grouped 12.2–33.0 mm detections as one 23.6 mm kind. Use actual hole identity
  in both views, not a green circle alone. Missing `frame.table_up_m` made the
  recorded-plane estimate depend on another setup's fallback; stereo deck
  measurements were used instead. Contact and independent support require
  their own image review. A late insertion estimate gave 38.6 mm depth but
  13.6 mm axis offset; uncertain deck/hole correspondence made that numeric
  verdict insufficient. Both fixed views showed the body through the upper
  deck and support below before opening, and standing independently afterward.
- **Unnecessary timed release:** an explicitly supplied one-second grip failed
  before dispatch because the normal-load baseline was absent. Removing that
  option allowed ordinary public opening to 48.4 mm. Ordinary grip already is
  the default; keep it. `needs.json` now exposes this unit's optional dependency
  at acquisition, along with the missing table-height and firm-rise records.
  No measured baseline was invented and no profile was changed.
- **Cables, reset and finish:** inspect the full tether in fixed views before
  and after carry/roll. First rewind achieved about 103 of 129 degrees before
  timeout/backoffs; a second left 1.76 degrees. Public park physically folded
  arm3 but returned `reached=false`, worst residual 0.0491 rad. Read the native
  receipt and folded image separately; neither a process exit nor a folded
  picture proves encoder-exact zero. Arm4 stayed folded, both leases released.
  An initially stale-looking outcome image was resolved by a new stationary
  observation, not replaying the action.

The mounted-finger convention, explicit-orientation preservation, ordinary grip,
and measured-translation defaults were exercised; reverting them would not
resolve the insertion-position reach issue. The new yaw ranking is offline
tested only and stays in this workspace until its own next bench step works.

### 2026-12-07 — afternoon body recovery and cable displacement

In `../../cap/two-arm-threaded-cap/left_wrist_retry_20261207/`,
a top-down body grasp closed to 32.1 mm and retained lift. The wrist view
showed opposing body walls between textured pads. This grip made an upright
tube require a horizontal tool direction; the executed near-upright move
retained about 15.08° orientation residual. Use the existing righting preview
to consider pickup attitude and eventual upright pose together. This failed
trial establishes no new default attitude.

The green rack moved during righting and again on reverse rotation. Cable
snag is suspected, but the contact point was unseen. Local wrist imagery
and a slack loop did not reveal the complete tether sweep. Use fixed views
for the full route and intermediate rack relationship; reversing a trajectory
does not prove snag release. Existing Cartesian geometry does not model the
cable. Final recovery left the capped tube independently supported horizontally
on the table in three fixed cameras; rack return was not achieved.

### 2026-12-07 — left-table body pickup succeeded, carry snagged the rack

Session `00000000-0000-7000-8000-000000000012` and
`../../cap/two-arm-threaded-cap/open_left_wrist_20261207/` show a31.8 mm body hold
and about63 mm extraction, followed by a tipped blue rack and displaced15 mL
tube during carry. The fixed views show a stretched wrist-camera cable crossing
the rack; the exact snag point is unknown. A clear gripper route and a close wrist
picture did not describe the tether sweep. Use existing wide fixed views to
trace the full cable through extraction, travel and wrist return. A cap that
fills the wrist image hides pads and table contact; it is not grasp proof.

The initial horizontal-body descent was unreachable. Plan the full body-height
approach with `--dry-run` before committing to its hover; a downward-leaning side
approach worked here, while cap turning still requires straight-down approach.
Keep the previous explicit-orientation default: an automatic half turn would
change the cable sweep, and no evidence here supports restoring that alternative.

After the opening failed, the original rack hole was no longer usable. Existing
`right` with a reviewed body tilt and ordinary translations placed the still-capped
tube horizontally on clear tabletop. One tilt direction was unreachable; another
was planned and executed. Do not make its angle/direction a universal default.
The last10 mm descent achieved only about2 mm with fingers at the table; small
ordinary openings allowed the low settle. Side and Orbbec confirmed support after
withdrawal. This recovery is not original-hole return or successful opening.
Timed opening failed before dispatch due to missing load calibration; ordinary
grip was already the default, so retain it rather than adding an automatic retry.

### 2026-12-06 — stage-to-table flask removal failed

Evidence: `microscope/microscope_imaging_cycle/run_stage_to_table_1/RESULT.json`
and its phase receipts. No grasp, lift or tabletop transfer was verified.

- Start by identifying opposing body-wall contact surfaces and actual finger
  travel in the original camera pixels. End-centre side insertions pushed the
  flask behind the column. After displacement, revise the approach geometry
  from fresh pictures instead of extending the same insertion. An end-face
  point alone is not a grasp. No successful approach was found in this run.
- Arm1 previews had large pose residuals; visiting home first cost time without
  making that grasp reachable. Preview from current state; home is optional.
- Arm2's physical opening looked vertical when the mounted-axis model predicted
  horizontal. The inherited mounted-y convention matches the hub model, but
  its physical correspondence on this arm was not established. Review actual
  finger positions through the existing alignment API; do not rewrite camera
  calibration or assume the historical unmounted-x convention is the answer.
- A roll near the stage met firm rise; withdrawal allowed the roll to finish.
  Complete alignment in observed free space before insertion. Automatic
  half-turn selection also changed a selected angled approach; its contribution
  to contact is unknown. Explicit roll/yaw now stays fixed by default, with
  alternative planning available when requested.
- The angled contact review incorrectly inferred bilateral contact from image
  overlap. Closure measured zero aperture, empty; no lift followed. Keep closure
  separate from lift, inspect the walls between the pads and use actual aperture
  and images to revise the grasp. That positive review is not a precedent.
- Advancing after reopening met firm rise near the optics. Exact contact
  identity remains unknown. Read the receipt, inspect images, withdraw and change
  approach; do not relabel ordinary reaches as pressing to pass obstruction.
- Timed grip failed because arm2 lacked its required load record. Ordinary
  public grip worked. Leave duration unspecified unless a timed action is
  needed; intentional closing uses the public pressing context.
- Native park physically folded both arms but returned `reached=false` with
  about 0.054 rad residual. Preserve this distinction from exact numerical zero.
  Both leases were released; small fixture displacement cannot be ruled out.

Earlier reflection review: retain table-only observation, RGB detail forwarding,
close-before-lift and measured-orientation corrections; they supplied useful
evidence. Rack/seating changes were not exercised. The mounted-axis change is
model-based, not physically validated by this failed grasp. Duplicate candidate
planning and the zero-hover waypoint are removed; explicit visual roll no longer
implicitly requests half-turn search. These changes have offline tests, not a
successful physical replay. No new limits or refusal checks were added.

### 2026-12-06 — second right-table run: verified rack return, failed cap carry

The initial holder descent touched the tube cap, tilted it and shifted the blue
rack slightly. Actual finger review, roll correction and a revised body approach
then obtained a 34 mm grip and lifted the tube clear. Prefer current measured
pad direction and body/cap geometry to nominal gripper yaw; these successful
measurements do not authorize replaying the run's roll or pose.

After opening, fixed-orientation return paths were unreachable. Existing
`preview_yaws` and `right` used the current tube axis to choose a reachable
upright route; stale/intermediate camera frames were discarded and remeasured.
The final `seat` measured the actual tip, inserted into the original hole, and
`release` opened then retreated. Both views showed independent upright support.
This supports retaining the earlier reviewed measured-tip seat default; it is
not evidence for restoring automatic template tracking or guessed tip depth.

Rear-cap recovery through this unit's preserved-orientation path and lift worked
at 37.9 mm aperture. The subsequent failed carry switched to the cap adapter's
ordinary endpoint move and omitted this unit's attachment monitor. It swept
pink tubes, triggered firm-rise, lost the cap and shifted a protected tube.
Keep using this unit's `move`/`right` and `verified_payload` for reviewed carries;
the cap adapter now defaults to the same public Cartesian primitive and enables
the existing monitor for held travel. Do not promote the failed tilted route.
Head's surface estimate used a stated cap-height hypothesis and phone5 did not
cover the rear cap; such a projection is not stereo contact evidence. The final
all-camera search did not locate the lost cap. Task remained partial.

### 2026-12-06 — clipped target, diameter-key retry, no pickup

Session `00000000-0000-7000-8000-000000000013`, reviewed from the original
operator request, and `cap/two-arm-threaded-cap/open_left_20261206/RESULT.json`
record no tube approach or grasp. Front showed only cap fragment raw box
`[680,0,719,61]`; the body and occupied hole were outside the view. The other
camera search did not resolve them. SAM depth placed this opaque cap fragment
5.3 mm below the table and had zero high-confidence depth fraction: its
`see_through` label was a depth failure, not evidence that the blue cap was clear.
Do not substitute the table projection for its cap centre.

The first `free_holes` call failed on `object_dia_mm` despite a supplied
`diameter_mm`. The helper now accepts both spellings and preserves existing
key precedence. The corrected call used the recorded deck plane and returned
no hole candidates; the inspected top view was clipped. This says nothing
about whether a visible rim can be measured or whether a holder can reach the
tube. Use hole finding for hole selection, not as a body-grasp prerequisite.

Start the existing full camera search directly when clipping is already known
from the task, and inspect its originals before leasing just to investigate.
Once current tube geometry is established, the operator's intended recovery is
body grasp, straight lift out of the rack and upright carry, using
`move/top-down-reach.hold_point`; no rack relocation. No such geometry was
established here and that planner was not called. These edits do not solve the
missing observation or validate pickup. The prior seating/approach changes
were not executed; no causal evidence supports reverting them from this run.

Arm4's ordinary open returned 99.1 mm. Both public parks returned reached=false
with residuals 0.0491 rad (arm3), 0.0559 rad (arm4), despite visibly folded arms;
both leases were released. Report these separately from an exact-zero claim.
No strokes or probes ran, so rise/load remain unavailable, not zero.

### 2026-12-05 — right-table side pickup did not establish a grasp

Session `00000000-0000-7000-8000-000000000014` was reviewed from its operator
request through release. Evidence is in
`../../cap/two-arm-threaded-cap/open_right_20261205/RESULT.json`.
The nominal/quarter-turn finger orientations were judged from projected images
before matching actual pad landmarks. This led to a 12.7 mm edge closure and
rack tilt, not a tube grasp. Use the existing two-view direction-line review and
enlarged actual pad images before deriving an orientation correction; opposite
camera views can reverse finger order. A small ray residual is not proof of the
same physical landmark, and fingertip, pad centre and flange are different points.
The later 26.61-degree closing-tilt estimate remained a manual-line hypothesis.

The empty turner left at home hid the holder contact in phone5. Expose the target
and both tool landmarks during the threaded API's initial scene preparation,
then measure. Whole-hand approaches still touched the cap/rack; the last body
approach missed by 25.590 mm and 12.083 degrees. Retain these native errors with
the picture, and select a different measured approach after contact rather than
reusing the proposed endpoint. The rack displaced the adjacent protected clear
dish; inspect attached/crossing cables and neighboring items when reviewing the
whole scene, and compare them with the initial images after contact.

The `2ce6788` named-target default captured unrelated cameras despite sufficient
right-table coverage. Named targets now default to the selected table; full
camera search remains explicit for missing coverage and camera failure recovery
remains available. This changes observation scope, not robot permissions.
The `284ad3f` nominal mounted-axis convention did not establish physical pad
alignment, but this run did not measure a replacement mount transform; no
mount/profile change is justified. The prior seating, insertion retry and
measured-tip placement changes were not executed. RGB enlargement was useful;
no righting, seating or opening success was established by this run.

### 2026-12-05 — left-table rim attempt dragged a camera cable

Evidence: `cap/two-arm-threaded-cap/open_left_20261205/RESULT.json`; reviewed
session `00000000-0000-7000-8000-000000000015`, from the operator request through
stop and release. No rack grasp, inward slide, cap stroke or probe succeeded.

- Raw LiDAR points on the perforated blue rack measured mixed deck/table depth.
  Repeated point windows and reachable endpoint plans did not repair that error.
  `see/rack-holes/SKILL.md` already documented it. Read its recorded deck geometry
  first; the named-rack measurement default above now composes that lookup and
  projection in one phase. It retains uncertainty and does not change calibration.
- A horizontal elevated approach was refused before motion (0.262 mm position
  residual, 2.630 degrees axis error). A tilted approach did execute. This is not
  evidence that the rack is outside both arms' reach or that limits need changing.
- An explicit one-second close required normal-load variation missing from arm4's
  profile and did not dispatch. Ordinary public grip subsequently measured 0.0 mm:
  an empty grasp. Keep ordinary public timing as the existing default; no fallback
  silently changes a requested timed command or claims that an empty close holds.
- A measured 38.9 mm forward correction pushed the rack outward and tugged the
  cable connected to the protected loose camera module. The withdrawal and rise
  did not establish complete disengagement: a later high approach again moved
  the cable/module and rack. The exact snag point remains unknown. Review the
  cable route over fingers, housing and rack, and both cable endpoints after
  displacement; an elevated jaw point alone does not show that a cable is free.
  Do not reuse these coordinates or describe this as a successful rack slide.
- Front image overlap left the inner finger occluded; the contact-review receipt
  explicitly did not establish opposing contact. Read the actual closure and
  object motion before selecting a transport action. The final stop is preserved;
  arm4 stayed extended, arm3 looked folded with 0.0491 rad zero residual, and both
  leases were released. Onsite cable/rack inspection remains necessary.

The earlier search and RGB-detail changes supplied useful evidence and were not
the cause. Seating, righting, half-turn grasp selection and the cap probe were
not exercised. There is no evidence here to revert or validate those changes.
This revision is software-only; no new motion limits, refusal checks, automatic
retries or claim of a successful relocation are introduced.

### 2026-12-04 — consolidate target coverage search before leasing

The left-table cap task (`cap/two-arm-threaded-cap/open_left_20261204/RESULT.json`)
leased both arms after a reduced overview, then discovered that the target was
clipped in front and absent in side. Several separate capture batches, including
a stale-module composite failure, repeated this unit's existing search path.
Supplying `target` now selects that path by default when no phase is specified;
one call retains the successful views and individual failures. It takes no lease
and makes no visibility verdict or motion refusal. Explicit phases still use
their usual table snapshots, so the full search is not repeated after every move.
The cap skill documents the complete failure and the prior changes that were
never exercised. Two new offline tests cover default search, stale-composite
fallback, and preservation of explicit motion behavior. No object was manipulated
in that run; this revision does not establish successful cap handling.

### 2026-12-04 — hinged microtube lid remained open

Reviewed the session from its initial request through the released-arm outcome;
evidence is `cap/supported-cap-loop/run_hinged_20261204/RESULT.json` and that
run's phase receipts. These helpers supplied observation, correspondence and
Cartesian motion; neither bottle righting nor a screw-cap loop was the task.
The selected tube remained upright, but closure was not achieved in two views.

- Start a small-feature review with the whole-hand views and target RGB crops
  from the same capture. `reviewedPhase(..., {arm, regions, ...})` now forwards
  the hub's raw normalized region boxes to `snapshot_all` for observation and
  before/after evidence. The omitted argument previously caused extra manual
  capture calls. Keep the full views for wrist, rack and neighboring objects.
- `detail_views` now defaults to RGB enlargement, retaining a separate unchanged
  pixel crop. Use `boxes` named for mouth, hinge, lid edge and actual fingertip;
  old `cap`/`body` boxes still work. Depth overlays are explicit `mode: "depth"`.
  The previous mandatory depth sampling added clutter and irrelevant sample
  boxes to transparent-lid inspection. Neither image mode certifies identity.
- Initial mouth correspondence had a 10.09 mm per-ray residual. A replacement
  gave 0.87 mm, but that fit did not independently establish that both clicks
  identified the same tiny transparent feature. Describe the physical landmark
  in both views first. `measure` captures new frames; selections from an earlier
  detail are not automatically bound to those frames. Inspect its marked results.
  For explicit saved-frame triangulation use the lower
  `cap/cap_rotation/triangulate_reviewed_point.py` capture-report interface.
- Plane projection used assumed support heights. Its old report called these
  "measured" without a source. `plane_correspondence` now records the supplied
  plane and `plane_provenance`; omission is explicitly a hypothesis. Projection
  proposes a matching feature, not a measured lid position or a calibration.
- A scoop changed the visible feature, interpreted as an upright lid in phone5;
  head later contradicted that interpretation. Lid swing and tube rotation were
  not independently separated. Reconstruct hinge, mouth and lid edge after
  contact from both views before choosing the next contact direction. Endpoint
  arrival, load, or an obscured latch does not establish snap closure. Repeated
  inward/downward passes and a separately settled press did not fix it; no
  successful force, distance or closure default was learned.
- Turning the closed empty hand while raised, then retaining its rotation near
  the rack, produced no visible collateral movement in this attempt. Preserve
  the whole-hand sweep review; this observation does not certify clearance.
- Public parking returned `reached: false`, worst residual 0.0533 rad. The arm
  appeared folded and its lease was released. Report those facts separately;
  a parked-looking image is not exact-zero feedback.

Earlier unproven changes were assessed, not blindly reverted. The observation,
mounted-gripper and preserved-rotation changes were used without a demonstrated
regression. `seat`, template tracking, rack-hole selection and the screw-cap
adapter were not executed here, so their prior defaults cannot explain this
failed closure. No motion policy or refusal condition was added. These code
changes have offline tests only; hinged-lid closure remains unproven.

### 2026-12-03 — microtube pick/hold succeeded; return caused collateral contact

Reviewed session `00000000-0000-7000-8000-000000000016` from the initial task
through release and the partial outcome, plus the stored phase receipts in
`run_microtube_20261203/`. The microtube ultimately stood independently in an
empty purple-rack hole. The full task failed the leave-other-objects-alone rule.

- **Returning the flange was not returning the tube:** the first return settled
  3.18 mm from its goal with changed rotation; the rack moved and the tube pivoted
  sideways. Aperture stayed near 0.124. Use a current visible tip and current hole
  as the translation anchors, even after a successful lift. The API now makes
  that measurement the first step of default `seat`, sharing `place_tip` code.
- **Broad reorientation caused more contact:** recovery plans were valid but
  actual rotations differed by roughly 16–21 degrees; a later move shifted the
  rack and toppled the nearby uncapped clear large tube. Current-orientation
  translation eventually worked. Righting remains an explicit operation when
  the actual body geometry needs it, not a routine step between lift and return.
  Whole-arm and carried-object sweep matters, not just an endpoint picture.
- **Wrong visual identity drove a needless lift-out:** automatic seating tracked
  background in phone5 and arm hardware in head (71.3 mm ray separation), not
  the microtube. Do not treat its inferred displacement as measured slip. The
  tracker/retry/automatic-release loop is now opt-in (`seat_mode: "tracked"`).
  Default insertion uses the reviewed tip directly and leaves the existing
  support/release review to the caller, without adding a measurement threshold.
- **Transparent tip versus attached lid:** small full-frame views obscured which
  feature was the tip. Use `detail_views` with the existing renderer in the same
  phase report, then identify the same physical point in both cameras. A visible
  endpoint now overrides length-based inference when both are supplied.
- **Release succeeded while retreat failed:** the gripper opened to 24.3 mm,
  then the 80 mm upward retreat was IK-unreachable. A 40 mm empty retreat worked.
  These distances describe this pose, not portable defaults. Failure receipts
  now retain measured after-state as well as each action receipt, so the next
  caller knows whether the fingers already opened and can select an empty retreat.
- **Park was folded, not exact zero:** 15 native segments ended with repeated
  no-progress corrections and a 0.0535 rad residual; the native operation retained
  wrist angle. Report its actual result; do not claim exact zero or bypass the
  public API with joint commands.
- **Earlier look-back assessment:** reviewed commit `b898dd77`. Its configured
  camera snapshots, no redundant pre-capture, separate close, and ordinary grip
  timing did not cause these return failures and remain. The later automatic
  `seat` loop and old obligatory righting guidance were the relevant defaults.

These revisions have offline regression coverage only; they do not turn the
partial physical trial into a certified success or a successful revised replay.

### 2026-12-03 (later) — causes found in the records, and what changed

- **The microscope was moved by a 10 cm lift** (`close01`): keeping the measured rotation, the nearest
  answer missed the point by 3.1 mm, so the hub's planner took another branch 3.1 rad away at the shoulder
  (with a worse rotation). Fixed in the hub (`hub/pointing.py`): such an answer is refitted onto the point
  and answers are ranked by joint travel plus orientation residual. Replayed on all 62 plans of that run:
  only `close01` changes, now 0.38 rad instead of 3.14.
- **The wrist stalled at 1.34-1.35 rad four times** (`right16`, `lay18`, `release18`, `approach20`, at
  2.6-5.1 N m): arm1's joint 6 has a stop at +1.336 rad (measured 2026-12-03; free to at least -2.92), while
  the planner's model allowed +3. arm1's profile now records `reach_rad`, the planner keeps inside it, and
  `approach` also plans the grasp half a turn round. Turning a held tube upright still needs the wrist where
  it can go: when the plan reports a large `rotation_error_deg`, regrasp rather than force it.
- **Let go without a check after the check said `outside` twice**: `seat` now does insert, check and let go
  in one call, and never opens unless the check says `in`.

### 2026-12-03 — right-table fallen tube; placement failed

Reviewed session `00000000-0000-7000-8000-000000000017` from the operator's initial
task through release and outcome, including the saved phase receipts in
`run_right_table_20261202/`. Only arm1 was used. The final tube remained capped
on clear tabletop, not in a rack. The open tube, loose cap and fallen camera
appeared untouched. The following code changes have offline tests only; no
successful physical run validates the revised defaults yet.

- **No initial rack holes:** unrelated blue objects expanded the projected
  deck bounds. A manual image region recovered the rack. `see/rack-holes` now
  first selects the connected colour component with the most enclosed gaps,
  then the most colour pixels; a reviewed `image_regions` override remains.
  Review the selected component and actual rims. The right rack's measured
  52.7 mm deck was consistent with the registered 54.8 mm model. Fresh hole
  correspondence and tube size belong at the start, not after failed insertion.
  The temporary ROI branch also returned raw merged holes instead of the lower
  API's size/occupancy groups. It now passes the region into `free_holes`, keeping
  the same `free`, `too_small`, `occupied` and picture receipt in both cases.
- **Pushing and empty grasps:** early approaches pushed and pivoted the tube;
  later closures14 and21 returned empty aperture0. The helper's unmounted-x
  reference was mistaken for physical finger travel, requiring guessed rolls.
  `rotation_for_grasp` now defaults to mounted-y geometry and reads the runtime
  mounting angle. `grasp_tool_roll_deg` is only an additional deliberate roll,
  not a required mount correction. Inspect both actual pads and remeasure any
  displaced cap; a valid plan and projected overlap do not establish contact.
- **Microscope collision during lift:** close_lift changed q1 from about0.54
  to−2.60rad; pictures showed microscope displacement. A small Cartesian
  displacement can have a large articulated sweep. Inspect the existing public
  plan's joint path and the whole scene; use a clear Cartesian withdrawal when
  changing posture. No new branch limit or collision rule is added.
- **Failed home recovery:** home attempts stopped with contact near the
  microscope. Direct home is not an escape path. The final explicit empty
  Cartesian withdrawal cleared the scene before parking. Retain the collision
  record and remeasure moved fixtures; do not assume the microscope stayed put.
- **Cap slip into body grip:** aperture changed from36.4 to30.6mm on insertion.
  Fingers then interfered with the rack/neighboring tube, and the rack moved.
  Lift clear, remeasure tube attachment and rack, and recover a grip that leaves
  insertion clearance. Constant aperture also failed to prove unchanged tube
  direction: measure the visible axis after turning, rather than carrying a
  rigid attachment hypothesis forward indefinitely.
- **Rim release and roll-off:** shallow rim contact was released as though it
  were seating; the tube toppled across the rack. A later temporary set-down
  rolled off it. Use `check_insertion` on fresh axis/hole correspondence and
  review independent standing after retreat. The wrapper now recommends that
  existing measurement after `place_tip`. Temporary supported set-down belongs
  on a clear surface, with actual support reviewed, not an unverified rack rim.
- **Unreachable upright insertion:** an axial cap grip made the upright wrist
  approach the rack downward; many yaw previews remained unreachable. Compare
  a candidate grasp's eventual cap-up/rack pose before committing to that grip.
  The transverse regrasp attempted here did not produce a complete placement;
  no particular axis, yaw, pixel or position from this run is a proven default.
- **Hidden endpoints:** the first lift15 endpoint pair had144.8mm ray separation:
  one selected point belonged to the background. Use visible body-axis lines,
  another view, or explicitly labelled length/support-plane hypotheses for an
  occluded end. Small ray residual alone also does not establish landmark identity.
- **Positive wrist plateau:** approach20 requested q6 about2.56rad but stopped
  near1.34rad at5.21Nm. Equivalent negative rotation in approach21 reached−0.90rad.
  These are observations, not a certified travel range. Compare measured and
  planned wrist progress and consider the opposite equivalent jaw orientation
  instead of repeatedly requesting the same positive branch.
- **Correction changed orientation:** correct23 used legacy `move_to`; its
  actual tool axis changed from about[.916,−.180,−.359] to[.990,.011,−.137] and
  the cap stayed outside the jaws. `correct` now uses the same public
  `plan_path`/`move_path` full-rotation contract as other phases, with the current
  measured rotation. No special `correction_passes` option is needed. This
  removes the API mismatch, but does not claim to cure settling or tracking.
- **Important receipts were hidden:** plan `valid:true` appeared prominently
  while native contact and park `reached:false` were omitted from CLI output.
  `execution_summary` now exposes native status, residuals and planned/measured
  joint progress. It reports measurements without refusing or retrying motion.
  Two park calls left arm1 visibly folded with0.0545rad driven-joint residual;
  exact zero was not confirmed. Preserve that distinction in the final report.
- **Repeated orchestration:** the session cached an older `reviewedPhase`
  implementation and still took redundant before snapshots after the file was
  updated. Load the current entry when resuming. Use the composed call, retain
  the preceding observation, and do not repeat dry-plan camera captures.

Review of the earlier code-only change `b898dd77`: retain observation-only
startup, configured task cameras, per-camera fallback, outcome-only snapshots,
close-before-lift advice and public grip timing. None explains the demonstrated
geometry/control failures. The incorrect opening convention and legacy
correction already existed before that change; this review fixes those directly.
Do not revert another task's successful in-place straightening behavior merely
because this different transfer failed. No calibration or robot limits changed.

### 2026-12-02 — left-table evening search and straightening

Reviewed session from its initial operator task through the final outcome:
`00000000-0000-7000-8000-000000000018`; evidence is in
`run_seat_search_20261202/`. The tube remained upright about 145 seconds after
release. Full seating and recovery of the missing tube were not established.
These changes are code-tested; the revised wrapper has not had a physical replay.

- **Lost camera batch:** a stale module frame made the additional-camera
  composite throw, requiring eight separate captures by hand. Use the `search`
  phase first: per-camera fallback retains good frames and reports failures.
  Several modules faced the ceiling or obstructions; a camera count is not
  proof that the hidden rack area or floor was inspected.
- **Unnecessary snapshots and options:** every phase silently took another
  before image, then defaulted to only front/side. The side view excluded the
  target cap. The wrapper now captures the result using all configured task
  views; another before capture is opt-in. Dry plans do not recapture the bench.
- **Approach planning:** two straight-down roll choices were unreachable at
  this target; an oblique direction with the opposite equivalent jaw opening
  direction planned and executed. Review current reach and obstruction geometry
  and try an appropriate oblique cap/body approach for righting. Do not carry
  this run's axis or coordinates into a new scene or change the true-top policy
  for opening caps. The eventual contact was partial straightening, not proof
  that this approach achieves complete rack insertion.
- **Integer input failure:** an integer `body_direction` failed during in-place
  NumPy normalization before motion. `approach` now converts it to float; callers
  should not have to spell every direction component with a decimal point.
- **First empty grasp and needless lift:** `close_lift` lifted after an empty
  ratio of 0.001. Use `close` first, which returns actual closure evidence without
  moving the arm. For an already racked tube, inspect in-place straightening
  before deciding that removal and reinsertion are needed.
- **Second through fourth empty grasps:** RGB flank overlap and front LiDAR
  depth did not establish physical pad/cap overlap. Cap depth changed by
  centimetres while its image barely moved, and black-finger depth was also
  inconsistent. Inspect actual closed-pad occlusion against the cap and use
  another view or a measured correspondence when available. `measure_depth`
  retains current tool and target landmarks together, but its output is a
  surface hypothesis, not an automatic correction or a calibration. Do not
  repeat the failed grasp or default to the guessed depth offsets from this run.
- **Rack/cable contact:** the fifth approach shifted the rack; the exact contact
  was not isolated. Look at the whole finger sweep and the cable crossing the
  rack, then remeasure the displaced rack and tube. Keep this observed contact
  in the outcome instead of attributing it to the cable as a confirmed cause.
- **What helped:** the fifth closure (ratio 0.191, reported 19 mm aperture)
  straightened the supported tube without a verified lift. Opening and an
  upward retreat let independent standing be checked. This is why close-and-
  review is now the default next-step recommendation, not a stored successful
  pose or an automatically repeated pinch. The small aperture was not proof
  of a deep cap grasp. Upright appearance did not prove full insertion; retain
  `rack_holes.insertion` and its measured inputs for that separate assessment.
- **Incomplete search:** none of twelve views located the missing tube.
  Occluded and out-of-frame regions remained; report unlocated rather than
  inventing an off-table location. Do not claim the all-tube task succeeded.

Offline regression commands:

```bash
python -m unittest discover -s carry/right-bottle-from-reviewed-cap -p test_right_capped_tube.py
node --test carry/right-bottle-from-reviewed-cap/test_reviewed_phase.js
```

### Earlier afternoon recovery evidence

Measured recovery lessons from `run_tubes_resume_20261202`:

- Cap closes were about39.6–40mm on arm4 and38.7mm on arm3;33.5mm indicated
  contact below the cap after a slip. Constant aperture did not exclude internal
  tube rotation. Rebuild the cap/tip geometry after rim contact.
- The blue rack appears to have different hole sizes. Hole diameter was not
  independently measured; an undersized hole was one hypothesis for the rim
  contacts. A successful ray intersection does not establish fit. Attempted
  insertions stopped at the rim and pivoted the tube.
- A tilted tube released with only its tip at the rim fell onto the table. Shallow
  contact is not captured support. The original standing tube remained in place.
- For tilted insertion, `tip_at_insertion` keeps the body axis through the hole
  centre at the support plane. Translating the tip directly below the centre
  offsets the body at the rim. `body_tilt_deg` and `body_tilt_toward` are explicit
  placement hypotheses; `insertion_hole_m` and `insertion_depth_m` apply that
  geometry. Inspect the physical result rather than treating depth commands as
  successful insertion.
- Native full-rotation plans can say valid with appreciable rotation residuals.
  `preview_yaws` reports residuals and joints for equivalent body orientations.
  Arm4's negative wrist approach stalled near-1.714rad; reversing the equivalent
  opening direction reached the cap. These are observations, not new limits.
- Rack movement occurred during recovery, with cables draped nearby. The exact
  contribution of cable snagging versus direct contact was not isolated. A later
  oblique empty-gripper approach visibly contacted and moved the blue rack.
  Both standing tubes remained in it.
- Ordinary `Arm.grip(duration_s=None)` worked in this shell. The timed variant
  could not read the live SQLite WAL from the shell sandbox and failed before
  gripping. The public hub proxy and lease enforcement remained active.

Final scope of the December 2 run: one recovered tube stands independently in
the rack; the second fell twice after releases without sufficient insertion.
The operator subsequently prohibited further rack movement and requested a
clear-table placement, allowing a lengthwise lying fallback for a conical bottom.
At that point the second tube was no longer identifiable in the usable front or
side views. Additional module, Orbbec, laptop and RealSense views did not expose
it. Its earlier position predates rack contact, so it was not reused as a current
grasp target. Clear-table placement and stable lengthwise orientation were not
achieved or verified. This extension must not be presented as a successful
two-tube or tabletop-placement workflow. See the run's final-report.json.

Bench dependencies: two accepted left-table camera transforms, visible cap and
tip landmarks, the measured gripper opening convention, rack hole sizes, and
loose cable layout. All locations and orientations are run inputs. On a new bench,
first measure these, then follow the phase sequence above; no clean new-bench
bring-up time has yet been measured.

## Recover the bottle

### Left-table in-place straightening trial, 2026-12-02 evening

`run_seat_search_20261202` used the existing `reviewed_phase.js` and Python
phases. Four closures missed (empty ratio 0.001); the fifth stopped at 0.191
and straightened the leaning tube in its existing rack hole. Opening and a
90 mm requested upward retreat left it visually upright. No payload lift was
verified. Rack/cable contact shifted the rack during the approach. Full seating
was not independently measured, and the other missing tube was not found in
all twelve camera views. This is partial task evidence, not a completed all-tube
racking workflow.

`measure_depth` calls `hub.vision.point_at` and `to_robot` for
`depth_points={camera: {landmark: [normalized_raw_u, normalized_raw_v]}}`.
It saves marked originals and readings with three window sizes. These are
surface hypotheses: in this trial front cap depth changed by centimetres with
little image movement, and black-finger depth was inconsistent with measured
tool geometry. Do not interpret this option as calibration or grasp proof.
The side view excluded the target cap; single-view overlap repeatedly hid
the failed depth alignment. Camera transforms were left unchanged.

Use the workspace calibration prerequisite and current arm/tool facts. Acquire
fresh views together with `hub.multiview.snapshot_all`; review all original views
for final contact. A single view can hide a large body tilt.

For a fallen bottle, align the finger gap across the cap rather than along the
bottle axis. Put the cap sidewall deep between the pads; the operator's useful
cue was that little of the cap sidewall remains visible between the fingers.
Occlusion alone is not proof: independently identify both opposing pads in the
other views before closing. An oblique recovery grasp may be useful before
reaching a true-top pose.

Reusable measured planning entry points, relative to the workspace root:

- `carry/bottle_to_front/plan_grasp.py`: runtime object heading and a nearby
  reachable empty hover. The hover fallback is not final grasp acceptance.
- `cap/cap_rotation/plan_from_reviewed_tips.py`: current measured
  fingertip/cap correction; its ray tolerance and contact depth are explicit
  hypotheses, followed by fresh public geometry checks and contact images.
- `carry/bottle_to_front/move_reviewed.py`: execute a reviewed Cartesian
  candidate, preserving native guards; all-camera snapshot follows movement.
- `microscope/microscope_stack/payload_move.py`: whole-object sweep for a
  currently verified rigid attachment. Rebuild the envelope after internal slip.

After closing, verify a real lift. Use the public context below for carrying:

```python
with arm.attached_payload() as monitor:
    arm.move_to(measured_goal, tool_axis=reviewed_axis, solver="position_axis")
receipt = monitor.report()
```

The implementation is `hub/attachment_guard.py` plus `Arm.attached_payload` in
`hub/motion.py`. Promotion copies and a narrow patch are under
`cap/cap_rotation/attachment_guard*`. This adds aperture feedback checks
to the existing executor. It cannot detect rotation/slip that leaves aperture
unchanged. In this run the bottle rotated within the grasp despite stable width:
do not keep using the original rigid-body orientation after that observation.

## Righting and support are different checks

`cap/cap_rotation/review_body_vertical.py` compares reviewed projected
body-axis lines with runtime gravity in at least two registered cameras. It
also estimates their common spatial direction, without pretending that cap/base
centre pixels in different views are the same physical landmark. Manual lines
remain a hypothesis, and the result is not support proof. Example:

```bash
python cap/cap_rotation/review_body_vertical.py \
  --hub-root "$WETROBO_HUB" --views "$CURRENT_VIEWS" \
  --lines "$REVIEWED_RAW_LINES" --output "$NEW_REVIEW"
```

Each camera maps to `[[u0,v0],[u1,v1]]` in its current unrotated image.
`plan_vertical_translation.py --body-axis-review ... --body-turn-deg ...`
turns that current hypothesis toward gravity while specifying jaw translation.
Execute only a valid candidate with fresh public native/articulated path checks.
After a motion error, inspect the actual pose: a partial move may already have
reached the desired body attitude. Do not repeat the original displacement.

Use `place_contact.py` for a bounded signed-load descent. Review base/table
contact, clear footprint, no other supporting object, upright stability, and
opening sweep before `release_supported.py`. Load onset alone is insufficient.
If the tag is hidden and an old supported-height reference does not exist,
directly reviewed base contact combined with load onset can support a documented
visual release review; do not invent tag coordinates or use contradictory
triangulation as a support measurement. Verify independent standing after
opening, retreat the empty fingers, and verify again.

## Measured evidence and limits

Run `cap/cap_rotation/recovery09`: deep close stopped at ratio0.6414,
versus empty0.0014. The current stock70mm scale implies approximately44.9mm
aperture, not a certified cap diameter. A subsequent carry retained the bottle
with645 aperture samples and zero recorded width change. Body-upright review
gave side0.69degrees, head3.62degrees, estimated spatial tilt4.23degrees.
Contact descent stopped after0.456mm on joint-index2 signed delta+0.526Nm;
images independently identified the table contact. Opening to0.9786 and an
empty50mm jaw retreat left the bottle standing.

The head-camera descent refusal was nine points on the gripper palm, proven in
the saved blocker image; the fresh side-camera native check passed at17.6mm
clearance. Classify refusals in actual images before retrying. Do not apply
blanket self masks. Native torque/tracking/workspace/lease/roll guards remained.
The q6 attempts in this episode did not establish continuous360degree travel;
righting succeeded through normal Cartesian pointing instead.

## What depends on this bench

Visible cap sidewall, two useful registered camera viewpoints, the stock pad
shape, and a broad clear tabletop supported this recovery. The RealSense image
was useful visually but its calibration was withdrawn: no metric positioning
used it. All positions, tool offsets, vertical, limits, lines, and support checks
must be measured again; no pose/pixel from this run is a replay target.

## Hindsight

### 2026-12-06 — right-table body extraction, failed cap handoff

See `../../cap/two-arm-threaded-cap/open_right_20261206/RESULT.json` and session
`00000000-0000-7000-8000-000000000019`. The first model-directed approach left
one finger above the other; a later descent touched the cap and leaned the
tube. Opening and retreating, then measuring actual finger endpoints, supported
a corrected body approach. Closure measured 34.2 mm and straight extraction
74.7 mm. The clear dish shifted during closure; the exact contact cause remains
unknown. The -110 degree roll and position offset used here are trial-specific,
not a new mounting measurement or portable defaults.

Before the first body approach, use the existing actual-moving-finger review in
a clear pose and identify both real pads relative to the cap and deck. During
carry, unchanged aperture did not measure the tube's new cap position. Reusing
planned cap/tip coordinates under the names `observed_cap_m`/`observed_tip_m`
was an agent error. After carrying, use actual observations for handoff; label
predictions as predictions. The two-arm unit now remeasures the cap before its
turner approach. Choose a holding pose that also exposes that cap and separates
both full grippers, not just a tube point inside the turner's reach ring.

Immediate post-motion snapshots sometimes visually showed the preceding pose
despite recent timestamps. Use `reviewedPhase(tools, {arm})` to obtain another
observation when the pixels contradict the completed motion; do not redispatch
the movement or assume timestamp freshness proves visual correspondence. No
automatic wait duration or visibility refusal was introduced.

The prior seating/default-translation, rack-plane, detailed-view and camera-search
changes were reviewed. Seating never ran; they are not implicated by this task.
The mounted-y default did not predict the observed finger line in this run, but
neither a corrected mount nor an alternative convention was physically measured.
Keep the model assumption explicit and use real finger evidence; do not revert
several independent earlier fixes on the strength of this failed cap handoff.

## Fast start in a new place

Check calibration/tool capabilities; take one combined snapshot; measure cap and
body heading; plan hover/engagement; review both pads; close/lift; monitor carry;
review body axis in two cameras; seek and independently review support;
release/retreat/verify. This run included exploration and failures. A clean
new-site replay time has not been measured; do not quote it as certified speed.

## Right-table capped-tube attempt, 2026-12-02/03 — failed placement

Evidence is in `run_right_table_20261202/`. Several cap lifts worked, but no
independent rack placement was established. Rim-supported releases toppled or
rolled off the rack. The target was eventually released onto clear tabletop.
The microscope was displaced by an earlier motion and contacted during empty
home attempts. This episode does not certify tube insertion or recovery speed.

`reviewed_phase.js` composes each existing Python phase with current MCP camera
evidence. `preview_approaches` delegates each supplied candidate to the same
approach planner; its valid flag describes a plan, not executed pose accuracy.
Optional `grasp_tool_roll_deg` is a rotation about the approach axis. This run
used the old unmounted-x reference. The corrected default now aligns mounted
link6 y using the runtime mounting record; retain `grasp_reference: "unmounted_x"`
only to interpret old configs. Do not carry this run's compensated rolls or
pixels into the new default or another setup. Review the actual pads.

Measured arm1 examples: approach20 requested q6 about2.56rad, stopped near1.34rad
with joint6 torque5.21Nm; the opposite equivalent jaw orientation in approach21
reached q6−0.90rad. These observations do not establish a full hardware range.
The final feedback correction23 changed the tool axis substantially: its after
axis was approximately[0.990,0.011,−0.137], rather than the preceding
[0.916,−0.180,−0.359]. Flange correction alone did not put the jaw on the cap.
Native Cartesian endpoints also settled away from their planned positions;
evaluate actual images and geometry rather than treating a valid plan as contact.

`place_tip` optionally uses supplied tube length and two measured axis points,
an explicitly supplied insertion direction, and an initial lift. Length and
hidden endpoint estimates remain hypotheses unless independently measured.
Those options were explored here without successful insertion. `tool_axes`
delegates to the public pointing planner; omission retains full-rotation paths.
Home/park duration is forwarded to the existing public APIs.

## Microtube trial, 2026-12-03 — partial, collateral contact

`run_microtube_20261203/` records one arm1 microtube grasp, a measured 48.7 mm
lift and 44.7 seconds between stationary held images in head and phone5. The
return disturbed the purple rack; the tube pivoted in the grip without changing
aperture appreciably. A subsequent orientation change also toppled a nearby
clear large tube. This is not a clean task success or an autonomous replay.

The seat template matcher selected background in both views (71.3 mm ray
separation), so its inferred slip correction was not used. Current manually
reviewed tip correspondence, `place_tip`, then visual review and `release`
returned the microtube into an empty hole. It remained upright after a 40 mm
empty retreat. The initially requested 80 mm retreat was IK-unreachable.
The release phase opens before executing its retreat; a failed retreat does
not mean the tube remains grasped. Read the individual receipts.

`detail_views` optionally composes the existing saved-detail renderer with
any existing phase through `detailed_phase`. Each entry names a saved
observation, rotation, crop and optional named `boxes` (display pixels).
RGB is the default; explicit `mode: "depth"` uses the depth renderer and its
`cap` and `body` sample boxes. Results are in `detailN/`,
the phase receipt in `phase/`, and a combined `report.json`. These saved views
are inspection evidence, not fresh-motion authorization. Clear-tube depth
often belongs to the background. Re-select actual tube landmarks in both views.
No calibration or native motion policy was changed in this trial.
