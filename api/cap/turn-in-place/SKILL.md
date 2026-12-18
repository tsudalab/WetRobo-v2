---
name: turn-in-place
description: Open or close a screw cap stroke by stroke without moving the hand away - turn a little in place, lift while gripping to see if it is off, look while it is up, back down to where it was, open, turn the wrist back in place, grip again - with pictures from both wrist cameras every stroke, and a look that says which view it is short of when a wrist camera is not sending; the operator's way for every cap task (2026-12-11).
---

# turn-in-place — the lab's way to open and close a cap

The operator, 2026-12-11 (hub knowledge 432 for opening, 428 for closing), after a flask's cap was lifted after one
59 deg turn and stayed on:

- **Open:** 「その場で少し回す→掴んだまま上げる→上がらなかったら元の位置に戻る→開いて戻す→つかみなおす」, and
  「カメラの確認はもちろんいつもする」. Here the hand goes back to where it was after **every** lift, the one that
  came up as well: see "Every lift ends on the table" below.
- **Close:** 「持ち上げずにその場で回す」; when it seems tight, lift once by the cap: closed if the body comes up with it.
- Between strokes the hand does not rise or move away (「いちいち上に上げてるのだとしたらそれやめて」).

## Use

The container stands upright; the holder holds its body from the side, low (its lower part, not just under the
neck: operator 2026-12-11, knowledge 433); the turner holds the cap from straight
above (`cap/grip-cap-from-above`: `grip_cap.grip_camera_height(turner, cap_point_m, cap_diameter_mm)`).

```python
import sys; sys.path.insert(0, "<hub>/api/cap/turn-in-place")       # or your workspace's cap/turn-in-place
import turn_in_place as tip
got = tip.open_in_place(turner, holder, cap_diameter_mm=34, camera="side", cameras=["front", "side"],
                        out="state/analysis/caps/<run>")
got["opened"], got["strokes"][-1]["lift"], got["turned_deg"]        # look at the s<n>-lifted pictures in out
got = tip.close_in_place(turner, holder, cap_diameter_mm=34, camera="side", out=...)
got["closed"], got["check"]["pictures"]                              # the c99-lifted pictures decide
```

One stroke by hand: `tip.turn(turner, -60, camera)` (negative opens: counter-clockwise seen from above),
`tip.lift_check(turner, 12.0, camera, look_up=...)` (looks while it is up, then back down to where the hand was,
came up or not), `tip.regrip(turner, turned_deg, cap_diameter_mm, camera)`.

## Every lift ends on the table

A lift that came up is lowered again straight away, before anything else is decided — because what rose is as
often the whole container hanging from its cap as a freed cap. In the first flask test (2026-12-11) every lift
raised the flask itself; the run had to lift 25 mm further to be sure, **set the flask down by hand**, and only
then aim the holder again. `lift_check` now does that set-down itself (`back_down_residual_mm` in every
`lift`/`hold_check`/close `check`), so nothing hangs from a cap while pictures are read, and a run that is cut
short leaves the container standing where it stood.

What tells a freed cap from a container that came up with it is then the **pictures taken while it was up**
(`s<n>-lifted`, both wrist cameras and the fixed ones), not the hand's height and not the torque: on 12-11 the
flask rose with no load change at all. So `opened` from this unit means "the hand rose": read the `s<n>-lifted`
pictures before taking a cap away.

## A look says what it is short of

Every look names every camera it was asked for: a view that did not come is `"none: <why>"` in the pictures, not a
key quietly left out (`missing_views(pictures)` lists them; each `lift`/`hold_check`/close `check` carries its own
`views_missing`). Before the first move, `open_in_place` and `close_in_place` read which wrist cameras are sending
at all (`wrist_views`, from the age of each camera's last frame — they arrive about every 6 s here) and write
`wrist_cameras_silent` and `views_note` into `result.json` straight away, so a camera that is off the wrist is known
in the first seconds of a run and can be put back before the strokes.

What follows from that: when something comes up in the hold check and the **holder's own wrist view is missing**,
`hold_check["held"]` is `None`, not `False`, and `why` says which camera is gone. A holder with no hold and a holder
whose body slides up through its pads lift exactly alike; only that view tells them apart, so the run says it cannot
tell instead of writing off the hold. Nothing is refused and nothing new is stopped: the loop ends where it ended
before, with a note that reads as "unknown", and the fixed cameras' pictures of the same lift are there to read.

## What to look at

- **Did the cap turn against the body?** Not the wrist's angle: fingers slip. The pictures of each stroke (both wrist
  cameras, the pads' line drawn on them, and the fixed cameras) are saved at the start and at each stroke's lift. A
  ribbed cap looks the same turned, so nothing here scores it from pictures yet; the holder's wrist camera, close to
  the neck, is the one to look at.
- **Is the holder's wrist camera still on the wrist?** It is the one view of the pads on the body, and on 12-11 it
  came off mid-run. Give `cameras=` every fixed camera that sees both hands: when a wrist camera goes, they are all
  that is left.
- **Did it come up?** `lift.rose_mm` near `lift_mm`: the hand rose. Near zero: still on its thread. Either way the
  hand is back where it was (`back_down_residual_mm`), so the next look is at pictures, not at a hanging flask. If
  the holder's grip is weak, the whole container comes up with the cap and rose_mm says the same thing: the
  `s<n>-lifted` pictures tell a cap that came off from a flask that came out of the holder.
- The wrist microphones are recorded while an arm is leased (hub/recorder.py); each stroke's `began_s`/`ended_s` lines
  the sound up with it.

## What is known

Tested by Claude itself on 2026-12-11 (operator: 「自分でテストして」):

- **In the air, nothing held** (scratchpad caps/air_strokes.py): arm2 with the smooth turn (`roll_tool_continuous`)
  took **37 s a stroke**; the wrist came back within 0.1 deg and the hand within 0.4-1.2 mm; a 6 mm lift rose 5.9 mm,
  a 12 mm lift 12.0 mm. arm3 with the step-by-step roll took **145 s a stroke**, two of three turns ran out of time
  short of 60 deg (turning back the full 60 then left the wrist 4.7 deg off: `turn` now keeps the angle reached), and
  a **4 mm lift did not happen at all** (arm3 does not make moves under ~10 mm): `LIFT_MM` is 12.
- **On the right table's standing culture flask** (arm2 the turner, arm1 the holder): arm2's grip from above
  (`grip_cap.grip_camera_height`) closed at 28.5 mm on the pink cap, pads well round it (wrist picture). arm1's side
  grip, low on the body (3.5 cm above the table, hand 20 deg down, closing line level; planned with
  `move_path(tool_rotations=...)`), plans exactly where a level hand does not reach. But **no lift of the run's was
  read as a hold**: every lift raised the whole flask by its cap (10-36 mm, no load change), first read as an opened
  cap — the late grip that the video shows holding (24:58, the next point) was read the same way, blind. A
  12 cm carry by the cap moved the flask with it, so the cap was still on. arm1 had lost its finger pads (one piece
  fell at 12:56, another during this test; arm2's wrist picture shows both of its own), and at 39-46 cm from arm1
  the cameras placed the flask a few cm off in arm1's frame (`toward_by_eye` could not place a sideways hand's
  fingertips: rays 28 mm apart). From this: `open_in_place` squeezes both arms at 4000 and **checks the hold first**
  (`hold_check`: a cap that comes up before any turn stops the loop); every lift **looks while it is up and then
  sets what it raised back down** (in the test the flask was left hanging from its cap, and the run had to lift it
  25 mm further and then set it down itself before arm1 could be aimed again — the video's chapters 7 and 8);
  `let_go` backs a hand away by position alone when keeping its pointing is out of reach (arm2 over the flask had
  joint 5 at its limit).
- **arm1's wrist camera came off during that same test** (a person watching the video, 2026-12-11:
  「24:58で持ててたみたい。wristカメラ取れちゃったから分からなかったんだね」). At 24:58 the holder *was* holding the
  body; the one picture that would have shown it was gone, every later look was a view short without saying so, and
  the lift was read as "the holder does not hold the body". Hence "A look says what it is short of" above: a missing
  view is named, a silent wrist camera is in `result.json` before the first move, and a hold check that cannot see
  says `held = None`. The arm kept losing parts that day — one finger pad at 12:56, another and the camera during
  the test — so **look at `wrist_views` in the first seconds of a run**, not at its end.
- The cap was turned about 117 deg in all on 12-11 (Codex 59, this test 58) and is still on; the flask stands between
  the arms, 12 cm nearer arm1 than before.
- Not yet: a cap opened with this unit. Next: arm1's pads back on (or the holder = an arm with pads), the holder
  aimed so its pads meet the body (look in a fixed camera), then the strokes.
- Replaces, for opening and closing, the loop of `supported-turn-cycle` / `supported-cap-loop`, which raise the empty
  gripper between strokes.
