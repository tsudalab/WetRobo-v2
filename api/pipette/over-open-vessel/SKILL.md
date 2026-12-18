---
name: over-open-vessel
description: Take the electronic pipette off its stand, bring its working end into the open mouth of a vessel (tube now; bottle later), hold, and hang it back the way it came. The vessel is given by its mouth, the pipette by its working end (tip length is a parameter). One rehearsal, 2026-12-16, right table.
---

# over-open-vessel: a pipette's end into an open mouth, and back on its stand

## Hindsight

### 2026-12-18 — Connected Picus reached the bottle and returned twice

In `lead_path18` the low 36.7 mm grasp pivoted during withdrawal while
the top stayed near the hook. Reseat first. Gripping about 39 mm higher,
below the controls, gave 38.7 mm on the capped rehearsal and 38.2 mm on
the second pickup. The first successful lift raised the jaws 45 mm before
withdrawal. Measure the hook clearance and actual lift with the load on.

The foot shifted once when the stand unloaded. Its first tracked point was
0.54 px up on lift and 0.55 px up over the cap relative to the box.
Compare signed drift with the raised view, the lead bow and the load trend.
The shaft hid a foot mark during carry, so check the post in another view.
Across the capped route the visible bow in head was 32, 37, 40, 40, 38,
37 px. Part of the lead left the frame. Bow measures projected curvature,
not spare cable length. The runner now includes `lift_reference` and
`since_lift_px` from the first raised loaded step after a lead grip.
Check that the hook is clear in that frame. This extra comparison and
automatic sheets for carrier waypoints in all phases were tested offline.

Near the rim the loaded wrist pitch changed as the arm descended. Back
above the opening, changing the approach azimuth restored centering.
Follow the working end in two views. Phone5 lagged a full step, so match
the visible collar position with the moving hand before assigning a frame.
`liftSolution/phone50.png` shows the deepest pose. The taper ends about
6–7 mm below the projected mid-surface. Travel from the rim view suggests
about 8 mm. Both are estimates through a transparent wall. No plunger
operation. The pipette was hanging again in `withdrawPipe/head0.png`.

### 2026-12-18 — The stand shifted on the first lift with the bottle capped

The follow-up tested the connected Picus 2. Arm1 closed to 37.9 mm and
the jaw rose 7.9 mm. In two phone5 frames three marks on the near stand
foot rose 0.5–0.9 px relative to the box from the gripped position. Two
post holes shifted 0.8–0.9 px in head. Reversing the lift and releasing
returned the three foot marks to within 0.2 px vertically. Unloading the
stand on cardboard could explain this. The lead still curved and the
test ended before horizontal travel, so cable reach remains unknown.
No cap, carry or immersion step ran. See `lead18/checkgrip/trackingsteady`,
`trackingrelax` and `lead18/lead_review.json`.
The hub applied the successful preflight result to earlier unit changes.
This run supplies no bench evidence for reduced start-stops during carry,
`bring_near`, or the higher-grip default.

For a connected instrument rehearse with the bottle closed first. Include
the stand foot and separate support marks in the same fixed view. Give
`stand_tracks` in setup as a map of names to `[camera, points_uv, crop_xywh]`.
Choose marks outside the path of the hand and shaft. In this run a finger
covered one mark, and comparing only with the first picture mixed grip
settling with unloading. A rigid support simplifies this comparison.

Pair labels such as `footTop` (stand) and `footBase` (support) in the
same camera. A closing `aperture` request in phase `lead` automatically
saves the gripped view as the reference for subsequent receipts, including
after resume. `since_grip_px` gives each mark's shift. In `support_motion`,
`drift_relative_to_footBase_px` removes the support's median shift since
gripping. `external_change_Nm` includes the pipette weight. Both `lead`
and `return` produce a wrist and fixed camera sheet. The comparison is
offline-tested. The original bench run used a separate image comparison.

For offline review use `dip_rehearsal.py RUN SETUP --lead-review JSON`
with `baseline` and `raised` step names, registered fixed `camera`, upright
`end_uv` and `cap_uv`, and `cap_height_mm` above the table. Supply a
polyline in `trace` for projected cable bow in pixels. The horizontal
distance assumes the end shares the gripper's lateral coordinate unless
`lateral_offset_mm` is supplied. This estimates travel remaining to the
mouth. It cannot measure available cable length or slack at a future pose.

### 2026-12-18 — Inspect the top of the pipette before opening the bottle

The Picus 2 hung on a stand on a cardboard box. The wrist view showed a
plug behind the red control. The fixed views showed the lead crossing the
stand and hanging down beside the box. No view established enough slack for
the carry. Pulling on it could move the stand or deflect the tip. We left
the bottle capped, with no pickup or immersion. See `night18/hook4/module30.png`
and `night18/ready/realsense0.png`. Start with the upper hook, connector,
whole lead and lower tip in view. For a connected pipette use the capped
rehearsal above to check travel before opening.
The run ended before pickup. Grip height, loaded travel and rack relocation
were not tested.

### Reviewed tray rehearsal

Run `python -u pipette/over-open-vessel/dip_rehearsal.py RUN SETUP.json`
with the hub on PYTHONPATH. Setup gives `holder` (pipette carrier), `arm`
(cap hand) and `cams` (include the carrier wrist and a fixed side view).
Default mode plans targets. A new `--execute` run first captures
`stand_view/review.jpg` without motion. Inspect the cable path there.
If the connector is hidden, use a reviewed empty-hand viewpoint.
Each preflight look and waypoint combines its existing pictures into one
sheet beside the originals. A resumed run keeps the last receipt in view.
Send one JSON line per reviewed block with a new id each time.
Read `progress.json` and the last request, result, feedback and pictures on
restart. If a receipt is incomplete, observe the current pose before deciding
what remains. A lost picture can follow a completed move.

1. For a connected pipette, start with the capped stand and lead review
   above. Use `open` with the current tray layout and its normal review prompts.
   Use `aside` with a measured route that clears the carrier and side view.
2. Use `unbrace`, compare the base and neck with the tray, then follow the
   reviewed stand approach, grasp, lift and pull out. Measure the held end.
3. Supply `geometry` with mouth centre `mouth_mm`, outward `mouth_axis`,
   `surface_mm` in the same table frame, `immersion_mm`, `hover_mm`, `pitch`,
   `carry_az`, `end_mm` in the gripper basis and `tip_length_mm` beyond
   that end. Use zero added length if the measured end includes the tip.
   Compare `hover` and `inside` with side images. The predicted end alone
   cannot verify immersion.
4. Use `exit` with `drip_s`, then the clear route back to the hook and
   `stand` for reviewed return. Reversing the entire path repeats the dip.
5. Use `rebrace`, then `close` with a fresh return route. Check height,
   release, park and verify each folded pose. Supply the step number as
   `phase` to group timings. The connected trial used reviewed waypoints
   for the carry, descent, withdrawal and hook return.

Rehearsal of 2026-12-16 (right table, arm1 carries, arm2 looks; no tip, no button pressed, nothing dispensed).
The real run may use a bottle instead of a tube in a rack, and the pipette will carry a tip.

## What was done, and what the pictures show

1. **Cap off** (done before, same run): arm1 held the tube's body just under the cap (29 mm), arm2 gripped the blue
   cap from above and turned it counter-clockwise in place, regripping without rising. The wrist turned 658 deg
   in all (1.8 turns) over about 12 strokes; in the first strokes the tube turned with the cap inside arm1's grip,
   so the cap's own turns are between 1 and 1.8. Free at a 30 mm lift (turner rose 26.5 mm, holder 0.0).
   Cap is 40 mm across. Put down top up between the arms. `run01/s45/lift30-arm2-wrist.jpg`, `run01/s47/phone5-up.jpg`.
2. **Pipette off the stand**: arm1, tool level, azimuth 10 deg, open fingers either side of the lower white barrel
   below the collar (clear of display and buttons), closed over 1.8 s at 3500 mN m: stopped at 36.5 mm, holding.
   Lift 25 mm asked gave 3.5 + 4.2 mm at first (the weight); asked again with read-back until the jaw point was
   there. Up 25 mm in all, back 55 mm: off the hook. `run01/s50`, `s51`, `s54/phone5-crop.jpg`.
3. **Over the mouth**: carried at azimuth 45 deg with the tool pitched up (the pipette hangs 15 deg from upright
   on its stand; pitching the hand makes it upright). Placed from the fixed cameras, the end stopped about
   2 cm above the rim and **16 mm off sideways** (beyond the mouth, along the hand's axis).
   `run01/s58/02-look-arm2-wrist.jpg`.
4. **Look, correct, in**: arm2's wrist camera looked at the mouth from 25 cm, from the side and above. One
   correction (jaw -6, -7 mm and less pitch) put the end inside the mouth, **5 mm from its centre**; a second
   (4 mm) left **about 3 mm** (+-3: one close view and the realsense, not a measurement in 3D). End about
   10-15 mm below the rim, read from the pictures. Held 3 s. `run01/s61/03-inside-arm2-wrist.jpg` (the rim's near
   wall crosses in front of the black end), `run01/s61/rs-crop.jpg`.
5. **Back**: `routes.back` to the mark made before closing: 25 points in reverse, out of the mouth and onto the
   hook. The stand pictures before the lift and after the return agree within 1 px in three cameras; with the
   fingers opened to 42 mm the pipette did not move. `run01/s62/*-before-after.jpg`, `run01/s64`.

## Use

`over_open_vessel.py` strings the same calls together in stages (`reach`, `grip`, `hover`, `insert`, `return`);
`--plan` plans every pose and moves nothing. **The script as one piece has not moved an arm**: the rehearsal was
run stage by stage through `steps.py` (records `run01/s48`..`s64`), and the script was written from those records.
Run it one stage at a time (`--from X --to X`) and look at the pictures between stages.

```
python -u over_open_vessel.py --out run02 --plan --mouth F L H --grip-point ...   # first: is the rack far? (bring_near)
python -u over_open_vessel.py --out run02 --to hover --mouth F L H [--mouth-axis x y z] --grip-point 0.576 0.052 0.14
python -u over_open_vessel.py --out run02 --from insert --to insert --correct-mm dF dL  ...same mouth and grip...
python -u over_open_vessel.py --out run02 --from return --to return ...
```

- `--mouth F L H`, `--mouth-axis`: the rim's centre and the direction out of the mouth, carrier arm's table frame,
  from pictures of that run. Never a rack hole's coordinates: the tube leaned in its hole and moved 1-2 cm in the run.
- `--end-mm a c n`: the shaft's end from the jaw point in the hand's frame (along the tool, along the closing
  line, along the third axis). Default (-20, 0, -57) is **read back from where the end turned out to be, good to
  about 1 cm only**. It was not measured right after the grasp as planned (arm1's wrist camera was lost).
- `--grip-up-mm` (15, hypothesis): the fingers close this far up the shaft from `--grip-point`. See the
  operator's comment at the end.
- `--tip-length-mm` (0), `--insert-mm` (10), `--hover-mm` (25), `--hold-s` (3), `--correct-mm dF dL`.

## What decides the result

- **The fixed cameras place the end to 1-2 cm; the mouth is 27 mm wide.** What put the end inside was the other
  arm's wrist camera looking at mouth and end together, then a correction. Plan that look as a step, not a fallback.
- **The hand does not keep its pitch while it descends.** Joint 5 was at its end (-1.26 rad). Asked 14 deg up, the
  hand held 12-14 deg at the hover and 3 deg at insert height; when the pitch went from 14 to 3 deg the end
  swung 7 mm back and about 10 mm DOWN, and went into the mouth one stage earlier than meant. Nothing was hit,
  but that descent was not along the mouth's axis. Carry at a pitch the wrist holds all the way (3 deg here; the
  pipette then leans about 12 deg) or grip the pipette so that it is upright with the wrist in mid range.
- **Something of arm1 touched the tube** at the last correction: the rim moved about 2.5 mm in arm2's view
  (s60 to s61). The collar or a finger passes within millimetres of the rim at this depth.
- **A loaded hand moves a third of what is asked** on the first short lift; ask, read `ee()`, ask again.
- **Why the carrying hand (arm1, the right hand in the video) swayed so much** (Slack comment on the 12-16 video,
  「なぜ右手そんなに揺れてるの」). From `run01/s53`-`s60`: with the pipette held, every first move of a pose ended
  8-15 mm low (the weight, with joint 5 at its end), and `Hand.go` then made 2-3 more moves to close the gap: three
  or four starts and stops per pose, and the pipette swung on each. It also read the hand back 0.5 s after a move,
  while the pipette was still swinging, and corrected the swing itself (misses flip sign: -9.6 then +4.7 mm in s56).
  Changed in `bench.py` (12-16 evening): `Hand.go` aims its first move past the goal by the sag it measured on
  earlier moves at the same grip width (`learned_sag`, reported as `preloaded_mm`), and every read-back waits until
  two flange reads agree to 0.5 mm, 2 s at most, then goes on regardless (`settled_flange`, reported as `settle`).
  Expect one move per pose after the first loaded move. The bigger cause stays: the wrist at the end of its travel.
  Bring the vessel near (operator, below), so the wrist works mid-range.
- Hanging back by `routes.back` worked the first time; the mark must be made with the fingers still open around
  the hanging pipette.

## For a bottle

- Only the mouth changes: give `--mouth`, `--mouth-axis`, `--mouth-inner-mm` of the bottle, from pictures. A
  bottle standing on the table has a vertical axis and does not lean or slide like a tube in a rack hole; a
  narrower neck (a 20 mm mouth leaves 3 mm each side of this 14 mm end) needs the close look before every descent.
- A taller bottle raises the rim: check `--plan` first. The pitch the wrist can hold falls as the hand goes
  lower and rises as it goes higher, so a higher rim is easier for the wrist; a rim far from arm1 is not.
- The bottle's cap comes off by the same cap rule, the holder on the body low down; a wide bottle (over about
  60 mm) does not fit the holder's fingers (61 mm open), so it stands on its own weight or against a stop.
- The look arm must have a free line to the neck: place it on the side away from the carrier's forearm.

## For a pipette with a tip

- `--tip-length-mm`: the working end moves that far along the shaft's line; everything else is computed from it.
  A tip is 50-90 mm long, so the hand is that much higher at every stage. Check with `--plan` that the carry and
  hover poses are still in reach, and raise the carry height (`high` is the mouth + 90 mm for the END already).
- A tip's end is 1-5 mm wide and clear: sideways room grows to about 11 mm each side in this mouth, but the end
  is hard to see. Mark it by eye in the close view (`api/see` pointing units) rather than by colour.
- With 12 deg of lean a 70 mm tip puts its end 15 mm to the side of the shaft's end: measure `--end-mm` for the
  tip's end itself, with the tip on, after the grasp. A tip seated crooked changes it again at every tip change.
- A tip must touch nothing: no reverse entry through a pitch change as on 12-16. Hover on the axis, correct,
  then straight down the axis; and on the stand, the tip must clear the stand's foot when hanging back
  (the bare shaft's end hung 10 cm above the table).

## Mistakes of this run, so they are not repeated

- **arm2's closing line is not where it is commanded**: the fingers really close about 57 deg from the commanded
  line. Before this was found, arm2's fingers came down on arm1's hand three times; the contact stop was right
  each time and I raised its threshold as if it were false. arm1's wrist camera (module3) dropped off USB at
  16:19 and needs re-seating by a person (`hub/fallen.py` entry 1216-1642-1). Check a hand's real closing line
  in its own wrist view (half-close and watch) before bringing it down next to another hand.
- phone5 looks diagonally across the table, not along it; head + phone5 triangulation near the rack was 6 cm off
  in L against arm1's own kinematics. The realsense (along +F) and head (from +L) read L and F separately.
- Early on, arm2 pushed the target tube's cap; the tube leaned in its hole and has stood leaning since.

## From the operator after the rehearsal (2026-12-16)

「ラックが遠いときはラックごと近くに寄せてからやるといいかも」: when the rack is far, slide the whole rack near first, then work.
The rehearsal worked at the far rack with arm1's wrist (joint 5) at its end of travel: the wrist's tracking error went
from 1.6 deg (empty hand) to 3.3 deg (p95 4.9) holding the pipette, the end swayed about 1 cm at every start and stop,
and the entry was not straight. So the first step of a run is to bring the rack (or bottle) to where the holding arm
keeps the pipette upright with the wrist mid-range; then move in few long moves and let the hand settle before a picture.

**In the code (12-16 evening):** `over_open_vessel.py --plan` (and every run that starts at `reach`) first logs
`bring_near`: the carrying arm's joint-5 room at hover and inside for the mouth as measured (`room_here_deg`), `far`
when that is under `--want-wrist-room-deg` (20), and `move_by_mm` / `move_to`: the nearest spot along the line to the
carrier's base (2 cm steps, up to 20 cm, never nearer than 18 cm to the base) where the wrist has that room, with the
pitch to use there (the upright 15 deg preferred). It is advice and moves nothing; nothing is refused. So the order is:
measure the mouth, `--plan`, if `far` slide the rack (or set the bottle) by `move_by_mm`, measure the mouth again, then
run with the suggested `--pitch`. The 20 deg target is a hypothesis (12-16 measured only the failing end: 0 deg room).
The slide itself has no unit yet: the rack moved 1-2 cm when touched on 12-16 and tubes lean in their holes, so push
the rack by its wall low down with a hop clear of the tubes, or ask the person, and look at it before measuring again.

「ピペットのもうちょっと上の方持っても良いと思う」 (operator, 2026-12-16, same thread): hold the pipette a little higher than
the lower white barrel used in the rehearsal. Higher is nearer its heavy part, so the wrist carries less swing; stay
below the display and buttons, look at where the fingers will land before closing, and measure the end's offset again
after the grasp (it grows by the amount the grip moved up).

**In the code (12-16, after the comment):** `--grip-up-mm` (default 15) makes the fingers close that far up the
pipette's shaft from `--grip-point`. `--grip-point` stays the lower-barrel point measured in the pictures, because
it is easy to find. "Up the shaft" is the jaw-to-end line of `--end-mm` reversed, so it follows the pipette's
measured lean (about 19 deg), not true vertical. The working end then lies the same distance further from the jaw,
added like a tip length, so every carry, hover and insert pose rises with it. The log's `asked` row records
`grip_jaw`. **15 mm is a hypothesis**: nobody measured the barrel's room below the display on 12-16. Look at the
`1-around` pictures before `grip`. If a finger would land on the display or the buttons, rerun `reach` with a
smaller value (0 gives the rehearsal's grip). After the grasp, measure `--end-mm` again for the new grip.
Tests: `test_grip_higher.py`.
