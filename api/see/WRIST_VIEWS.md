# What a wrist camera's picture tells, and what it does not

Operator, 2026-12-07, after two left-table cap attempts in which the agent looked at the wrist cameras at every
step and still closed on nothing: "sort out once where what the wrist cameras see and reality differ".

**Where the camera is.** On top of the gripper body, looking along the fingers: the two pads come into the picture
from its bottom corners, and everything in front of the hand is seen end-on. It is not calibrated. While its arm is
leased it streams about four frames a second (since 2026-12-11; the frame's metadata says "streaming"); an arm
that is not leased gets a frame about every 6 s, or when asked for (snapshot_all asks).

## Where the picture and reality differed (2026-12-07, second attempt)

| what the picture seemed to say | what was true | why |
|---|---|---|
| the cap lies between the open fingers (turning arm, 15:44) | the full close met nothing (0.0 mm): the cap was beside the pads, not between them | the picture is a projection along the fingers and has no depth. A thing nearer the camera than the pads, or off the plane they close in, still falls between them in the picture |
| the body is between the pads; closed at 32.4 mm (holding arm, 16:08) | the tube sat near the fingertips. It slipped free two minutes later; the retry closed on nothing (0.8 mm) and tipped it over | how deep a thing sits along the fingers is foreshortened. A shallow hold and a deep one differ only in how large the thing looks (the hold at 32.1 mm that kept the tube filled the picture) |
| the cap is centred (holding arm, 15:09) | true, but the cap filled the picture and hid both pads | too close: the pads are behind the object |
| the cable hangs slack, clear of the fingers | the green rack moved twice, and the turning arm's fold stalled on its own tangled wrist cable. A person at the bench saw the tangle; no picture showed it | the picture shows the last 10 cm in front of the fingers, not the cable behind the hand |
| a before / after pair shows the move | sometimes both show the same pose | a frame every 6 s then (a leased arm's own camera now streams ~4 a second), and the cameras are not synchronised |

## Where it was right

- After a close: both pads on opposite sides of the body (33.1 mm and 32.1 mm; both lifts held). No fixed camera
  resolved that.
- A cable lying across the cap, where the fingers would close (15:23). The fixed cameras did not show it.
- The *other* arm's wrist camera looks across the turning fingers: it showed one finger on the cap's top (15:47)
  when the turning arm's own picture did not.

## What follows, for whoever closes a hand

1. **"Between the fingers" is never taken from the hand's own wrist picture.** Before closing on a small thing,
   find it between the pads in a second view that looks *across* the fingers: the other arm's wrist camera, or a
   fixed camera from the side. Two views along the same line are one view.
2. **The measured width decides, at once.** Close to the object's size plus a few millimetres and read what
   `grip` measured: 0 mm, or the width you commanded, means nothing is there. Do not carry on a picture.
3. **Depth of a hold:** compare how large the object looks with a hold that worked, and `test_lift` before
   carrying.
4. **Cables are looked for in the fixed views**, over the whole table, before and after every carry and every turn
   of a wrist. A wrist turned away from its zero angle has wound its cable: turn it back before folding the arm.
5. **A picture's time:** `snapshot_all` waits for frames taken after the call; a frame read straight from
   `state/frames/` may be older than the last move.

## Not done yet

- Drawn since 2026-12-07 (the operator: "do it"): each wrist picture from `snapshot_all` carries the line the pads
  close on, the two fingertips for the present opening, and ticks every 10 mm at the pads' depth
  (`see/wrist-views`). It is measured per arm with the fingers themselves, the gripper opened in steps at the
  working pose: `python3 admin/site/calibrate_wrist_view.py <arm> --write` (two minutes; look at its `check.jpg`).
  Done for arm1, arm2 and arm4. Not for arm3: at its working pose the other arm's black body is behind its
  fingers and they could not be told from it; run it again with the hand turned toward a bright plain surface.
  The tool leaves out points that are not on a finger's line and writes nothing that is not the fingers' own lines. A thing is between the pads only if it lies on
  the line between the two rings and looks as large as its size says on the ticks: larger means it is nearer
  than the pads, smaller farther. Sideways the line is true; it still tells nothing certain about depth.
- The wrist cameras' cables are not fixed to the arms yet (the operator will).

Pictures of the cases: `state/analysis/<member>/snapshot-1796625810300225784-module.png` (before the missed close),
`...-module2.png` (the same moment from the other hand), `snapshot-1796627270916488563-module2.png` (the shallow
hold), `snapshot-1796628386378486613-module2.png` (the hold that kept the tube); after a week, in the archive.
