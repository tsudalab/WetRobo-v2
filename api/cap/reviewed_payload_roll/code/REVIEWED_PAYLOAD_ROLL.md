# Current held-object roll toward gravity

`reviewed_payload_roll.py` imports `fit_move_capture.validate_review`, public
`Arm.plan_tool_roll` / `Arm.roll_tool_by`, attached-payload monitoring and
`snapshot_all`. It measures the current mounted tool axis and runtime vertical;
it never commands a joint target or changes gains or guards. A reviewed body
axis and whole-object hull must both come from fresh stationary images at the
current pose and aperture. Opening the gripper is not part of this API.

The bounded signed roll is calculated by projecting the current body axis and
gravity onto the plane perpendicular to the tool axis. A sampled rigid-object
sweep subtracts a conservative interpolation allowance from the lowest height
above every independently measured support alternative. `--min-clearance-m`
defaults to a 10 mm engineering hypothesis, not a measured uncertainty interval.
This height check does not prove clearance from other fixtures or physical
attachment. Whole-object scene review is still required before dispatch and
after the returned capture. Source images, selected outlines and calibration
remain the limits of this envelope estimate.

```bash
python experiments/cap_rotation/reviewed_payload_roll.py \
  --hub-root "$HUB_ROOT" --arm "$ARM" --camera "$CAMERA" \
  --hull "$CURRENT_HULL" --body-review "$CURRENT_BODY_REVIEW" \
  --output "$NEW_OUTPUT" --max-angle-deg 30 \
  --scene-review "$ACTUAL_WHOLE_OBJECT_REVIEW"
```

Add `--execute` only for an actual reviewed motion. The API replans from current
feedback; a saved preview is not a motion target. Output directories cannot be
replayed. One result preserves alignment, native plan, payload height bound,
actual roll/refusal, final state and image links. A successful tool angle still
requires visual review of the object's orientation. Native faults are recorded
and never retried by this wrapper.

Eight robot-free tests cover signed angles in rotated frames, singular
alignment, an interior swept-height minimum, conservative support alternatives,
stale/empty evidence, refused sweep, native fault and no replay. The combined
five-module suite passed 128 tests on 2026-10-24.

Actual trials: `microscope_to_table_20261024/roll299_preview` found +30 degrees
toward upright, predicted body tilt 44.229 ->18.565 degrees, but swept clearance
was only5.083 mm. `roll300` requested at most20 degrees; its swept bound was
5.495 mm. Both refused before motion against the unchanged10 mm criterion.
No physical payload roll is validated, and no promotion was requested.

Subsequent clearance lift303 was interrupted by the native gain-ramp start-pose
guard. Its current pose differs from all roll299/300 inputs. Do not dispatch
from those files. Diagnose the native startup displacement first, then capture
and measure the new scene. See `microscope_to_table_20261024/control_stop303.md`.
