---
name: grip-cap-from-above
description: Grip a tube's or bottle's cap from straight above as one fixed, measured step - touch the cap's top with closed fingertips, open, come down around the cap to a depth counted from that touch, close, and report where the jaws stopped - with a drill that repeats it and counts. Written 2026-12-05; not yet run on the bench.
---

# grip-cap-from-above — one fixed step, scored by what it measured

## Land the fingertips first: `grip_landed` (2026-12-12)

```python
got = grip_cap.grip_landed(arm, aim_m, 11, depth_m=0.025)   # aim_m: where the fingertips go (tip-in-cameras aim_m)
got["holding_something"], got["closed_mm"], got["landed"]     # landed: each move_to's miss of the hover, arm's numbers
```

It puts the closed fingertips `hover_m` (25 mm) over the point with `move_to`, which corrects where the hand
ends up, then opens and goes straight down, and closes. `grip_camera_height` gets to its hover and down with
`move_path`, which does not correct.

That landing is also on its own, for anything else that has to arrive over a small thing:

```python
rows = grip_cap.land_over(arm, tip_point_m, tries=2)   # the FINGERTIPS on that point, the hand's axis kept
rows[-1]["across_mm"]                                   # how far they missed it sideways, by the arm's numbers
```

On 2026-12-12 at 08:17 a run carried a held microtube to its new hole with `move_path` alone, let it down past the
rack's near edge - over the table, a hole's width out - and opened the jaws there. What it had to go on was the
depth it reached and whether anything stopped the hand, and neither tells a hole from empty air: of the ten
descents the local runs made on that rack, the one that did end 3.1 mm from its hole and the one that dropped the
tube on the table both read "stopped by nothing" about 1.5 mm below the height the tube was taken from. A descent
that stalls stops too. The place to be sure is before the descent, with a landing that corrects itself.

On arm3 at the green rack (a 1.5 mL microtube standing in a hole, its lid open):
- `grip_camera_height`'s approach stopped on the tube's top in 4 of 5 approaches of a Gemma run and in 4 of 4 of
  mine (23-27 mm above its goal), with the hand as it was and turned 90 degrees (`roll_tool_by`, about 95 s).
- Open jaws sent its way to 8 mm over the tube's top had landed 4.9 mm aside. Open to 24 mm, the jaws leave the
  tube's 12 mm rim and its lid only about 6 mm a side. Opened to 44 mm instead, they closed on the lid.
- Landed by `move_to` first (2.6-3.0 mm by the arm's numbers), sent straight down (0.2 mm drift sideways), the jaws
  closed on the tube's rim at 10.1 mm.

What depends on this bench: the 25 mm hover suits a tube top 15 mm over the rack's deck; `move_to` lands no
closer than about 2.5 mm on arm3 that far out (joint deadband).

## Reviewed rack-tube recovery, 2026-12-08

On arm4 the touch-first attempt tilted a loose 50 mL tube in its rack while
`touch-height` reported `touched=false` after 32.22 mm. A missing touch did not
mean absence of tube contact. After empty upward retreat, fresh front/side SAM3
localization found the displaced cap with 1.0 mm ray gap. Do not repeat that
touch against the old target.

`grip_camera_height(arm, cap_point_m, cap_diameter_mm, review=callback)` is an
alternative open approach using the fresh stereo centroid and current measured
orientation. It calls public `move_path(preserve_rotation=True)` for hover and
descent; the callback reviews `open_hover` and `before_close`. `close_reviewed`
allows continuation when a pre-command failure left the reviewed pose unchanged.
The original `grip` also accepts a callback at hover and before close.

The recovery visibly gripped the cap at 39.4 mm with `holding_something=true`,
lifted 28.026 mm for a requested 30 mm, held at least 2 s, returned and released
the tube into its original rack hole. **39.4 mm is outside this trial's nominal
30–36 mm benchmark band**; the physical lift is not a claim of passing that band.
The target was slightly tilted within its hole. No tube fell out.

`hold_return.py` composes localization, grip, lift/return, release and parking
as resumable phases. Supply `--arm`, `--cameras`, `--run`, and the rough
`--near-table FORWARD LEFT HEIGHT` for `measure`; only measured target positions
are commanded. `--camera-height` selects the recovery in the `grip` phase.
`--external-capture` receives a reviewed public MCP snapshot report path on stdin
when local publishing is read-only; `continue` acknowledges each image review.
These are agent reviews, not requests for an operator at the bench.

Fast start in a new place: verify runtime calibration, measure the cap, inspect
the approach, close and inspect the measured width, run `finish`, inspect return
support, then `park`. Wrist-camera selection is read from the registry. This run
used the existing arm4 wrist overlay and the two cameras calibrated for arm4;
touch and camera-height methods remain bench-dependent and supervised.

Timed `Arm.grip(..., duration_s=1)` failed before dispatch on arm4's missing
normal-load variation profile. Ordinary public `Arm.grip(0)` worked; no guard or
profile was modified. Twelve offline tests cover existing cap behavior and the
new camera-height review/dispatch ordering. Evidence is under
`hold_left_20261208_codex/`, especially `retry02/lift.json` and image receipts.

Every cap attempt so far ended at or before this step: pinched at the cap's edge (2026-12-01, the height
taken from a camera), fingers opened fully hitting the rack (12-02), no reachable pose (12-05). This is
the step alone, without an agent deciding anything inside it.

```python
import sys; sys.path.insert(0, "<hub>/api/cap/grip-cap-from-above")
import grip_cap
result = grip_cap.grip(arm, cap_top_m, cap_diameter_mm=35)     # cap_top_m: robot frame, from two cameras
result["ok"], result.get("why"), result["closed_mm"], result["fingertips_below_top_mm"], result["reach"]
grip_cap.release(arm)                                            # open, back up: the scene as before
grip_cap.practise(arm, cap_top_m, 35, n=10)                      # the drill (tasks/drill)
```

What it does, in order:
1. asks `move/top-down-reach` whether the fingertips reach this point from above and keeps the answer in
   `reach` (nothing is refused; if the planner then finds no way, the answer says how far to move the tube);
2. closes the fingers and lowers them onto the cap's top (`contact/touch-height`): the height from here on is
   the touched one, `cap_top_off_camera_mm` says how far the cameras were off;
3. backs up 2 cm, opens the jaws 14 mm wider than the cap, and comes down around it to `depth_m` (12 mm)
   below the touched top, watched: a fingertip landing on the cap (the sideways aim off) ends the descent
   and is reported as `blocked`;
4. closes and reads where the jaws stopped: within 5 mm of the cap's diameter is `ok`.

`wrist_picture(arm, tag)` gives that arm's own wrist view, or None. None has two reasons worth telling apart, and
`wrist_camera(arm)` / `wrist_frame_age_s(arm)` tell them: the arm has no wrist camera, or its camera has sent
nothing for a long while (frames arrive about every 6 s here). A camera knocked off the wrist keeps its registry
entry and goes on being asked for pictures — on 2026-12-11 arm1's came off mid-run, the looks that decide were a
view short without saying so, and a flask that was held read as not held. **A fresh frame does not mean the camera
is still on the wrist:** on 2026-12-12 at 16:55, a day and a half after arm1's came off, its last frame was 16 s
old and showed an even white surface, the table it lies on. Age tells a camera that stopped sending from one that
is sending; only the picture tells a camera that is looking at anything from one that is not.

The wrist's roll is left as it is; turn it first if the jaws must close in a particular direction (clear
of a rack's rim, of a neighbouring tube). `effort_mNm` sets the squeeze. The cap's sideways place still
comes from the cameras: mark the cap's centre in two views (`see/capture_and_triangulate_reviewed_point`).

Not yet run on the bench: on the day it was written no capped tube stood inside any arm's top-down ring.
`test_grip_cap.py` runs it on a simulated cap. Its first drill decides its numbers (depth, opening margin,
size tolerance).
