---
name: touch-height
description: Measure the height of what is under the fingertips - the table here, a rack's deck, a cap's top - by lowering the gripper slowly until the fingertips stop following the command; within about a millimetre and a half on arm1 (sd 0.2-0.5 mm, 2026-12-05), where the cameras give about a centimetre.
---

# touch-height — a height from the arm's own joints

Cameras place a thing on this bench to about a centimetre, and the phones' depth flattens anything a few
centimetres across into what lies behind it (see `see/README.md`). Gripping a cap from above leaves a few
millimetres each side. The arm's joints are read far more finely than that, so the height that matters -
how far down the fingertips can go - is measured by going down onto it.

## Use

```python
import sys; sys.path.insert(0, "<hub>/api/contact/touch-height")
import touch_height
# arm: hub.motion.Arm under your own lease, standing over the thing, gripper pointing down, 1-3 cm above it
table = touch_height.measure(arm, 0.04)            # the bare table beside the thing
...                                                # move over the thing
top = touch_height.measure(arm, 0.04)
if top["touched"]:
    top["touch"]["tip_up_m"]                       # the fingertips' height along the arm's vertical when they met it
    touch_height.height_between(table, top)        # how high the thing stands above the table, metres
```

From a shell: `python3 touch_height.py --arm arm1 --max-descent-mm 40`.

- One slow descent (6 mm/s on average) from where the arm is; at most about 4 cm per call. Start at least a
  centimetre above the surface: the first 2 mm of travel only arm the measurement.
- `touched` false means the fingertips followed the descent to its end: nothing was met in that distance.
- After a touch the arm backs up 12 mm and stands there. Its last reading while standing on the surface is in
  `standing_on_it_flange_up_m` (lower than the touch: the arm bends against the surface).
- Use the difference of two touches by the same arm (`height_between`) rather than `above_table_model_m`:
  the profile's table height was 5.4 mm off for arm1 at the spot measured.
- What was touched is not known from this. Look at a picture, or know what stands there. For where the
  thing is sideways, use two cameras' pictures (`see/capture_and_triangulate_reviewed_point`).
- It measures; it guards nothing. The arm's own torque stop and everyone's stop are untouched.

## How it decides

Every cycle of the descent (30 Hz, `Arm.watching`) the fingertips' measured height is compared with the
commanded one. In free air this arm follows 3-6 mm behind, in fits and starts, and over any 0.6 s it
covered at least 60 % of what the command covered. Standing on the table it covered 16-31 %: the joints
still creep while the arm bends. A touch is declared when over 0.6 s the command fell at least 3 mm and the
fingertips less than 35 % of that, the whole 0.6 s lying after the fingertips first got going (2 mm of
travel); the height reported is the one they had when they stopped keeping up, read while the arm was
still moving freely. That look-back puts the touch early (high) by up to a millimetre and a
half, more the faster the fingertips were moving when they met the surface: touches started from the same
height above their surfaces agree within a millimetre, and for a difference of two touches start both from
the same height (2 cm).

Joint torque is not used. At the eleven touches below it changed by at most 0.07 N m, less than its change
at any start or stop: the reason the load detectors in this area never proved a touch.

## What was measured (arm1, right table, 2026-12-05; records/)

| | result |
|---|---|
| eleven touches of the bare table at one spot | 5.43 mm above the profile's table, sd 0.23 mm (4.88 to 5.70) |
| three free-air descents of 35 mm | no touch declared; the fingertips ended 2 mm short of the command |
| how hard it pressed | the command ran 8 mm ahead before the stop, the joints crept 2 mm; noticed 0.6 s after the touch |
| the rule as first shared, in other use the same day | two false touches in four descents, 2.4 mm into free air: the arm broke away from joint friction in two jumps with a standstill between, and the 0.6 s window reached back into that standstill (`records/false_touch_at_breakaway_arm1_20261205.json`). Since then the window must lie wholly after the fingertips got going |
| after that change | 24 descents onto the table, every touch at the table; one drill of ten: 9 of 10 within 1 mm of the earlier touches (the tenth 1.3 mm off), sd 0.50 mm; touches from different starting heights differ by up to 1.5 mm |
| the first two rules tried | 2 mm steps: the arm did not move at all (joint friction), every step read as a touch. Standing still within 0.4 mm for 0.7 s: missed the table, the command ran 15 mm on (`records/table_pressed_on_arm1_20261205.json`) |

`touch_height.practise(arm, surface_point_m, n=10)` is the unit's drill (`tasks/drill`): the same spot touched
n times, a trial ok when it touched within 1 mm of the earlier ones. arm1, the same spot: 10 of 10 (sd
0.43 mm) with the rule as first shared, 9 of 10 (sd 0.50 mm) after the change above.
`admin/site/measure_table_height.py <arm> --write --drill 10` measures an arm's table and runs this drill
on it: the way to find out whether another arm's joints follow a descent the way arm1's do.

Not yet measured: a thing of known height (the difference of two touches against a ruler), the other three
arms, an open gripper, a soft or tilting thing (a tube loose in a rack hole will sink or lean before it
resists). `test_touch_height.py` replays the recorded descents.
