---
name: supported-turn-cycle
description: Compose one reviewed turn or observation, supported release and empty vertical/pointing move with automatic receipt handoffs and cumulative results.
---

Use `cap/cap_rotation/supported_turn_cycle.py::advance` after reading
reviewed-cap-turn and reviewed-vertical-move, current robot facts, calibration
readiness and the workspace lease/guard protocol. It composes existing guarded
adapters; it does not identify support/contact or approve images automatically.

## Fast start in a new place

1. Configure the existing turn and vertical sessions for the current robot.
   Store their paths once in a common JSON with `turn_session` and
   `vertical_session`. No current coordinates belong in this configuration.
2. Start one run with only changed angle/review and empty move parameters:

```bash
python cap/cap_rotation/supported_turn_cycle.py \
  --session cycle-session.json --run trial \
  --angle-deg 16 --turn-review actual-turn-review.json \
  --distance-m .04 --toward-down-deg -5
```

   Omit angle/review for read-only observation as the first stage. Use
   `--record-reviewed --turn-review actual-credit.json` to start from the last
   reviewed turn. New grasp/history options are forwarded to the existing turn
   API. This is not permission to replay an uncertain turn.
3. Inspect every returned camera panel, opening originals for ambiguous contact.
   The returned `needs_support_review` result includes the exact snapshot source.
   Supply a JSON with that `views` path, all `reviewed_cameras`, concrete
   `evidence`, and `upright`, `base_on_table`, `stable`, `opening_sweep_clear` true
   only when observed. Include the existing `journey_credit` for pending body
   travel; the API credits it before release in this same call.

   The turn stage returns `cap_rotation` from the shared cap-rotation ledger
   (see `cap/cap_rotation/SKILL.md`): how far this cap has been turned, and how
   much of the config's `total_open_deg` is left before it can come off. A turn
   review may also carry `cap_turned_relative_to_body` — whether the images
   showed the cap moving on its threads or the whole body turning with it.
   Asked for in Slack on 2026-12-11 for every cap-turning task; the ledger
   records and reports only, and refuses no turn, release or move.

```bash
python cap/cap_rotation/supported_turn_cycle.py \
  --run trial --release-review actual-support.json
```

4. After opening, independently verify the bottle remains supported and the
   gripper is empty. Resume with `--run trial --empty-review actual-empty.json`.
   The review identifies the returned release `views`, every `reviewed_cameras`,
   `evidence`, and true `empty_gripper`, `bottle_supported`,
   `whole_empty_sweep_clear`. The API passes the reviewed empty move to the
   existing plan/move/capture API, then returns all stages together. Inspect its
   final images; `needs_final_image_review` is not an automatic success claim.

### The empty move is not how you get back to the next stroke

Slack, 2026-12-11, under the "Opening the flask's cap" video:
「いちいち上に上げてるのだとしたらそれやめて、離したらその場で回転戻してまた
戻って回すのがいい」 — between the strokes of one cap, the hand does not travel.
Let go, unwind the wrist where it stands, close on the same cap and turn again.
That whole cycle is `cap/supported-cap-loop` (`CapLoop`, policy `reset:
'in_place'`, its default): use it to turn a cap repeatedly, rather than this
unit plus a reset by hand.

This unit's empty vertical/pointing move is for leaving the object afterwards —
retreating, or making room for something else — not for the gap between two
strokes of the same cap. Each use of it costs the move plus its review, which is
exactly what that comment was about.

Python callers may supply `reviewer(stage, evidence)` returning these actual
interpretations. Then one `advance(...)` call performs the whole chain. A
reviewer that returns `None` pauses at that review boundary. The callback must
inspect current images; never prefill judgments about future release images.

All result stages include original adapter verdicts, numbers and image links,
plus stage timing. `cycle.json` retains completed stages between commands; no
manual observation/output path wiring or repeated earlier-stage dispatch.
Snapshots must be stationary, match the review and include every camera within
120seconds. A live pose/aperture check precedes release and empty movement.
The native release adapter still independently checks support review and pose.
If that same support review explicitly confirms `empty_gripper: true` and the
pose-bound opening is already at least 0.9, the release stage returns
`already_open_verified` without another opening command. Aperture alone cannot
skip it. A prior native failure is never converted to success by this branch.

An exclusive run lock and durable `inflight` marker survive interruption even
between receipt creation and stage advancement. If it remains, inspect backend
receipts and hardware before recovery; never delete it to repeat a move. Failed
release never advances to empty motion. Unknown source/profile recovery blocks
the chain. Different arm/hub sessions are refused before motion. Use one cycle
at a time per shared turn session.

## Evidence and bench dependencies

Created2026-10-22 from repeatedly exercised turn, release and empty-move adapters.
Offline tests cover one-call callbacks, resume without replay, missing-camera
review, pending body credit, unknown dispatch, crash during stage commit, release
faults and mismatched arms. Full live chain timing is recorded separately from
these component trials; cross-bench replay is not certified. Existing calibration,
visibility, supported-object review and native motion adapter dependencies apply.

Live run11/cycle16_align demonstrated that a release adapter error stopped the
chain before empty movement: repeating an already-open command produced no
directional response. The fault remains recorded. Run11/cycle16_align2 then used
fresh explicit empty/open evidence, skipped that unnecessary endpoint command,
and completed the existing guarded fixed-jaw pointing move. Source capture took
2.345 seconds, the move stage 23.326 seconds, and total wall time including actual
image review was 42.890 seconds. Measured flange residual was 0.64 mm, requested
axis error 2.3 degrees; all three final panels showed unchanged independent bottle
standing and an empty gripper. This validates the observation/skip/move path,
not a loaded turn or bottle angular travel. Thirteen composition tests passed;
native guards and task thresholds were unchanged by this integration.

The full loaded sequence then ran in run11/cycle16_return. Turn requested
16.394992 degrees and measured 15.799006 before native angular correction stopped
for no bounded progress; the original partial verdict was retained. Actual
three-camera review credited body attachment, then the same API released the
bottle and ran the empty upward retreat. Source 69.966 s, accounting 0.083 s,
release 6.757 s, empty move 19.905 s; wall time including reviews 191.488 s.
All final panels were inspected: bottle independently upright and fingers clear.
Retreat flange residual 2.34 mm was outside its numerical positional target,
with requested-axis error 0.3 degrees; visual clearance was verified separately.
The final-image-review.json preserves that distinction. Journey endpoint
acceptance was explicitly adapted to the existing allowed 1 degree under the
operator's instruction: outbound 359.703006, return 359.404015 degrees. These
are encoder totals with visual attachment checks, not independent bottle angles.
