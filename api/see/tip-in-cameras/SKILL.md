---
name: tip-in-cameras
description: Where a thing is from two fixed cameras (SAM 3, or a local model's eye in one call - point_by_eye, find_point), and where the same cameras see an arm's closed fingertips, found by itself (no marking), so that a point taken from the cameras can be reached - move until the same cameras see the fingertips over it. Use before touching or closing on anything whose place came from cameras. Nothing moves.
---

# tip-in-cameras — make a camera point reachable: look where the same cameras see the fingers

A point from two cameras (a cap's centre, a tube's body), sent to the arm, lands **1.5 to 4 cm beside the
thing** on this bench. Every time it was tried:

| when | what happened |
|---|---|
| 2026-12-06, right table (agent) | finger gap 36.6 mm beside the cap; closed on nothing. Then the closed fingertip and the cap were marked in the same two pictures (21 mm apart sideways), the arm moved by that, and the cap was held at 38.9 mm |
| 2026-12-06, a cap on the table (agent) | closed on nothing; the same correction, [-22.8, +31.0, -29.7] mm; held at 37.9 mm |
| 2026-12-07, left table (agent) | modelled tip 20.6 mm from the tip the cameras saw; closed on nothing |
| 2026-12-07, right table (local model, cap-grip unit) | the cap's point a cap radius off; the closed fingertips pressed on the rim, the free-standing tube fell |

Each camera's transform is good to a few millimetres where it was fitted and worse elsewhere, and two
arms' frames disagree by 2.5 cm. **The cameras' error is the same for the fingers and for the thing when
both are in the same pictures, so it cancels in the difference.** That is what worked each time, done by
hand; this unit does it with nobody marking anything.

```python
import sys; sys.path.insert(0, "<hub>/api/see/tip-in-cameras")
import tip_in_cameras as tic

cap = tic.point_of("arm2", "blue cap", near_m=rough_place, cameras=["head", "phone5"])   # SAM 3 in both pictures
cap["ok"], cap["point_m"], cap["ray_gap_mm"]    # the mask nearest to rough_place in each camera; rays meet in it

cap = tic.point_by_eye("arm2", "the blue screw cap of the 50 mL tube lying on the table")   # no SAM: a model's eye
cap["ok"], cap["point_m"], cap["picture"]       # both cameras upright, same words, a closer second look, in one call
cap = tic.find_point("arm2", "the blue screw cap of the 50 mL tube", near_m=rough_place, sam_words="blue cap")
cap["by"]                                       # "sam" when SAM 3 found it near rough_place, else "eye"

arm.park()                                      # the hand folded at the base: in no camera in front of the arm
before = tic.scene(["head", "phone5"], arm=arm) # the place without the hand in it (remembers where the hand was)
# ... close the gripper, go to the hover above the camera point ...
step = tic.toward(arm, before, point_m)         # point_m: from the SAME cameras, arm's frame
step["ok"], step["sideways_mm"], step["ray_gap_mm"], step["off_mm"]
arm.move_to(arm.ee() + step["step_m"], tool_axis=arm.tool_axis(), solver="position_axis")
tic.toward(arm, before, point_m)["sideways_mm"] # look again: 2 mm or less is there

step = tic.toward_by_eye(arm, point_m, cameras=["front", "side"])   # the same step, the fingertips found by eye:
                                                # no `before` needed; works where the change finder takes a cable
seen = tic.tip_seen(arm, before)                # only the measurement: seen_m, off_m = seen - kinematics
tic.draw(seen, tic.scene(list(before)), "check.jpg")   # crops with kinematics (yellow cross) and found (red ring)
```

How the fingers' end is found (as `hub/calibrate_tip.py` finds it): the hand is the only thing that moved
between the two pictures and its fingers are black, so near where kinematics puts the end, what became
dark is the hand; the far end of it along the gripper's direction is the fingers' end. Two cameras' rays
give a point in the arm's frame.

**Take `before` with the arm folded.** At the working pose the hand covers, in phone5, the place in front of
the arm; against such a picture the fingers' end was found up to 17 cm away (2026-12-07). With the hand
folded, six known sideways moves over a rack tube were followed within 1.2-3.7 mm. `scene(..., arm=arm)`
remembers where the hand was, and a camera whose `before` has the hand over the place looked at is not
used (`not_seen` says so).

**Let SAM 3 find the thing, not a person's or an agent's eye.** The same evening a cap's centre picked by
hand in head was on the rack's end beside the cap: the two rays still met within 2.4 mm, and the fingers
were brought, precisely, 54 mm from the cap. `point_of()` takes the cap's mask in each picture; SAM 3 serves
beside the local model on the cluster (registered with the hub, `textseg.live()`).

Two look-alikes side by side (2026-12-08: a 50 mL and a 15 mL tube's blue caps in one rack): from a rough
place between them each picture's nearest mask was a different cap, the rays passed 10 mm apart and the run
picked points by eye for twenty minutes. `point_of()` now pairs the pictures' masks near the place by where
their rays meet (1 mm of gap weighs as 10 mm farther from the place given) and says `paired` when that was
not each picture's nearest. Where two look-alikes lie on a line the two cameras see alike, a wrong pair can
meet too (in the test bench, two caps 5 cm apart along y: 0.8 mm): check the size of the masks
(`cameras.<name>.mask_px`) when it says `paired`.

What it does not do, and says instead (`ok` False, `why`):
- found in fewer than two cameras (hidden behind the arm or the thing; or the hand was already there in the
  `before` pictures - take `before` with the hand elsewhere);
- the two rays pass more than 8 mm apart (they did not find the same thing: another arm, a cable);
- the gripper points along a camera's view (its end cannot be told from its body in that picture).
Then the hover is as kinematics put it: say so in the report, and look at the wrist camera before closing.

Height is left alone: `step_m` has no component along the arm's vertical. A touch measures height better
than cameras do (`contact/touch-height`).

`cap/grip-cap-from-above` calls this at its hover (its result's `aim`).

Measured, 2026-12-07, arm2 with head and phone5:
- on the recorded pictures of the run that toppled the tube: at the hover the cameras saw the fingertips
  16.3 mm sideways of the cap's point (rays 3.7 mm apart) - the cap radius the wrist picture showed;
- live, at the same hover with nothing under it: seen 19.8 mm from kinematics ([-17.0, +9.9, -1.9] mm, rays
  3.8 mm apart), 17.7 mm sideways of the point; after one corrective step 2.7 mm, after a second 2.8 mm.
  Two to three millimetres is what the finding itself is good for here: stop there (the cap-grip step does).
`test_tip_in_cameras.py` runs it on two synthetic cameras.

**Ask on the upright picture, then once more up close.** Measured 2026-12-09 on the 14 calibration pictures of
arm2's closed fingertips, Qwen3.8-27B with no thinking, scored against the modelled end of the fingers (flange +
0.1358 m along the tool) reprojected through the fitted transforms:

| what it was shown | median px out | within 5 px | seconds |
|---|---|---|---|
| the camera's own picture (head lies on its side) | 20.7 | 2 of 14 | 0.6 |
| the same picture upright | 4.2 | 9 of 14 | 0.7 |
| upright, then again on a 320 px square around its own answer, blown up to 768 | **2.2** | **12 of 14** | +0.6 |

Sideways is what cost the most: in head's own picture the table's down is the picture's left, and the model kept
answering the lowest thing *in the picture* - 67 to 89 px away, every pose. Upright, head is as good as phone5.
(The earlier "local models cannot point at fingertips" measurement was made on sideways pictures; the caps test,
which used upright pictures, always looked fine. Thinking does not help either way: 5.9 px, 4x slower.)
The second look is `look(camera=..., upright=true, around=[x, y])` and `point_from_picks(..., cuts={camera: cut})`
- the model picks on the cut-out, the arithmetic back is `from_cut`. Do not cut tighter: a 160 px square took the
median back to 8.2 px, the thing having lost what is around it. One closer look per camera is the whole of it: a
run given the first wording cut 80, then 60, then 40 px and spent all twelve steps looking, so the tool and the
agent's card now say to stop and do the arithmetic (2026-12-09).

**By eye in one call: `point_by_eye(arm, thing)`** (and the hub tool `point_by_eye`). It does the above for
every camera calibrated for the arm, at once: the picture upright, "the centre of <thing>" in the same words in
each, the 320 px square around that answer blown up and asked again, the picks back to the whole picture and into
rays by arithmetic. The model is the run's own (`localagent.settings()`) or a site.json `local_models` entry
(`model=`), asked without thinking. `also=` a second entry served elsewhere asks it too and gives
`second_opinion.apart_mm`: two models within the jaws' 5 mm of each other is a check that `ray_gap_mm` cannot give.
`picture` is each camera's cut-out with the first pick (yellow cross) and the second (red ring): look at it.

On the bench, 2026-12-09 22:36-22:40, nothing moving, the lying 50 mL tube's cap, Qwen3.8 on the RTX PRO 6000:
**1.8, 1.3 and 1.5 mm** from SAM 3's point in three calls (one look alone 6.1, 8.2, 9.6 mm), 1.5 s a call once the
server was warm (7 s the first). The same steps taken one tool call at a time by agent runs the same evening came
out 5.2-10.9 mm (rows below): they named a different part in each camera, took third and fourth looks, or sent picks
in the cut-out's pixels. Done in one call none of that can happen.

`find_point(arm, thing, near_m, sam_words=...)` takes SAM 3's point where SAM is served and finds the thing near
the rough place in two cameras, and the eye's otherwise; `by` says which and `sam` why SAM was not used. SAM's is the
point the bench's grips were made on.

**A long thing SAM 3 cannot see: `ends_by_eye(arm, [end_a, end_b], height_m=)`.** `point_by_eye` once per end, on
the same pictures; the middle is the two ends' midpoint (put at `height_m` above the table when given), and the
result has `marks()`' shape (`point_m`, `ends_m`, `length_m`, `radius_m`, and `mark` ready for a body grasp).
2026-12-10, left table, nothing moving: SAM 3 found no clear 50 mL tube by any words, only its cap; Qwen3.8's
eye put the cap 1 mm from SAM's and the far end 98-105 mm from it in three calls (the middle within 4 mm of
itself, 2.3-4.3 s a call). Asked for "the middle" directly it was 15 mm off in the camera that sees the tube
end-on - hence the midpoint. An end's point is where the eye sees it: the top of a round end, 2-3 cm up.
The bench task `hold_lying_tube_body_eye` grips the body this way: Qwen3.8 3 of 3 on the left table, 2026-12-10
01:31-02:03 (the jaws stopped at 32 mm on the body, rose 28-29 mm; 6.5-10.5 min a run). Each put-back left the tube
a little nearer the arm's base, so measure it afresh every run.

**Ends that look alike, or a thing one camera barely sees: one camera and the table plane.** `cameras=[name]` with
`height_m` meets each end's two looks with the plane that high above the table (`point_on_table`). 2026-12-10, the
right table's uncapped clear tube: head showed it as a faint smear (its pick of the tip landed on a flask), and in
phone5 "the open end" and "the closed tip" both went to the same end (lengths 34-119 mm). Named by the picture's
sides instead - "the left-hand end, as this picture shows it, of ..." and "the right-hand end ..." - three calls
gave 114-118 mm (an uncapped 50 mL tube is about 115 mm) and the middle within 6 mm. Left and right belong to one
picture, so name ends that way only with one camera: with two, each camera's "left" is its own.
`benchmark/run.py run ... --place hold_lying_tube_body_eye.right.json` runs the body grasp this way on the right table.

**One of many look-alikes: `point_on_plane_by_eye(arm, thing, camera, height_m)`.** The same one-camera way for a
single point, answered as `point_by_eye` is, with `table_m` and `grazing_deg`.
- When to use it: an empty hole among identical holes.
- Why not two cameras: two cameras each picked a hole, but rarely the same one. 2026-12-10, Gemma-4 31B, the yellow
  microtube rack: the pair agreed in 3 of 96 calls, the rays 15-50 mm apart (one or two holes); a lone microtube in
  the same runs agreed in 91 of 96. In the side camera alone, the same hole three times came out within 2 mm twice,
  and one hole over once.
- `height_m` comes from something both cameras do tell apart, measured once. That measurement is still not settled:
  that day's corner of the rack came out 4 mm below the table, not on its top face.
- Use the camera that sees the thing steepest (`grazing_deg` well above 15).

**The fingertips by eye: `toward_by_eye(arm, point_m)`.** 2026-12-11, Codex moving a microtube on the green rack: the
change finder took arm3's gripper body for the fingers' end in front (its wrist cable hangs below the fingers) and
gave no step; Codex marked the closed fingertips itself, met the rays (0.8 mm) and stepped 8.7 mm sideways - then the
grip held. `toward_by_eye` asks point_by_eye for "the pointed bottom end of the black V-shaped gripper"
(`FINGERS_END`) in the same cameras. Those words since 11:55 the same day: with the earlier "lowest end of the closed
fingers ... where the fingertips meet", arm3 held still over the green rack, Gemma-4 31B placed 11 of 18 looks (5
within 5 mm of kinematics) and both models took the wrist camera's bracket at one pose (70-90 mm off); with these,
Gemma 17 of 18 (15 within 5 mm, none over 10 mm), Qwen 9 of 9. Hold the fingers closed, 2-4 cm over the point. A step of a few mm may not happen: arm3 there
ended 3-4 mm from where move_to sent it, and a 3.7 mm step left it 3.9 mm off - look again after every step.

**The fingertips by ONE camera: `toward_on_plane_by_eye(arm, point_m, camera)`** (2026-12-11 night, arm3, green rack). Two cameras placed arm3's fingertips at only 2 of 5 places held still 45 mm over the rack: near the arm's base the front camera sees the gripper's body, not its fingertips (rays 162 mm apart). The side camera alone, its picks met with the plane of the fingertips' own height by the arm's numbers, placed 15 of 15 looks (1.0-3.4 mm apart at a place), and the offset from the arm's numbers stayed within 2.7 mm of one mean over the rack. It returns `aim_m` = point_m less that offset: send the fingertips there by the arm's numbers (`grip_cap.grip_camera_height(arm, aim_m, ...)`) and the camera sees them over point_m. Give it a point the same camera placed (the task's `tube = tic.point_on_plane_by_eye(..., "side", ...)`), so the camera's own error is in both and cancels. Unlike `toward_by_eye`'s `step_m` (added to where the arm stood), aim_m does not repeat the last move's miss. Bench, the green rack's standing tube, aim then `grip_camera_height`: at the close the fingertips were 0.7 mm sideways of their goal by the arm's numbers, but with `depth_m` 0.015 the descent stopped 9.4 mm short (37 cm out: moves under 20 mrad are not re-commanded) and closed over the tube's top; with 0.025 the jaws stopped at 12.0 mm on its rim and it stayed held through a 27 mm lift, tilting in the jaws.

**Superseded: a rack's holes from its four corner holes - use see/rack-holes `grid` (2026-12-11).** Corner holes
picked by eye came out one or two holes off on the green rack too. `rack_holes(arm, rack, rows, cols, camera, height_m)`: one camera's
picks of the corner holes (named by the picture: "top-left" ... in one picture is one hole), met with the rack's
top plane, give every hole by interpolation. `nearest_hole(got["holes"], tube_top)` tells which hole a standing
tube is in; the place to put it is then a row and a column, not a hole picked by eye.
- `pitch_mm` along and across should agree (a square grid). `pitch_check` says when they do not: a corner is off,
  or rows x cols is wrong.
- Not yet usable on the bench (2026-12-10 21:30, yellow microtube rack, 5 x 16, top 28 mm):
  - Front: Qwen3.8 and Gemma both put the long side at 20-23 cm, a pitch of 14-15 mm. It sees the rack nearly
    edge-on, so the short side came out 5-10 mm a hole.
  - Side: the rack's near end lay outside the picture. Its two bottom corners were taken wrongly.
- To make it usable: put the rack where one camera sees all of it from above the edge-on angle.

**A withdrawn calibration is still used, and the answer says so.** When the watcher withdraws a camera's transform
(the camera moved), `point_by_eye` and `point_on_plane_by_eye` still measure with it, and their answer then carries
`calibration_withdrawn` ({camera: why, and the command that recalibrates it}).
- 2026-12-10: side.arm3 was withdrawn at 12:06. The afternoon's microtube runs measured with it anyway, and nothing
  said so.
- What it did: a standing microtube's top came out 5-9 mm above the table; the rack's top came out 4 mm below it.
- The check that showed it: arm3's closed fingertips, 10-12 cm up in free air, were seen 45-61 mm from kinematics
  (`tip_seen`).

**The two pictures that stay outside 5 px are the reference's error, not the model's.** At head pose 04 and
phone5 pose 26 the reprojected kinematic end sits 10 and 19 px away from the end of the black fingers - which is
where Qwen's second look, Gemma's, Codex's and the eye all put it (checked on the blown-up crops, 2026-12-09).
Three models that agree on nothing else miss these two pictures and no others. It is the
same error this unit exists to cancel. So read 2.2 px as "as near the fingers as the arm's own numbers can be
checked", not as a ceiling.

**Gemma-4 31B does the same, a shade better and half as fast.** The same 14 pictures, no thinking, served on the
RTX: 55.0 px on the cameras' own pictures, 7.0 px upright, **1.5 px** after the second look (12 of 14 within 5 px),
1.2 s a look against Qwen's 0.6. The six cap questions: 3 of 6 on the cap at one look, 6 of 6 after the second (a
median 2.0 px from the centre). The 2026-12-08 reading that Gemma's eye was the weaker of the two was taken on
sideways pictures; upright, there is little between them.

**Turning the picture is what a small model needs, not a frontier one.** Codex (gpt-6-astra) on the same 14
pictures: a median 2.2 px out on the cameras' own sideways pictures, 1.3 px upright, 12 of 14 within 5 px either
way - the same two poses above being the other two. Qwen needed the picture turned to reach what Codex reaches
without it.

On the bench the same evening, nothing moving, a lying 50 mL tube's blue cap picked in head and phone5 and SAM 3
asked for the same cap afterwards. Four tries, an hour apart, against SAM's point:

| who picked, and how | one look | two looks |
|---|---|---|
| a script, one fixed sentence, Qwen3.8 | 6.1 mm | **0.9 mm** |
| the same script an hour later | 10.9 mm | **1.7 mm** |
| the same script, Gemma-4 31B | 18.7 mm | **2.1 mm** |
| an agent run on Qwen3.8, its own words, a different part named in each camera | - | 10.9 mm |
| an agent run on Qwen3.8 told to name the same part in both | - | 8.3 mm |
| the same agent run on Gemma-4 31B | - | 5.2 mm |

The jaws leave about 5 mm. **Two looks is usually a grip and not always one**, so let SAM find the thing wherever
SAM is there, and read the second look as what makes a SAM-less grip possible, not safe. The last run's head pick
was a pixel from the script's and its phone5 pick 6 px away - 6 px is the whole of the difference between 1.7 and
8.3 mm on this bench, which is also why the morning's 6 px picks left 10 mm ray gaps. `ray_gap_mm` says only that
the two picks agree with each other, not that they are on the thing: every row above passed it (1.4 to 3.3 mm).

**Name the same part of the thing in both cameras, in the same words.** The third row's run asked for "the centre
of the blue cap face" in head and "the centre of the blue cap" in phone5; the rays still met within 2.5 mm and the
point came out along the tube from SAM's. Choose a part both cameras see alike.

One camera and a known height does not replace two (measured 2026-12-09, arm2, a 50 mL cap standing in a rack
at 0.117 m): `point_on_table` from the head picture alone landed 16.9 mm from the two-camera point that the
grip then worked on, and from phone5 alone 18.4 mm - the jaws leave about 5 mm. The rays meet the plane at 21
and 13 degrees, so a centimetre of height error moves the point two to four centimetres. Use it for things
whose height is certain and whose ray is steep, not for a cap whose height is assumed from the rack.
