---
name: right-bottle-from-reviewed-cap
description: Recover a tilted or fallen capped bottle using opposing deep cap contact, monitored carrying, separate body-upright review, and independently verified supported release.
---

This is a visually supervised recovery, verified once on 2026-10-22. It is not a
zero-start replay or a cap-opening procedure. Opening/closing still requires the
operator's true-top approach and separate opposing-finger review.

## Recover the bottle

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

- `experiments/bottle_to_front/plan_grasp.py`: runtime object heading and a nearby
  reachable empty hover. The hover fallback is not final grasp acceptance.
- `experiments/cap_rotation/plan_from_reviewed_tips.py`: current measured
  fingertip/cap correction; its ray tolerance and contact depth are explicit
  hypotheses, followed by fresh public geometry checks and contact images.
- `experiments/bottle_to_front/move_reviewed.py`: execute a reviewed Cartesian
  candidate, preserving native guards; all-camera snapshot follows movement.
- `experiments/microscope_stack/payload_move.py`: whole-object sweep for a
  currently verified rigid attachment. Rebuild the envelope after internal slip.

After closing, verify a real lift. Use the public context below for carrying:

```python
with arm.attached_payload() as monitor:
    arm.move_to(measured_goal, tool_axis=reviewed_axis, solver="position_axis")
receipt = monitor.report()
```

The implementation is `hub/attachment_guard.py` plus `Arm.attached_payload` in
`hub/motion.py`. Promotion copies and a narrow patch are under
`experiments/cap_rotation/attachment_guard*`. This adds aperture feedback checks
to the existing executor. It cannot detect rotation/slip that leaves aperture
unchanged. In this run the bottle rotated within the grasp despite stable width:
do not keep using the original rigid-body orientation after that observation.

## Righting and support are different checks

`experiments/cap_rotation/review_body_vertical.py` compares reviewed projected
body-axis lines with runtime gravity in at least two registered cameras. It
also estimates their common spatial direction, without pretending that cap/base
centre pixels in different views are the same physical landmark. Manual lines
remain a hypothesis, and the result is not support proof. Example:

```bash
python experiments/cap_rotation/review_body_vertical.py \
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

Run `experiments/cap_rotation/recovery09`: deep close stopped at ratio0.6414,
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

## Fast start in a new place

Check calibration/tool capabilities; take one combined snapshot; measure cap and
body heading; plan hover/engagement; review both pads; close/lift; monitor carry;
review body axis in two cameras; seek and independently review support;
release/retreat/verify. This run included exploration and failures. A clean
new-site replay time has not been measured; do not quote it as certified speed.
