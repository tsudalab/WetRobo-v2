---
name: wrist-centre
description: EXPERIMENTAL, not yet working on the bench (two live tries on 2026-12-08 failed, see Status) - bring a thing (a cap) between an arm's open pads with that arm's own wrist camera, by probe moves that measure how the picture moves with the hand. Read Status before using.
---

# wrist-centre — aim the last few millimetres with the wrist camera

## Status (2026-12-08): not working yet

Two live tries on arm1 over a lying 50 mL tube's cap (records in state/analysis/wrist_centre/live1, live2):

1. 4 mm probes: the hand hardly moved (hub/motion.py: below ~10 mm the arm does not move at all), and the cap,
   cut by the picture's lower edge, gave a short centroid shift; the "correction" was 13 cm, the hand went there
   and the test script closed on the tube's body. Fixed since: 12 mm probes, divided by where the hand really
   went; a round thing cut by the edge has its middle from an ellipse through its outline; the picture motion is
   the thing's own patch found again; a correction far longer than the offset the picture shows is not made.
2. 12 mm probes: the move along the closing axis shifted the cap 3-16 px (24% smaller in the picture) and the
   other 98 px. A finger was beside the cap (the cap's middle 16 mm off the pads' middle along the closing line)
   and most likely pushed it along; the tube moved ~10 cm over the probes. The unit stopped (cap lost after a
   24 mm re-probe) and did not close.

What the pictures show: with the hand pointing straight down, module3 (arm1's wrist camera) sees the lying
cap's flat end face almost face-on - it looks obliquely, not along the fingers - so a sideways move changes
the cap's depth as much as its place in the picture. Before this can work: measure where the wrist camera
looks relative to the hand (move the empty hand over the bare table and track the table's texture), and probe
with the fingers clear of the thing.

The fixed cameras put a cap within a few millimetres at best, and a few millimetres is the difference between a
grip and a close on nothing. The wrist camera sees the cap and the line the pads close on in the same picture.

| when | what happened |
|---|---|
| 2026-12-08 09:15, arm1, local model (full thinking) | approach ended with the jaw point 3 mm from the cameras' cap point; the wrist picture showed the cap below and right of the closing line; the close met nothing (0 mm), and nine more tries by eye in the next 30 steps met nothing too |
| 2026-12-08 07:53, arm1, local model | the wrist picture showed the cap on the line but the arm's own wrist cable hung between the pads; the close took the cable |

How the picture moves when the hand moves is not assumed: two probe moves (12 mm each, square to the pointing
axis) measure it each time, so a camera that was knocked, a different arm or a different opening need no
calibration of their own. The pads' middle and the millimetre scale at their depth come from `see/wrist-views`
(`admin/site/calibrate_wrist_view.py`).

```python
import sys; sys.path[:0] = ["<hub>", "<hub>/api/see/wrist-centre"]
import wrist_centre as wc
from hub.motion import Arm

arm = Arm("arm1", token=TOKEN)          # at the approach: the gripper open, the cap about at the pads' depth
got = wc.centre(arm, ["blue cap", "blue lid", "blue object"])
got["ok"]               # the thing's middle within close_enough_mm (1.5) of the pads' middle, by the picture's scale
got["off_mm_before"], got["off_mm"]     # how far off it was, and is
got["moves"]            # each probe and correction: by_m, residual_mm, rotation_error_deg
got["pictures"]         # every wrist picture looked at, with the pads' middle (yellow cross) and the thing (red ring)
```

Then close as usual (`carry/right-bottle-from-reviewed-cap` phase `close`, or `arm.grip(0)`), and read
`holding_something`.

## Words

SAM 3 finds the thing by words. In a wrist close-up, "blue cap" can find nothing where "blue lid" and "blue
object" do (2026-12-08): give a list, plainest last; the mask nearest the pads' middle is taken.

## What it does not do

- It does not look along the pointing axis: a thing nearer or farther than the pads looks the same in the middle.
  The approach (fixed cameras, the table's height) sets the depth; this sets the two directions across it.
- It refuses nothing. If the thing is lost from the picture or the probes do not move it, it says so and stops
  moving; the hand stays where it is.

## What depends on this bench

- A wrist camera on the arm (`devices.json` "wrist_of") with a wrist-view calibration.
- Wrist frames arrive every ~6 s here (four modules share one USB root): a centring with two probes and one
  correction takes about 30 s.

## Fast start in a new place

1. `python3 admin/site/calibrate_wrist_view.py <arm> --write` (2 minutes, the gripper alone moves).
2. A live SAM 3 server (`text_segmenters`).
3. Open the gripper over the thing, call `centre`, look at the last picture in `pictures`.
